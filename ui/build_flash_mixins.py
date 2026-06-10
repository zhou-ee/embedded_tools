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

class BuildFlashMixin:
    def start_build(self):
        if not self.project_dir: return

        if not self.save_all_modified_tabs():
            self.flash_pending = False
            self.append_log("<span style='color: #e06c75;'>[Error] Save failed. Build canceled.</span><br>")
            return

        if not os.path.exists(os.path.join(self.project_dir, "CMakeLists.txt")):
            self.append_log("<span style='color: #e06c75;'>[Error] CMakeLists.txt not found!</span><br>")
            self.flash_pending = False
            return

        self.btn_build.setEnabled(False)
        self.btn_flash.setEnabled(False)
        self.txt_log.clear()
        self.show_debug_tool_window()
        self.activate_debug_widget(self.txt_log)

        self.build_worker = BuildWorker(
            self.project_dir, self.cb_build_type.currentText(), self.le_cmake_opts.text(), False
        )
        self.build_worker.log_signal.connect(self.append_log)
        self.build_worker.finished_signal.connect(self.on_build_finished)
        self.build_worker.finished.connect(lambda worker=self.build_worker: self._release_build_worker(worker))
        self.build_worker.start()

    def _release_build_worker(self, worker):
        if self.build_worker is worker:
            self.build_worker = None
        worker.deleteLater()

    def on_build_finished(self, success):
        if not self.flash_pending:
            self.btn_build.setEnabled(True)
            self.btn_flash.setEnabled(True)

        if success:
            self.append_log("<br><span style='color: #98c379; font-weight: bold;'>✓ Build completed successfully.</span><br>")
            # 自动加载 ELF 符号表
            elf_file = self.get_latest_elf()
            if elf_file:
                self.load_elf_symbols(elf_file)
            if hasattr(self, "restart_clangd_for_project"):
                self.restart_clangd_for_project()
                
            if self.flash_pending:
                self.flash_pending = False
                self.execute_flash()
        else:
            self.append_log("<br><span style='color: #e06c75; font-weight: bold;'>✗ Build failed.</span><br>")
            self.flash_pending = False
            self.btn_build.setEnabled(True)
            self.btn_flash.setEnabled(True)

    def start_flash(self):
        if not self.project_dir: return
        
        # 如果 monitor 正在运行，必须先暂停释放 USB 控制权，否则 OpenOCD/PyOCD 会打架锁死
        if self.engine and self.engine.isRunning():
            reply = QMessageBox.question(
                self, "Stop Monitor?", "Monitor is running. Stop it to proceed flashing?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.toggle_monitor()
            else:
                return

        # 检查 OpenOCD 烧录配置
        if self.cb_backend.currentText() == "OpenOCD" and not self.openocd_path:
            self.append_log("<span style='color: #e06c75;'>[Error] openocd.exe not found in tools/</span><br>")
            return

        self.flash_pending = True
        self.append_log("<br><span style='color: #61afef; font-weight: bold;'>[Sys] Flash requested. Auto-building project first...</span><br>")
        self.start_build()

    def execute_flash(self):
        mode = self.cb_flash_mode.currentText()
        firmware = ""

        if "Erase" not in mode:
            firmware = self.get_latest_firmware()
            if not firmware:
                self.append_log("<span style='color: #e06c75;'>[Error] No compiled .elf/.hex found in build/.</span><br>")
                self.btn_build.setEnabled(True)
                self.btn_flash.setEnabled(True)
                return

        self.btn_build.setEnabled(False)
        self.btn_flash.setEnabled(False)

        config = self.get_backend_config()
        self.flash_worker = FlashWorker(config, firmware, mode)
        self.flash_worker.log_signal.connect(self.append_log)
        self.flash_worker.finished_signal.connect(self.on_flash_finished)
        self.flash_worker.finished.connect(lambda worker=self.flash_worker: self._release_flash_worker(worker))
        self.flash_worker.start()

    def _release_flash_worker(self, worker):
        if self.flash_worker is worker:
            self.flash_worker = None
        worker.deleteLater()

    def on_flash_finished(self, success):
        self.btn_build.setEnabled(True)
        self.btn_flash.setEnabled(True)
        if success:
            self.append_log("<br><span style='color: #98c379; font-weight: bold;'>✓ Flash completed successfully.</span><br>")
        else:
            self.append_log("<br><span style='color: #e06c75; font-weight: bold;'>✗ Flash failed.</span><br>")

