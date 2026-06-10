import os
import sys
import glob
import json
import re
import shutil
import multiprocessing
from queue import Empty
from PyQt6.QtWidgets import (
    QMainWindow, QVBoxLayout, QHBoxLayout, QWidget, QPushButton,
    QFileDialog, QTableWidgetItem, QMessageBox, QSplitter, QLineEdit,
    QAbstractItemView, QInputDialog, QDialog, QApplication,
    QComboBox, QLabel, QFrame, QTabWidget, QTabBar, QSizePolicy,
    QPlainTextEdit, QTreeView, QMenu, QCheckBox
)
from PyQt6.QtCore import Qt, QSettings, QTimer, QRect, QPoint, QEvent
from PyQt6.QtGui import QKeySequence, QShortcut, QFileSystemModel, QTextCursor

from core.bandwidth import check_bandwidth_feasibility
from core.elf import ElfParser
from core.svd import SvdParser
from core.types import DebugBreakpoint, SymbolInfo
from workers.monitor import MonitorEngine
from workers.flasher import FlashWorker
from workers.builder import BuildWorker, TOOLS_DIR
from ui.watch_tree import WatchTreeWidget
from ui.svd_registers import SvdRegisterPanel
from ui.theme_manager import ThemeManager
from ui.components import AutoTableWidget
from ui.project_tree import ProjectFileIconProvider
from ui.terminal_panel import TerminalPanel
from ui.icon_factory import IconFactoryMixin
from ui.docking import DebugDropOverlay
from ui.pyocd_targets import PyOCDTargetDialog
from ui.search_dialog import GlobalSearchDialog
from ui.code_editor import CCppHighlighter, CMakeHighlighter, CodeEditor, create_code_font
from core.runtime_paths import get_app_settings_path

class ProjectConfigMixin:
    # ----------------- 路径与环境自动探测 -----------------
    def _read_json_settings(self, path):
        for candidate in (path, f"{path}.bak"):
            if not candidate or not os.path.exists(candidate):
                continue
            try:
                with open(candidate, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                return data if isinstance(data, dict) else {}
            except Exception:
                continue
        return {}

    def _write_json_settings(self, path, data):
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        tmp_path = f"{path}.tmp"
        bak_path = f"{path}.bak"
        with open(tmp_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(path):
            try:
                shutil.copy2(path, bak_path)
            except Exception:
                pass
        os.replace(tmp_path, path)

    def app_settings_path(self):
        return str(get_app_settings_path())

    def collect_preset_settings(self):
        return {
            "last_project_dir": self.project_dir,
            "cfg_path": self.cb_cfg_file.currentData(),
            "flash_mode": self.cb_flash_mode.currentText(),
            "cmake_options": self.le_cmake_opts.text(),
            "backend_type": self.cb_backend.currentText(),
            "target_type": self.target_type,
            "svd_path": self.svd_file_path,
            "build_type": self.cb_build_type.currentText(),
        }

    def save_app_preset_settings(self):
        if self._settings_loading:
            return
        try:
            self._write_json_settings(self.app_settings_path(), self.collect_preset_settings())
        except Exception:
            pass

    def load_app_preset_settings(self):
        return self._read_json_settings(self.app_settings_path())

    def apply_preset_settings(self, data):
        if not isinstance(data, dict):
            return
        backend_name = str(data.get("backend_type", "") or "")
        if backend_name and self.cb_backend.findText(backend_name) != -1:
            self.cb_backend.setCurrentText(backend_name)
        flash_mode = str(data.get("flash_mode", "") or "")
        if flash_mode and self.cb_flash_mode.findText(flash_mode) != -1:
            self.cb_flash_mode.setCurrentText(flash_mode)
        build_type = str(data.get("build_type", "") or "")
        if build_type and self.cb_build_type.findText(build_type) != -1:
            self.cb_build_type.setCurrentText(build_type)
        self.le_cmake_opts.setText(str(data.get("cmake_options", "") or ""))
        target_type = data.get("target_type", self.target_type)
        if target_type is not None:
            self.target_type = str(target_type).strip()
            display = self.target_type if self.target_type else "Auto"
            self.btn_target.setText(f"Target: {display}")
        self.svd_file_path = str(data.get("svd_path", "") or "").strip()
        self.select_cfg_preset_path(data.get("cfg_path"))

    def select_cfg_preset_path(self, saved_path):
        if not saved_path:
            return
        saved_path = os.path.normpath(str(saved_path))
        index = self.cb_cfg_file.findData(saved_path)
        if index != -1:
            self.cb_cfg_file.setCurrentIndex(index)
            return

        saved_name = os.path.basename(saved_path).lower()
        for row in range(self.cb_cfg_file.count()):
            item_path = self.cb_cfg_file.itemData(row)
            if item_path and os.path.basename(str(item_path)).lower() == saved_name:
                self.cb_cfg_file.setCurrentIndex(row)
                return

        if os.path.exists(saved_path):
            self.cb_cfg_file.addItem(f"[External] {os.path.basename(saved_path)}", saved_path)
            self.cb_cfg_file.setCurrentIndex(self.cb_cfg_file.count() - 1)

    def auto_detect_openocd(self):
        candidates = [
            os.path.join(TOOLS_DIR, "openocd_pkg", "bin", "openocd.exe"),
            os.path.join(TOOLS_DIR, "openocd", "bin", "openocd.exe"),
            os.path.join(TOOLS_DIR, "OpenOCD", "bin", "openocd.exe"),
            os.path.join(TOOLS_DIR, "bin", "openocd.exe"),
        ]
        for path in candidates:
            if os.path.isfile(path):
                return os.path.normpath(path)

        if os.path.isdir(TOOLS_DIR):
            openocd_roots = [
                os.path.join(TOOLS_DIR, name)
                for name in os.listdir(TOOLS_DIR)
                if "openocd" in name.lower()
            ]
            for search_root in openocd_roots:
                for root, dirs, files in os.walk(search_root):
                    if any(file.lower() == "openocd.exe" for file in files):
                        return os.path.normpath(os.path.join(root, "openocd.exe"))
        return shutil.which("openocd") or ""

    def scan_cfg_files(self):
        self._settings_loading = True
        self.cb_cfg_file.blockSignals(True)
        self.cb_cfg_file.clear()

        try:
            # 扫描用户配置目录
            global_cfgs = glob.glob(os.path.join(self.global_cfg_dir, "*.cfg"))
            for cfg in global_cfgs:
                self.cb_cfg_file.addItem(f"[Global] {os.path.basename(cfg)}", os.path.normpath(cfg))

            # 扫描当前打开的项目目录
            if self.project_dir:
                for cfg in self.iter_project_cfg_files():
                    self.cb_cfg_file.addItem(
                        f"[Project] {os.path.relpath(cfg, self.project_dir)}",
                        os.path.normpath(cfg)
                    )

            # 恢复已保存的参数配置
            if self.project_dir:
                cfg_save_path = os.path.join(self.project_dir, ".arm_builder.json")
                if os.path.exists(cfg_save_path):
                    try:
                        data = self._read_json_settings(cfg_save_path)
                        if not data:
                            data = self.load_app_preset_settings()
                        self.select_cfg_preset_path(data.get("cfg_path"))
                        self.cb_flash_mode.setCurrentText(data.get("flash_mode", "Run"))
                        build_type = data.get("build_type", "")
                        if build_type and self.cb_build_type.findText(build_type) != -1:
                            self.cb_build_type.setCurrentText(build_type)
                        self.le_cmake_opts.setText(data.get("cmake_options", ""))
                        backend_name = data.get("backend_type", "PyOCD")
                        self.cb_backend.setCurrentText(backend_name)
                        target_type = data.get("target_type", self.target_type)
                        if target_type is not None:
                            self.target_type = str(target_type).strip()
                            display = self.target_type if self.target_type else "Auto"
                            self.btn_target.setText(f"Target: {display}")
                        self.svd_file_path = str(data.get("svd_path", "") or "").strip()
                        self.restore_breakpoints(data.get("breakpoints", []))
                        if self.svd_file_path and os.path.exists(self.svd_file_path):
                            self.load_svd_file(self.svd_file_path, save=False, announce=False, quiet=True)
                    except:
                        pass
                else:
                    self.apply_preset_settings(self.load_app_preset_settings())
        finally:
            self.cb_cfg_file.blockSignals(False)
            self._settings_loading = False
        self.on_backend_changed(self.cb_backend.currentText())

    def iter_project_cfg_files(self):
        if not self.project_dir:
            return
        for root, dirs, files in os.walk(self.project_dir):
            dirs[:] = [
                name for name in dirs
                if not (hasattr(self, "_search_skip_dir") and self._search_skip_dir(name))
            ]
            for name in files:
                if name.lower().endswith(".cfg"):
                    yield os.path.normpath(os.path.join(root, name))

    def browse_cfg(self):
        f, _ = QFileDialog.getOpenFileName(
            self, "Select OpenOCD Config", self.global_cfg_dir, "Config Files (*.cfg);;All Files (*)"
        )
        if f:
            f = os.path.normpath(f)
            index = self.cb_cfg_file.findData(f)
            if index != -1:
                self.cb_cfg_file.setCurrentIndex(index)
            else:
                self.cb_cfg_file.addItem(f"[External] {os.path.basename(f)}", f)
                self.cb_cfg_file.setCurrentIndex(self.cb_cfg_file.count() - 1)
            self.save_project_settings()

    def save_project_settings(self, *args):
        if self._settings_loading:
            return
        self.save_app_preset_settings()
        if not self.project_dir: return
        data = {
            "cfg_path": self.cb_cfg_file.currentData(),
            "flash_mode": self.cb_flash_mode.currentText(),
            "cmake_options": self.le_cmake_opts.text(),
            "backend_type": self.cb_backend.currentText(),
            "target_type": self.target_type,
            "svd_path": self.svd_file_path,
            "build_type": self.cb_build_type.currentText(),
            "breakpoints": self.serialize_breakpoints()
        }
        try:
            self._write_json_settings(os.path.join(self.project_dir, ".arm_builder.json"), data)
        except:
            pass

    def get_latest_elf(self):
        build_dir = os.path.join(self.project_dir, "build")
        if not os.path.exists(build_dir): return None
        elfs = glob.glob(os.path.join(build_dir, "**", "*.elf"), recursive=True)
        return max(elfs, key=os.path.getmtime) if elfs else None

    def get_latest_firmware(self):
        build_dir = os.path.join(self.project_dir, "build")
        if not os.path.exists(build_dir): return None
        elfs = []
        for ext in ["*.elf", "*.hex", "*.bin"]:
            elfs.extend(glob.glob(os.path.join(build_dir, "**", ext), recursive=True))
        return max(elfs, key=os.path.getmtime) if elfs else None

    def get_backend_config(self):
        return {
            "backend": self.cb_backend.currentText().lower(),
            "target_type": self.target_type,
            "cfg_file": self.cb_cfg_file.currentData(),
            "openocd_path": self.openocd_path,
            "elf_path": self.current_firmware_path or ""
        }

