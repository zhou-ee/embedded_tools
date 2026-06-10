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

class SearchNavigationMixin:
    def open_search_result(self, result):
        if not result:
            return False
        origin = self.current_editor_location()
        opened = self.open_source_location(result.get("path"), result.get("line"), center=True)
        if not opened:
            return False
        editor = self.active_code_editor()
        self.select_text_location(
            editor,
            result.get("line", 1),
            result.get("column", 0),
            result.get("length", 0),
            center=True
        )
        destination = self.current_editor_location()
        if origin and not self._locations_equal(origin, destination):
            self.push_navigation_location(origin)
        return True

    def write_project_text(self, path, new_text):
        editor = self.find_open_editor_for_path(path)
        if editor:
            was_dirty = editor.document().isModified()
            cursor = editor.textCursor()
            cursor.beginEditBlock()
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.insertText(new_text)
            cursor.endEditBlock()
            if not was_dirty:
                self.save_editor(editor)
            return True, was_dirty
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new_text)
            return True, False
        except Exception as exc:
            self.append_log(
                f"<span style='color:#e06c75'>[Replace] Failed to write {path}: {exc}</span><br>"
            )
            return False, False

    def replace_project_text(self, query, replacement, case_sensitive=False):
        stats = {"matches": 0, "files": 0, "dirty_open_files": 0}
        if not self.project_dir or not query:
            return stats
        pattern = re.compile(
            re.escape(query),
            0 if case_sensitive else re.IGNORECASE
        )

        dirty_open_files = set()
        for path in self.iter_project_search_files():
            text = self.read_project_text(path)
            if text is None:
                continue
            new_text, count = pattern.subn(lambda _match: replacement, text)
            if count <= 0:
                continue
            ok, left_dirty = self.write_project_text(path, new_text)
            if not ok:
                continue
            stats["matches"] += count
            stats["files"] += 1
            if left_dirty:
                dirty_open_files.add(path)

        stats["dirty_open_files"] = len(dirty_open_files)
        self.append_log(
            f"<span style='color:#98c379'>[Replace] {stats['matches']} matches in {stats['files']} files.</span><br>"
        )
        return stats

    def zoom_editors(self, delta):
        delta = int(delta or 0)
        if delta == 0:
            return
        self.set_editor_font_size(self.editor_font_size + delta)

    def reset_editor_zoom(self):
        self.set_editor_font_size(10)

    def set_editor_font_size(self, point_size, save=True):
        point_size = max(8, min(24, int(point_size)))
        if point_size == self.editor_font_size:
            return
        self.editor_font_size = point_size
        self.update_editor_container_minimum_height()
        for editor in list(self.tab_files.keys()):
            if hasattr(editor, "set_code_font_size"):
                editor.set_code_font_size(point_size)
        if save:
            QSettings("MyDebugger", "Config").setValue("editor_font_size", point_size)
        self.statusBar().showMessage(f"Editor font size: {point_size} pt", 1200)

    def current_editor_location(self, editor=None):
        if editor is None:
            editor = self.active_code_editor()
        if not isinstance(editor, QPlainTextEdit):
            return None
        path = self.tab_files.get(editor, "")
        if not path:
            return None
        cursor = editor.textCursor()
        return (
            os.path.normpath(path),
            cursor.blockNumber() + 1,
            cursor.positionInBlock()
        )

    def _locations_equal(self, left, right):
        if not left or not right:
            return False
        return (
            self.source_paths_match(left[0], right[0])
            and int(left[1]) == int(right[1])
            and int(left[2]) == int(right[2])
        )

    def push_navigation_location(self, location):
        if not location or self._nav_restoring:
            return
        if self._nav_back_stack and self._locations_equal(self._nav_back_stack[-1], location):
            return
        self._nav_back_stack.append(location)
        if len(self._nav_back_stack) > 100:
            self._nav_back_stack = self._nav_back_stack[-100:]
        self._nav_forward_stack.clear()

    def on_editor_navigation_requested(self, direction):
        if direction == "back":
            self.navigate_back()
        elif direction == "forward":
            self.navigate_forward()

    def navigate_back(self):
        current = self.current_editor_location()
        while self._nav_back_stack:
            location = self._nav_back_stack.pop()
            if self._locations_equal(location, current):
                continue
            if current:
                self._nav_forward_stack.append(current)
            if self.restore_navigation_location(location):
                return True
        self.statusBar().showMessage("No previous edit location", 1500)
        return False

    def navigate_forward(self):
        current = self.current_editor_location()
        while self._nav_forward_stack:
            location = self._nav_forward_stack.pop()
            if self._locations_equal(location, current):
                continue
            if current:
                self._nav_back_stack.append(current)
            if self.restore_navigation_location(location):
                return True
        self.statusBar().showMessage("No next edit location", 1500)
        return False

    def restore_navigation_location(self, location):
        if not location:
            return False
        path, line_num, column = location
        self._nav_restoring = True
        try:
            if not self.open_source_location(path, line_num, center=True):
                return False
            editor = self.active_code_editor()
            if isinstance(editor, QPlainTextEdit):
                self.set_editor_cursor_location(editor, line_num, column, center=True)
            return True
        finally:
            self._nav_restoring = False

    def _norm_source_path(self, path):
        if not path:
            return ""
        return os.path.normpath(str(path)).replace("\\", "/").lower()

    def source_paths_match(self, left, right):
        left_norm = self._norm_source_path(left)
        right_norm = self._norm_source_path(right)
        if not left_norm or not right_norm:
            return False
        return (
            left_norm == right_norm
            or left_norm.endswith("/" + right_norm)
            or right_norm.endswith("/" + left_norm)
        )

    def _editor_visible_center_line(self, editor):
        if not isinstance(editor, QPlainTextEdit):
            return 0

        block = editor.firstVisibleBlock()
        if not block.isValid():
            return editor.textCursor().blockNumber() + 1

        first_line = block.blockNumber() + 1
        last_line = first_line
        top = int(editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top())
        bottom = top + int(editor.blockBoundingRect(block).height())
        viewport_bottom = editor.viewport().rect().bottom()

        while block.isValid() and top <= viewport_bottom:
            if block.isVisible():
                last_line = block.blockNumber() + 1
            block = block.next()
            if not block.isValid():
                break
            top = bottom
            bottom = top + int(editor.blockBoundingRect(block).height())

        return (first_line + last_line) // 2 if last_line >= first_line else first_line

    def refresh_editor_execution_marker(self, editor):
        if not hasattr(editor, "set_execution_line"):
            return

        path = self.tab_files.get(editor, "")
        if self.current_execution_file and self.current_execution_line > 0 and self.source_paths_match(path, self.current_execution_file):
            editor.set_execution_line(self.current_execution_line)
        else:
            editor.clear_execution_line()

    def refresh_all_editor_execution_markers(self):
        for editor in list(self.tab_files.keys()):
            self.refresh_editor_execution_marker(editor)

    def clear_execution_location(self):
        self.current_execution_file = ""
        self.current_execution_line = 0
        self.refresh_all_editor_execution_markers()

    def mark_target_running(self):
        self.clear_execution_location()
        if hasattr(self, "svd_panel"):
            self.svd_panel.set_running_state(True)

    def should_follow_execution(self, file_path, line_num):
        if not file_path or line_num <= 0:
            return True

        current_editor = self.active_code_editor()
        if not isinstance(current_editor, QPlainTextEdit):
            return True

        current_path = self.tab_files.get(current_editor, "")
        if not self.source_paths_match(current_path, file_path):
            return True

        reference_line = self._editor_visible_center_line(current_editor)
        if reference_line <= 0:
            reference_line = current_editor.textCursor().blockNumber() + 1
        return abs(int(line_num) - int(reference_line)) > self.execution_follow_threshold

    def set_execution_location(self, file_path, line_num, follow=True):
        abs_path = self.resolve_source_path(file_path)
        line_num = int(line_num or 0)
        if not abs_path or not os.path.exists(abs_path) or line_num <= 0:
            return False

        self.current_execution_file = abs_path
        self.current_execution_line = line_num
        self.refresh_all_editor_execution_markers()

        if follow and self.should_follow_execution(abs_path, line_num):
            self.open_source_location(abs_path, line_num, center=True)
            self.refresh_all_editor_execution_markers()

        return True

    def resolve_source_path(self, file_path):
        if not file_path or file_path == "unknown":
            return ""

        raw = os.path.normpath(str(file_path))
        cache_key = (
            self._norm_source_path(self.project_dir),
            self._norm_source_path(raw),
        )
        cached = getattr(self, "_source_resolve_cache", {}).get(cache_key)
        if cached and os.path.exists(cached):
            return cached

        candidates = []
        if os.path.isabs(raw):
            candidates.append(raw)
        if self.project_dir:
            candidates.append(os.path.normpath(os.path.join(self.project_dir, raw)))
            candidates.append(os.path.normpath(os.path.join(self.project_dir, os.path.basename(raw))))

        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                resolved = os.path.normpath(candidate)
                self._source_resolve_cache[cache_key] = resolved
                return resolved

        if self.project_dir:
            basename = os.path.basename(raw)
            for candidate in glob.glob(os.path.join(self.project_dir, "**", basename), recursive=True):
                if self.source_paths_match(candidate, raw):
                    resolved = os.path.normpath(candidate)
                    self._source_resolve_cache[cache_key] = resolved
                    return resolved

        return raw

    def set_editor_cursor_location(self, editor, line_num, column=0, center=True):
        if not isinstance(editor, QPlainTextEdit) or not line_num or line_num <= 0:
            return False

        doc = editor.document()
        block = doc.findBlockByLineNumber(int(line_num) - 1)
        if not block.isValid():
            return False

        max_column = max(0, block.length() - 1)
        column = max(0, min(int(column or 0), max_column))
        cursor = editor.textCursor()
        cursor.setPosition(block.position() + column)
        editor.setTextCursor(cursor)
        if center:
            editor.centerCursor()
        return True

    def open_source_location(self, file_path, line_num=0, center=True):
        abs_path = self.resolve_source_path(file_path)
        if not abs_path or not os.path.exists(abs_path):
            self.append_log(f"<span style='color: #e06c75;'>[Error] Source file not found: {abs_path or file_path}</span><br>")
            return False

        editor = self.open_file_in_tab(abs_path) or self.find_open_editor_for_path(abs_path) or self.active_code_editor()
        if isinstance(editor, QPlainTextEdit) and line_num and line_num > 0:
            self.set_editor_cursor_location(editor, line_num, 0, center=center)
        self.refresh_editor_execution_marker(editor)
        return True

    def refresh_all_editor_breakpoint_markers(self):
        for editor in list(self.tab_files.keys()):
            self.refresh_editor_breakpoint_markers(editor)

    def refresh_editor_breakpoint_markers(self, editor):
        if not hasattr(editor, "set_breakpoint_markers"):
            return

        path = self.tab_files.get(editor, "")
        markers = {}
        for bp in self.iter_breakpoints():
            source_file = bp.source_file
            source_line = bp.source_line
            if not source_file or not source_line:
                source_file, source_line = self.resolve_breakpoint_location_by_addr(bp.clean_addr)
            if source_file and source_line and self.source_paths_match(path, source_file):
                markers[int(source_line)] = bool(bp.enabled)
        editor.set_breakpoint_markers(markers)

    def resolve_breakpoint_location_by_addr(self, addr):
        if not self.elf_parser:
            return "", 0
        file_path, line_num = self.elf_parser.get_line_by_pc(int(addr) & ~1)
        return file_path or "", int(line_num or 0)

    def find_breakpoint_row_by_source(self, file_path, line_num):
        line_num = int(line_num or 0)
        if not file_path or line_num <= 0:
            return -1

        for row in range(self.tbl_breakpoints.rowCount()):
            bp = self.get_breakpoint_from_row(row)
            if not bp:
                continue
            source_file = bp.source_file
            source_line = bp.source_line
            if not source_file or not source_line:
                source_file, source_line = self.resolve_breakpoint_location_by_addr(bp.clean_addr)
            if int(source_line or 0) == line_num and self.source_paths_match(file_path, source_file):
                return row
        return -1

    def find_breakpoint_row_by_addr(self, addr):
        clean_addr = int(addr) & ~1
        for row in range(self.tbl_breakpoints.rowCount()):
            item = self.tbl_breakpoints.item(row, 1)
            if item and item.data(Qt.ItemDataRole.UserRole) == clean_addr:
                return row
        return -1

    def on_editor_breakpoint_toggled(self, editor, line_num):
        source_file = self.tab_files.get(editor, "")
        if not source_file:
            return

        existing_row = self.find_breakpoint_row_by_source(source_file, line_num)
        if existing_row >= 0:
            bp = self.get_breakpoint_from_row(existing_row)
            if bp:
                self.remove_breakpoint_row(bp.clean_addr)
            return

        if not self.elf_parser:
            QMessageBox.warning(self, "Breakpoint Error", "Load an ELF file before setting source breakpoints.")
            return

        addr = self.elf_parser.get_addr_by_line(source_file, int(line_num))
        if addr is None:
            QMessageBox.warning(
                self,
                "Breakpoint Error",
                f"No executable address was found for {os.path.basename(source_file)}:{line_num}."
            )
            return

        label = f"{os.path.basename(source_file)}:{int(line_num)}"
        self.add_breakpoint(addr, label, source_file=source_file, source_line=int(line_num))

    def on_editor_jump_requested(self, editor, word):
        word = (word or "").strip()
        if not word:
            return
        origin = self.current_editor_location(editor)
        if hasattr(self, "request_clangd_definition") and self.request_clangd_definition(editor, word, origin):
            return
        if self.jump_to_symbol(word):
            destination = self.current_editor_location()
            if origin and not self._locations_equal(origin, destination):
                self.push_navigation_location(origin)
            return
        else:
            self.statusBar().showMessage(f"Cannot find source location for '{word}'", 3000)

    def jump_to_symbol(self, word):
        if not word or not self.elf_parser:
            return False

        function = self.elf_parser.get_function(word)
        if not function:
            for candidate in self.elf_parser.functions:
                name = candidate.get("name", "")
                simple_name = name.split("(")[0].split("::")[-1]
                if simple_name == word:
                    function = candidate
                    break

        if function and function.get("file") and function.get("line"):
            return self.open_source_location(function["file"], function["line"])

        symbol = self.symbol_lookup.get(word)
        if symbol:
            if symbol.source_file and symbol.source_line:
                return self.open_source_location(symbol.source_file, symbol.source_line)
            source_file, source_line = self.resolve_breakpoint_location_by_addr(symbol.addr)
            if source_file and source_line:
                return self.open_source_location(source_file, source_line)

        return False

