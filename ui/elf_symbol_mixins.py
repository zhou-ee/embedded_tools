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

class ElfSymbolMixin:
    # ----------------- ELF 解析 -----------------
    def load_elf_symbols(self, elf_path):
        try:
            self.current_firmware_path = elf_path
            self.lbl_title.setText(f" Embedded Tool - {os.path.basename(elf_path)}")
            
            # 使用高性能 ElfParser 解析 DWARF 行号索引和符号表
            self.elf_parser = ElfParser(elf_path)
            self.all_symbols = self.elf_parser.parse()
            self.symbol_lookup = {s.name: s for s in self.all_symbols}
            self._symbol_filter_cache = [
                (str(s.name or "").lower(), s) for s in self.all_symbols
            ]
            self.filter_symbols("")
            
            self.statusBar().showMessage(
                f"Loaded {len(self.all_symbols)} symbols, {len(self.elf_parser.functions)} functions from {os.path.basename(elf_path)}"
            )
            self.tree_watch.load_global_types(self.elf_parser.structs_layout)
            self.refresh_breakpoint_symbol_refs()
            self.refresh_all_editor_breakpoint_markers()
            if self.engine and self.engine.isRunning():
                self.engine.update_elf_path(elf_path)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to parse ELF symbols:\n{e}")
            self.current_firmware_path = None
            self.symbol_lookup = {}
            self._symbol_filter_cache = []

    def filter_symbols(self, txt):
        if not hasattr(self, 'all_symbols'): return
        txt = str(txt or "").lower()
        cache = getattr(self, "_symbol_filter_cache", None)
        if cache is None or len(cache) != len(self.all_symbols):
            cache = [(str(s.name or "").lower(), s) for s in self.all_symbols]
            self._symbol_filter_cache = cache
        res = [s for name, s in cache if txt in name][:500]

        self.tbl_syms.setUpdatesEnabled(False)
        self.tbl_syms.blockSignals(True)
        try:
            self.tbl_syms.setRowCount(len(res))
            for r, s in enumerate(res):
                i = QTableWidgetItem(s.name)
                i.setData(Qt.ItemDataRole.UserRole, s)
                self.tbl_syms.setItem(r, 0, i)
                self.tbl_syms.setItem(r, 1, QTableWidgetItem(s.type_name))
                self.tbl_syms.setItem(r, 2, QTableWidgetItem(f"0x{s.addr:X}"))
        finally:
            self.tbl_syms.blockSignals(False)
            self.tbl_syms.setUpdatesEnabled(True)
            self.tbl_syms.viewport().update()

    def add_watch_from_table(self, idx):
        sym = self.tbl_syms.item(idx.row(), 0).data(Qt.ItemDataRole.UserRole)
        self.tree_watch.add_symbol(sym)
        self.sync_engine_targets()

