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

class LifecycleMixin:
    # ----------------- 配置与主题 -----------------
    def load_settings(self):
        s = QSettings("MyDebugger", "Config")
        t = s.value("target_type")
        self._set_target_type(t, save=False)
        try:
            self.set_editor_font_size(int(s.value("editor_font_size", self.editor_font_size)), save=False)
        except (TypeError, ValueError):
            self.set_editor_font_size(10, save=False)
        preset = self.load_app_preset_settings() if hasattr(self, "load_app_preset_settings") else {}
        last_project = str(preset.get("last_project_dir", "") or "").strip() if isinstance(preset, dict) else ""
        if last_project and os.path.isdir(last_project) and hasattr(self, "open_project_folder"):
            self.open_project_folder(last_project)
            return
        if hasattr(self, "scan_cfg_files"):
            self.scan_cfg_files()
        if preset and hasattr(self, "apply_preset_settings"):
            self._settings_loading = True
            try:
                self.apply_preset_settings(preset)
            finally:
                self._settings_loading = False

    def showEvent(self, event):
        super().showEvent(event)
        ThemeManager.update_title_bar(self, self.is_dark_mode)

    def toggle_theme(self):
        self.is_dark_mode = not self.is_dark_mode
        self.apply_theme()

    def apply_theme(self):
        ThemeManager.apply_theme(self, self.is_dark_mode)
        self.refresh_window_icons()
        self.tree_watch.viewport().update()
        for editor in self.iter_open_editors():
            if hasattr(editor, "refresh_theme"):
                editor.refresh_theme()
        if self.scope_process and self.scope_process.is_alive() and self.scope_data_queue is not None:
            self.scope_data_queue.put(('THEME', int(self.scope_session_id), self.is_dark_mode))

    def closeEvent(self, e):
        self._closing = True
        app = QApplication.instance()
        if app:
            app.removeEventFilter(self)
        if self.engine:
            self.engine.stop_engine()
            self.engine.wait(1000)
        for z_eng in self._zombie_engines: z_eng.wait(1000)
        
        if self.flash_worker and self.flash_worker.isRunning():
            if hasattr(self.flash_worker, "stop"):
                self.flash_worker.stop()
            self.flash_worker.wait(1000)
            if self.flash_worker.isRunning():
                self.flash_worker.terminate()
                self.flash_worker.wait(1000)
            
        if self.build_worker and self.build_worker.isRunning():
            self.build_worker.terminate()
            self.build_worker.wait(1000)

        if hasattr(self, "terminal_panel"):
            self.terminal_panel.stop_shell()

        if hasattr(self, "stop_clangd"):
            self.stop_clangd()

        if self.scope_process and self.scope_process.is_alive():
            self.scope_process.terminate()
            self.scope_process.join(0.5)

        for dialog in list(getattr(self, "debug_floating_dialogs", [])):
            try:
                dialog._restoring = True
                dialog.close()
            except Exception:
                pass
        for dialog in list(getattr(self, "editor_floating_dialogs", [])):
            try:
                dialog._restoring = True
                dialog.close()
            except Exception:
                pass
        for dialog in list(getattr(self, "tool_floating_dialogs", [])):
            try:
                dialog._restoring = True
                dialog.close()
            except Exception:
                pass

        e.accept()

