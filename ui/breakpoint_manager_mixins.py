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

class BreakpointManagerMixin:
    # ==========================================
    # 核心新特性：断点操作与管理
    # ==========================================
    def on_symbol_context_menu(self, pos):
        item = self.tbl_syms.currentItem()
        if not item: return
        
        row = self.tbl_syms.row(item)
        sym = self.tbl_syms.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if not sym: return
        
        m = QMenu()
        m.addAction("Add to Watch Tree", lambda: self.tree_watch.add_symbol(sym))
        m.addAction("Set Breakpoint here", lambda: self.add_breakpoint(sym.addr, sym.name))
        m.addAction("Set Conditional Breakpoint...", lambda: self.add_conditional_breakpoint(sym.addr, sym.name))
        m.exec(self.tbl_syms.viewport().mapToGlobal(pos))

    def add_breakpoint_manually(self):
        txt = self.le_bp_addr.text().strip()
        if not txt: return

        target_text, condition = self._split_breakpoint_input(txt)
        addr, ctx = self.resolve_breakpoint_target(target_text)
        if addr is None:
            QMessageBox.warning(self, "Breakpoint Error", f"Cannot resolve address or function '{target_text}'")
            return

        self.add_breakpoint(addr, ctx, condition)
        self.le_bp_addr.clear()

    def add_conditional_breakpoint(self, addr, context_name=""):
        condition, ok = QInputDialog.getText(
            self,
            "Conditional Breakpoint",
            "Stop only when this expression is true:",
            text=""
        )
        if ok:
            self.add_breakpoint(addr, context_name, condition.strip())

    def _split_breakpoint_input(self, text):
        match = re.search(r"\s+if\s+", text, flags=re.IGNORECASE)
        if not match:
            return text.strip(), ""
        return text[:match.start()].strip(), text[match.end():].strip()

    def resolve_breakpoint_target(self, text):
        addr = None
        ctx = text

        # 优先尝试从输入解析十六进制地址
        if text.lower().startswith("0x"):
            try:
                addr = int(text, 16)
            except:
                pass
        else:
            try:
                addr = int(text, 10)
            except:
                pass

        # 其次在 ELF 符号里做文本检索 (查找函数名)
        if addr is None and self.elf_parser:
            # 在符号/函数列表中查找完全匹配的函数
            found = False
            for f in self.elf_parser.functions:
                if f['name'] == text:
                    addr = f['start']
                    ctx = f['name']
                    found = True
                    break
            if not found:
                for s in self.all_symbols:
                    if s.name == text:
                        addr = s.addr
                        ctx = s.name
                        found = True
                        break
        return (addr & ~1, ctx) if addr is not None else (None, text)

    def add_breakpoint(self, addr, context_name="", condition="", enabled=True, hit_count=0,
                       save=True, source_file="", source_line=0):
        addr = addr & ~1
        # 检查是否重复
        for row in range(self.tbl_breakpoints.rowCount()):
            existing_addr = self.tbl_breakpoints.item(row, 1).data(Qt.ItemDataRole.UserRole)
            if existing_addr == addr:
                addr_item = self.tbl_breakpoints.item(row, 1)
                if addr_item and source_file and source_line:
                    addr_item.setData(Qt.ItemDataRole.UserRole + 2, source_file)
                    addr_item.setData(Qt.ItemDataRole.UserRole + 3, int(source_line))
                if condition:
                    cond_item = self.tbl_breakpoints.item(row, 3)
                    if cond_item:
                        cond_item.setText(condition)
                        self.on_breakpoint_item_changed(cond_item)
                else:
                    bp = self.get_breakpoint_from_row(row)
                    if bp and self.engine and self.engine.isRunning():
                        self.engine.update_breakpoint(bp)
                self.refresh_all_editor_breakpoint_markers()
                if save:
                    self.save_project_settings()
                return

        row = self.tbl_breakpoints.rowCount()
        self.tbl_breakpoints.insertRow(row)

        bp = self.create_breakpoint(addr, context_name or "Manual", condition, enabled,
                                    hit_count, source_file, source_line)
        self._bp_table_updating = True

        enabled_item = QTableWidgetItem("")
        enabled_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
        enabled_item.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
        enabled_item.setData(Qt.ItemDataRole.UserRole, bp)
        self.tbl_breakpoints.setItem(row, 0, enabled_item)

        addr_item = QTableWidgetItem(f"0x{bp.clean_addr:08X}")
        addr_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        addr_item.setData(Qt.ItemDataRole.UserRole, bp.clean_addr)
        addr_item.setData(Qt.ItemDataRole.UserRole + 1, bp)
        addr_item.setData(Qt.ItemDataRole.UserRole + 2, bp.source_file)
        addr_item.setData(Qt.ItemDataRole.UserRole + 3, bp.source_line)
        self.tbl_breakpoints.setItem(row, 1, addr_item)

        label_item = QTableWidgetItem(bp.label)
        label_item.setData(Qt.ItemDataRole.UserRole, bp.clean_addr)
        self.tbl_breakpoints.setItem(row, 2, label_item)

        cond_item = QTableWidgetItem(bp.condition)
        cond_item.setData(Qt.ItemDataRole.UserRole, bp.clean_addr)
        self.tbl_breakpoints.setItem(row, 3, cond_item)

        hit_item = QTableWidgetItem(str(bp.hit_count))
        hit_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        self.tbl_breakpoints.setItem(row, 4, hit_item)

        btn_del = QPushButton("Delete")
        btn_del.setStyleSheet("background-color: #dc2626; color: white; padding: 2px 6px;")
        btn_del.clicked.connect(lambda: self.remove_breakpoint_row(bp.clean_addr))
        self.tbl_breakpoints.setCellWidget(row, 5, btn_del)

        self._bp_table_updating = False

        if self.engine and self.engine.isRunning():
            self.engine.set_breakpoint(bp)
            self.statusBar().showMessage(f"Breakpoint set at 0x{bp.clean_addr:08X}")
        self.refresh_all_editor_breakpoint_markers()
        if save:
            self.save_project_settings()

    def create_breakpoint(self, addr, label="", condition="", enabled=True, hit_count=0,
                          source_file="", source_line=0):
        refs = self.collect_condition_symbol_refs(condition)
        return DebugBreakpoint(
            addr=addr & ~1,
            label=label or "Manual",
            condition=condition.strip(),
            enabled=enabled,
            hit_count=hit_count,
            symbol_refs=refs,
            source_file=source_file or "",
            source_line=int(source_line or 0)
        )

    def collect_condition_symbol_refs(self, condition):
        refs = {}
        if not condition or not self.symbol_lookup:
            return refs
        reserved = {
            "and", "or", "not", "true", "false", "True", "False",
            "r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8",
            "r9", "r10", "r11", "r12", "sp", "lr", "pc", "xpsr",
            "R0", "R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8",
            "R9", "R10", "R11", "R12", "SP", "LR", "PC", "XPSR"
        }
        for name in set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", condition)):
            if name in reserved:
                continue
            sym = self.symbol_lookup.get(name)
            if sym:
                refs[name] = sym
        return refs

    def refresh_breakpoint_symbol_refs(self):
        if self.tbl_breakpoints.rowCount() == 0:
            self.refresh_all_editor_breakpoint_markers()
            return
        pending_updates = []
        self._bp_table_updating = True
        try:
            for row in range(self.tbl_breakpoints.rowCount()):
                bp = self.get_breakpoint_from_row(row)
                if not bp:
                    continue
                self.tbl_breakpoints.item(row, 0).setData(Qt.ItemDataRole.UserRole, bp)
                self.tbl_breakpoints.item(row, 1).setData(Qt.ItemDataRole.UserRole + 1, bp)
                self.tbl_breakpoints.item(row, 1).setData(Qt.ItemDataRole.UserRole + 2, bp.source_file)
                self.tbl_breakpoints.item(row, 1).setData(Qt.ItemDataRole.UserRole + 3, bp.source_line)
                pending_updates.append(bp)
        finally:
            self._bp_table_updating = False

        if self.engine and self.engine.isRunning():
            for bp in pending_updates:
                self.engine.update_breakpoint(bp)
        self.refresh_all_editor_breakpoint_markers()

    def get_breakpoint_from_row(self, row):
        if row < 0 or row >= self.tbl_breakpoints.rowCount():
            return None
        addr_item = self.tbl_breakpoints.item(row, 1)
        enabled_item = self.tbl_breakpoints.item(row, 0)
        label_item = self.tbl_breakpoints.item(row, 2)
        cond_item = self.tbl_breakpoints.item(row, 3)
        hit_item = self.tbl_breakpoints.item(row, 4)
        if not addr_item:
            return None
        addr = addr_item.data(Qt.ItemDataRole.UserRole)
        source_file = addr_item.data(Qt.ItemDataRole.UserRole + 2) or ""
        source_line = addr_item.data(Qt.ItemDataRole.UserRole + 3) or 0
        label = label_item.text().strip() if label_item else ""
        condition = cond_item.text().strip() if cond_item else ""
        enabled = enabled_item.checkState() == Qt.CheckState.Checked if enabled_item else True
        try:
            hit_count = int(hit_item.text()) if hit_item else 0
        except:
            hit_count = 0
        return self.create_breakpoint(addr, label, condition, enabled, hit_count, source_file, source_line)

    def on_breakpoint_item_changed(self, item):
        if self._bp_table_updating or not item:
            return
        row = item.row()
        bp = self.get_breakpoint_from_row(row)
        if not bp:
            return

        self._bp_table_updating = True
        self.tbl_breakpoints.item(row, 0).setData(Qt.ItemDataRole.UserRole, bp)
        self.tbl_breakpoints.item(row, 1).setData(Qt.ItemDataRole.UserRole + 1, bp)
        self.tbl_breakpoints.item(row, 1).setData(Qt.ItemDataRole.UserRole + 2, bp.source_file)
        self.tbl_breakpoints.item(row, 1).setData(Qt.ItemDataRole.UserRole + 3, bp.source_line)
        self._bp_table_updating = False

        if self.engine and self.engine.isRunning():
            self.engine.update_breakpoint(bp)
        self.refresh_all_editor_breakpoint_markers()
        self.save_project_settings()

    def on_breakpoint_hit(self, payload):
        addr = int(payload.get("addr", 0)) & ~1
        hit_count = int(payload.get("hit_count", 0))
        for row in range(self.tbl_breakpoints.rowCount()):
            item = self.tbl_breakpoints.item(row, 1)
            if item and item.data(Qt.ItemDataRole.UserRole) == addr:
                self._bp_table_updating = True
                hit_item = self.tbl_breakpoints.item(row, 4)
                if hit_item:
                    hit_item.setText(str(hit_count))
                self._bp_table_updating = False
                self.show_debug_tool_window()
                self.activate_debug_widget(self.tbl_breakpoints.parentWidget())
                break

        if self.elf_parser:
            file_path, line_num = self.elf_parser.get_line_by_pc(addr)
            if file_path and line_num:
                self.set_execution_location(file_path, line_num, follow=True)

    def remove_breakpoint_row(self, addr):
        addr = addr & ~1
        for row in range(self.tbl_breakpoints.rowCount()):
            row_addr = self.tbl_breakpoints.item(row, 1).data(Qt.ItemDataRole.UserRole)
            if row_addr == addr:
                self.tbl_breakpoints.removeRow(row)
                break

        if self.engine and self.engine.isRunning():
            self.engine.remove_breakpoint(addr)
            self.statusBar().showMessage(f"Breakpoint cleared at 0x{addr:08X}")
        self.refresh_all_editor_breakpoint_markers()
        self.save_project_settings()

    def iter_breakpoints(self):
        for row in range(self.tbl_breakpoints.rowCount()):
            bp = self.get_breakpoint_from_row(row)
            if bp:
                yield bp

    def serialize_breakpoints(self):
        return [
            {
                "addr": bp.clean_addr,
                "label": bp.label,
                "condition": bp.condition,
                "enabled": bp.enabled,
                "hit_count": bp.hit_count,
                "source_file": bp.source_file,
                "source_line": bp.source_line,
            }
            for bp in self.iter_breakpoints()
        ]

    def restore_breakpoints(self, items):
        self._bp_table_updating = True
        self.tbl_breakpoints.setRowCount(0)
        self._bp_table_updating = False
        for item in items or []:
            try:
                self.add_breakpoint(
                    int(item.get("addr", 0)) & ~1,
                    item.get("label", "Manual"),
                    item.get("condition", ""),
                    bool(item.get("enabled", True)),
                    int(item.get("hit_count", 0)),
                    save=False,
                    source_file=item.get("source_file", ""),
                    source_line=int(item.get("source_line", 0)),
                )
            except:
                pass
        self.refresh_all_editor_breakpoint_markers()

