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
    QAbstractItemView, QInputDialog, QDialog, QDialogButtonBox, QApplication,
    QComboBox, QLabel, QFrame, QTabWidget, QTabBar, QSpacerItem, QSizePolicy,
    QPlainTextEdit, QTreeView, QMenu, QTextEdit, QCheckBox
)
from PyQt6.QtCore import Qt, QSettings, QTimer, QRegularExpression, QRect, QRectF, QSize, QPoint, QPointF, pyqtSignal, QEvent
from PyQt6.QtGui import QKeySequence, QShortcut, QSyntaxHighlighter, \
    QTextCharFormat, QColor, QFont, QFileSystemModel, QPainter, QTextFormat, QPolygonF, \
    QFontDatabase, QTextCursor, QIcon, QPen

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


def create_code_font(point_size=10):
    preferred_families = ["JetBrains Mono", "Cascadia Mono", "Consolas", "Courier New"]
    available_families = set(QFontDatabase.families())
    family = next((name for name in preferred_families if name in available_families), "monospace")
    font = QFont(family, point_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    font.setPointSize(int(point_size))
    return font


_PYOCD_TARGET_CATALOG = None


def _join_text(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(v) for v in value if v is not None and str(v).strip())
    return str(value).strip()


def load_pyocd_target_catalog():
    global _PYOCD_TARGET_CATALOG
    if _PYOCD_TARGET_CATALOG is not None:
        return _PYOCD_TARGET_CATALOG

    catalog = []
    try:
        from pyocd.tools.lists import ListGenerator
        from pyocd.board.board_ids import BOARD_ID_TO_INFO
    except Exception:
        _PYOCD_TARGET_CATALOG = []
        return _PYOCD_TARGET_CATALOG

    entries_by_name = {}
    try:
        data = ListGenerator.list_targets()
        for entry in data.get("targets", []):
            name = str(entry.get("name", "")).strip()
            if not name:
                continue
            families = _join_text(entry.get("part_families", ""))
            part_number = str(entry.get("part_number", name)).strip()
            vendor = str(entry.get("vendor", "")).strip()
            source = str(entry.get("source", "builtin")).strip() or "builtin"
            entries_by_name[name] = {
                "name": name,
                "part_number": part_number,
                "vendor": vendor,
                "families": families,
                "source": source,
                "board_names": [],
                "search_text": "",
            }
    except Exception:
        entries_by_name = {}

    try:
        for board_id, info in BOARD_ID_TO_INFO.items():
            board_name = str(getattr(info, "name", "") or "").strip()
            target_name = str(getattr(info, "target", "") or "").strip()
            if not target_name:
                continue
            board_label = board_name or board_id
            entry = entries_by_name.get(target_name)
            if entry is None:
                entry = {
                    "name": target_name,
                    "part_number": target_name,
                    "vendor": "board",
                    "families": "",
                    "source": f"board:{board_label}",
                    "board_names": [],
                    "search_text": "",
                }
                entries_by_name[target_name] = entry
            if board_label:
                alias = f"{board_label} ({board_id})" if board_name else board_id
                if alias not in entry["board_names"]:
                    entry["board_names"].append(alias)
            if entry["source"] == "builtin" and board_label:
                entry["source"] = f"board:{board_label}"
    except Exception:
        pass

    for entry in entries_by_name.values():
        search_bits = [
            entry.get("name", ""),
            entry.get("part_number", ""),
            entry.get("vendor", ""),
            entry.get("families", ""),
            entry.get("source", ""),
            " ".join(entry.get("board_names", [])),
        ]
        entry["search_text"] = " ".join(bit for bit in search_bits if bit).lower()
        entry["board_display"] = ", ".join(entry.get("board_names", []))

    catalog = [
        {
            "name": "",
            "part_number": "",
            "vendor": "",
            "families": "",
            "source": "auto",
            "board_names": [],
            "board_display": "Auto",
            "search_text": "auto",
        }
    ]
    catalog.extend(sorted(entries_by_name.values(), key=lambda item: item["name"].lower()))
    _PYOCD_TARGET_CATALOG = catalog
    return _PYOCD_TARGET_CATALOG


class PyOCDTargetDialog(QDialog):
    def __init__(self, current_target="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("PyOCD Target")
        self.resize(900, 560)
        self._resolved_target = ""
        self._entries = load_pyocd_target_catalog()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.le_search = QLineEdit()
        self.le_search.setPlaceholderText("Search")
        self.le_search.setText(current_target or "")
        layout.addWidget(self.le_search)

        self.table = AutoTableWidget(0, 4, [0.38, 0.32, 0.15, 0.15])
        self.table.setHorizontalHeaderLabels(["Target", "Board / Source", "Vendor", "Families"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(lambda *_: self.accept())
        layout.addWidget(self.table, 1)

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

        self._populate()
        self.le_search.textChanged.connect(self._filter_rows)
        self.le_search.returnPressed.connect(self.accept)
        self._filter_rows(self.le_search.text())

    def _populate(self):
        self.table.setRowCount(len(self._entries))
        for row, entry in enumerate(self._entries):
            target = entry.get("name", "")
            board_text = entry.get("board_display", "") or entry.get("source", "")
            vendor = entry.get("vendor", "")
            families = entry.get("families", "")
            if not families:
                families = entry.get("part_number", "")

            name_item = QTableWidgetItem(target if target else "Auto")
            name_item.setData(Qt.ItemDataRole.UserRole, target)
            name_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            if not target:
                name_item.setForeground(QColor("#61afef"))
            self.table.setItem(row, 0, name_item)

            source_item = QTableWidgetItem(board_text if board_text else "Auto")
            source_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 1, source_item)

            vendor_item = QTableWidgetItem(vendor)
            vendor_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 2, vendor_item)

            family_item = QTableWidgetItem(families)
            family_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 3, family_item)

        self.table.resizeRowsToContents()

    def _filter_rows(self, text):
        query = (text or "").strip().lower()
        first_visible = -1
        for row, entry in enumerate(self._entries):
            visible = (not query) or (query in entry.get("search_text", ""))
            self.table.setRowHidden(row, not visible)
            if visible and first_visible < 0:
                first_visible = row

        if first_visible >= 0:
            current_row = self.table.currentRow()
            if current_row < 0 or self.table.isRowHidden(current_row):
                self.table.selectRow(first_visible)
        else:
            self.table.clearSelection()

    def _resolve_text_target(self, text):
        query = (text or "").strip()
        if not query:
            return ""
        lowered = query.lower()
        for entry in self._entries:
            if not entry.get("name"):
                continue
            candidates = {
                entry.get("name", ""),
                entry.get("part_number", ""),
                entry.get("board_display", ""),
                entry.get("source", ""),
            }
            candidates.update(entry.get("board_names", []))
            for candidate in candidates:
                if candidate and lowered == str(candidate).strip().lower():
                    return entry["name"]
        return query

    def accept(self):
        row = self.table.currentRow()
        if row >= 0 and not self.table.isRowHidden(row):
            target = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self._resolved_target = str(target or "").strip()
        else:
            self._resolved_target = self._resolve_text_target(self.le_search.text())
        super().accept()

    def selected_target(self):
        return self._resolved_target


# ----------------- C/C++ 语法高亮类 -----------------
class CCppHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.commentStartExpression = QRegularExpression(r"/\*")
        self.commentEndExpression = QRegularExpression(r"\*/")
        self.highlightingRules = []
        self.refresh_theme()

    def _is_dark_mode(self):
        app = QApplication.instance()
        if app is None:
            return True
        value = app.property("is_dark_mode")
        return True if value is None else bool(value)

    def _make_format(self, color, bold=False, italic=False):
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        fmt.setFontItalic(bool(italic))
        return fmt

    def _syntax_colors(self):
        if self._is_dark_mode():
            return {
                "keyword": "#c678dd",
                "type": "#e5c07b",
                "preprocessor": "#e5c07b",
                "function": "#61afef",
                "number": "#d19a66",
                "string": "#98c379",
                "comment": "#5c6370",
            }
        return {
            "keyword": "#a626a4",
            "type": "#986801",
            "preprocessor": "#c18401",
            "function": "#4078f2",
            "number": "#986801",
            "string": "#50a14f",
            "comment": "#a0a1a7",
        }

    def refresh_theme(self):
        colors = self._syntax_colors()
        self.highlightingRules = []

        keywordFormat = self._make_format(colors["keyword"], bold=True)
        keywords = ["return", "if", "else", "for", "while", "do", "switch",
                    "case", "default", "break", "continue", "struct", "class",
                    "public", "private", "protected", "static", "const",
                    "inline", "namespace", "using", "template", "typename",
                    "new", "delete", "sizeof", "typedef", "virtual", "override",
                    "extern", "volatile", "nullptr"]
        for word in keywords:
            self.highlightingRules.append(
                (QRegularExpression(rf"\b{word}\b"), keywordFormat))

        typeFormat = self._make_format(colors["type"])
        types = ["int", "float", "double", "char", "void", "bool", "unsigned",
                 "signed", "short", "long", "size_t", "uint8_t", "uint16_t",
                 "uint32_t", "int8_t", "int16_t", "int32_t", "auto"]
        for word in types:
            self.highlightingRules.append(
                (QRegularExpression(rf"\b{word}\b"), typeFormat))

        preprocessorFormat = self._make_format(colors["preprocessor"])
        self.highlightingRules.append(
            (QRegularExpression(r"#[^\n]*"), preprocessorFormat))

        functionFormat = self._make_format(colors["function"])
        self.highlightingRules.append(
            (QRegularExpression(r"\b[A-Za-z0-9_]+(?=\()"), functionFormat))

        numberFormat = self._make_format(colors["number"])
        self.highlightingRules.append((QRegularExpression(
            r"\b[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?([fFlL]?)\b"), numberFormat))
        self.highlightingRules.append(
            (QRegularExpression(r"\B\.[0-9]+([eE][+-]?[0-9]+)?([fFlL]?)\b"),
             numberFormat))
        self.highlightingRules.append(
            (QRegularExpression(r"\b0[xX][0-9a-fA-F]+\b"), numberFormat))

        stringFormat = self._make_format(colors["string"])
        self.highlightingRules.append(
            (QRegularExpression(r"\"[^\"]*\""), stringFormat))
        self.highlightingRules.append(
            (QRegularExpression(r"\'[^\']*\'"), stringFormat))

        self.singleLineCommentFormat = self._make_format(colors["comment"], italic=True)
        self.highlightingRules.append(
            (QRegularExpression(r"//[^\n]*"), self.singleLineCommentFormat))

        self.multiLineCommentFormat = self._make_format(colors["comment"], italic=True)
        self.rehighlight()

    def highlightBlock(self, text):
        for pattern, fmt in self.highlightingRules:
            matchIterator = pattern.globalMatch(text)
            while matchIterator.hasNext():
                match = matchIterator.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)

        self.setCurrentBlockState(0)
        startIndex = 0
        if self.previousBlockState() != 1:
            match = self.commentStartExpression.match(text)
            startIndex = match.capturedStart()

        while startIndex >= 0:
            match = self.commentEndExpression.match(text, startIndex)
            endIndex = match.capturedStart()
            commentLength = 0
            if endIndex == -1:
                self.setCurrentBlockState(1)
                commentLength = len(text) - startIndex
            else:
                commentLength = endIndex - startIndex + match.capturedLength()
            self.setFormat(startIndex, commentLength, self.multiLineCommentFormat)
            match = self.commentStartExpression.match(text, startIndex + commentLength)
            startIndex = match.capturedStart()


class CMakeHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.highlightingRules = []
        self.refresh_theme()

    def _is_dark_mode(self):
        app = QApplication.instance()
        if app is None:
            return True
        value = app.property("is_dark_mode")
        return True if value is None else bool(value)

    def _make_format(self, color, bold=False, italic=False):
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        fmt.setFontItalic(bool(italic))
        return fmt

    def _syntax_colors(self):
        if self._is_dark_mode():
            return {
                "command": "#61afef",
                "keyword": "#c678dd",
                "variable": "#56b6c2",
                "string": "#98c379",
                "number": "#d19a66",
                "comment": "#5c6370",
            }
        return {
            "command": "#4078f2",
            "keyword": "#a626a4",
            "variable": "#0184bc",
            "string": "#50a14f",
            "number": "#986801",
            "comment": "#a0a1a7",
        }

    def refresh_theme(self):
        colors = self._syntax_colors()
        self.highlightingRules = []

        command_format = self._make_format(colors["command"])
        commands = [
            "add_compile_definitions", "add_compile_options", "add_custom_command",
            "add_custom_target", "add_definitions", "add_executable",
            "add_library", "add_subdirectory", "cmake_minimum_required",
            "configure_file", "enable_language", "file", "find_package",
            "get_filename_component", "include", "include_directories",
            "link_directories", "list", "message", "option", "project",
            "set", "set_property", "target_compile_definitions",
            "target_compile_features", "target_compile_options",
            "target_include_directories", "target_link_libraries",
            "target_link_options", "target_sources"
        ]
        for word in commands:
            self.highlightingRules.append(
                (QRegularExpression(rf"(?i)\b{word}\b(?=\s*\()"), command_format))
        self.highlightingRules.append(
            (QRegularExpression(r"(?i)\b[A-Za-z_][A-Za-z0-9_]*(?=\s*\()"), command_format))

        keyword_format = self._make_format(colors["keyword"], bold=True)
        keywords = [
            "if", "elseif", "else", "endif", "foreach", "endforeach",
            "while", "endwhile", "function", "endfunction", "macro",
            "endmacro", "return", "break", "continue", "AND", "OR", "NOT",
            "ON", "OFF", "TRUE", "FALSE", "STREQUAL", "MATCHES", "EXISTS",
            "DEFINED", "CACHE", "FORCE", "PUBLIC", "PRIVATE", "INTERFACE"
        ]
        for word in keywords:
            self.highlightingRules.append(
                (QRegularExpression(rf"(?i)\b{word}\b"), keyword_format))

        variable_format = self._make_format(colors["variable"])
        self.highlightingRules.append(
            (QRegularExpression(r"\$\{[^}\n]+\}"), variable_format))
        self.highlightingRules.append(
            (QRegularExpression(r"\$<[^>\n]+>"), variable_format))

        string_format = self._make_format(colors["string"])
        self.highlightingRules.append(
            (QRegularExpression(r"\"([^\"\\]|\\.)*\""), string_format))

        number_format = self._make_format(colors["number"])
        self.highlightingRules.append(
            (QRegularExpression(r"\b[0-9]+(\.[0-9]+)?\b"), number_format))

        comment_format = self._make_format(colors["comment"], italic=True)
        self.highlightingRules.append(
            (QRegularExpression(r"#[^\n]*"), comment_format))
        self.rehighlight()

    def highlightBlock(self, text):
        for pattern, fmt in self.highlightingRules:
            match_iterator = pattern.globalMatch(text)
            while match_iterator.hasNext():
                match = match_iterator.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)


class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setObjectName("LineNumberArea")

    def sizeHint(self):
        return QSize(self.editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self.editor.line_number_area_paint_event(event)

    def mousePressEvent(self, event):
        self.editor.line_number_area_mouse_press_event(event)

    def mouseMoveEvent(self, event):
        self.editor.line_number_area_mouse_move_event(event)

    def leaveEvent(self, event):
        self.setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)


class CodeEditor(QPlainTextEdit):
    sig_breakpoint_toggled = pyqtSignal(object, int)
    sig_jump_requested = pyqtSignal(object, str)
    sig_navigation_requested = pyqtSignal(str)
    sig_zoom_requested = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CodeEditor")
        self.line_number_area = LineNumberArea(self)
        self.breakpoint_markers = {}
        self.execution_line = 0
        self.search_ranges = []
        self.current_search_range = None
        self._jump_hover_range = None
        self._last_mouse_pos = QPoint()
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setMouseTracking(True)
        self.line_number_area.setMouseTracking(True)

        self.set_code_font_size(10)
        self.setCursorWidth(2)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.cursorPositionChanged.connect(self.highlight_current_line)
        self.update_line_number_area_width(0)
        self.highlight_current_line()

    def refresh_theme(self):
        self._apply_code_editor_stylesheet()
        highlighter = getattr(self, "highlighter", None)
        if hasattr(highlighter, "refresh_theme"):
            highlighter.refresh_theme()
        self.highlight_current_line()
        self.line_number_area.update()

    def _apply_code_editor_stylesheet(self):
        font = self.font()
        point_size = max(1, int(font.pointSize() or 10))
        if self.is_dark_mode():
            bg = "#282c34"
            fg = "#abb2bf"
            selection_bg = "#3e5f9f"
            selection_fg = "#ffffff"
        else:
            bg = "#fafafa"
            fg = "#383a42"
            selection_bg = "#d7e7ff"
            selection_fg = "#383a42"
        self.setStyleSheet(
            f"font-family: '{font.family()}'; "
            f"font-size: {point_size}pt; "
            f"background-color: {bg}; "
            f"color: {fg}; "
            "border: none; "
            "padding: 0; "
            f"selection-background-color: {selection_bg}; "
            f"selection-color: {selection_fg};"
        )

    def set_code_font_size(self, point_size):
        font = create_code_font(int(point_size))
        self.setFont(font)
        self.document().setDefaultFont(font)
        self._apply_code_editor_stylesheet()
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.update_line_number_area_width(0)
        self.highlight_current_line()

    def set_breakpoint_markers(self, markers):
        self.breakpoint_markers = {
            int(line): bool(enabled)
            for line, enabled in (markers or {}).items()
            if int(line) > 0
        }
        self.line_number_area.update()

    def set_execution_line(self, line_num):
        self.execution_line = max(0, int(line_num or 0))
        self.highlight_current_line()
        self.line_number_area.update()

    def clear_execution_line(self):
        self.set_execution_line(0)

    def set_search_ranges(self, ranges, current_range=None):
        self.search_ranges = [
            (int(start), int(length))
            for start, length in (ranges or [])
            if int(length) > 0
        ]
        self.current_search_range = current_range
        self.highlight_current_line()

    def clear_search_ranges(self):
        self.set_search_ranges([])

    def is_dark_mode(self):
        app = QApplication.instance()
        if app is None:
            return True
        value = app.property("is_dark_mode")
        return True if value is None else bool(value)

    def editor_colors(self):
        if self.is_dark_mode():
            return {
                "current_line": QColor("#2c313a"),
                "execution_line": QColor("#35311f"),
                "line_number_area": QColor("#1f2329"),
                "current_number": QColor("#abb2bf"),
                "execution_number": QColor("#e5c07b"),
                "line_number": QColor("#5c6370"),
                "breakpoint": QColor("#e06c75"),
                "breakpoint_border": QColor("#be5046"),
                "breakpoint_disabled": QColor("#5c6370"),
                "gutter_hover": QColor("#313743"),
                "execution_arrow": QColor("#e5c07b"),
                "search_match": QColor("#3b4048"),
                "search_current": QColor("#528bff"),
                "search_current_text": QColor("#ffffff"),
                "jump_link": QColor("#61afef"),
            }
        return {
            "current_line": QColor("#f0f2f5"),
            "execution_line": QColor("#fff4ce"),
            "line_number_area": QColor("#f4f4f4"),
            "current_number": QColor("#383a42"),
            "execution_number": QColor("#c18401"),
            "line_number": QColor("#a0a1a7"),
            "breakpoint": QColor("#e45649"),
            "breakpoint_border": QColor("#ca3f36"),
            "breakpoint_disabled": QColor("#a0a1a7"),
            "gutter_hover": QColor("#e6e9ef"),
            "execution_arrow": QColor("#c18401"),
            "search_match": QColor("#fff0b3"),
            "search_current": QColor("#4078f2"),
            "search_current_text": QColor("#ffffff"),
            "jump_link": QColor("#2563eb"),
        }

    def breakpoint_gutter_width(self):
        return 28

    def line_number_area_width(self):
        digits = len(str(max(1, self.blockCount())))
        return self.breakpoint_gutter_width() + 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def update_line_number_area_width(self, _):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_number_area(self, rect, dy):
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.XButton1:
            self.sig_navigation_requested.emit("back")
            event.accept()
            return
        if event.button() == Qt.MouseButton.XButton2:
            self.sig_navigation_requested.emit("forward")
            event.accept()
            return
        if self._is_jump_mouse_event(event):
            word = self.word_at_position(event.position().toPoint())
            if word:
                self.sig_jump_requested.emit(self, word)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        self._last_mouse_pos = event.position().toPoint()
        modifiers = event.modifiers() | QApplication.keyboardModifiers()
        self.update_jump_hover(self._last_mouse_pos, modifiers)
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_F12:
            word = self.word_under_cursor()
            if word:
                self.sig_jump_requested.emit(self, word)
                event.accept()
                return
        if event.key() in {Qt.Key.Key_Control, Qt.Key.Key_Meta}:
            self.update_jump_hover(self._last_mouse_pos, event.modifiers() | QApplication.keyboardModifiers())
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        super().keyReleaseEvent(event)
        if event.key() in {Qt.Key.Key_Control, Qt.Key.Key_Meta}:
            self.update_jump_hover(self._last_mouse_pos, QApplication.keyboardModifiers())

    def leaveEvent(self, event):
        self.clear_jump_hover()
        super().leaveEvent(event)

    def focusOutEvent(self, event):
        self.clear_jump_hover()
        super().focusOutEvent(event)

    def wheelEvent(self, event):
        modifiers = event.modifiers() | QApplication.keyboardModifiers()
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y() or event.pixelDelta().y()
            if delta:
                self.sig_zoom_requested.emit(1 if delta > 0 else -1)
                event.accept()
                return
        super().wheelEvent(event)

    def _is_jump_mouse_event(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            return True
        return (
            event.button() == Qt.MouseButton.LeftButton
            and bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        )

    def word_at_position(self, pos):
        cursor = self.cursorForPosition(pos)
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        return cursor.selectedText().strip()

    def jump_word_at_position(self, pos):
        if not self.viewport().rect().contains(pos):
            return None, ""
        cursor = self.cursorForPosition(pos)
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        word = cursor.selectedText().strip()
        if not re.match(r"^[A-Za-z_~][A-Za-z0-9_:~]*$", word or ""):
            return None, ""
        return cursor, word

    def update_jump_hover(self, pos, modifiers):
        if not (modifiers & Qt.KeyboardModifier.ControlModifier):
            self.clear_jump_hover()
            return
        cursor, word = self.jump_word_at_position(pos)
        if cursor is None or not word:
            self.clear_jump_hover()
            return
        next_range = (cursor.selectionStart(), cursor.selectionEnd() - cursor.selectionStart())
        if self._jump_hover_range == next_range:
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
            return
        self._jump_hover_range = next_range
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.highlight_current_line()

    def clear_jump_hover(self):
        if self._jump_hover_range is None:
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
            return
        self._jump_hover_range = None
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        self.highlight_current_line()

    def word_under_cursor(self):
        cursor = self.textCursor()
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        return cursor.selectedText().strip()

    def line_number_at_gutter_pos(self, y):
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())

        while block.isValid() and top <= y:
            if block.isVisible() and top <= y <= bottom:
                return block_number + 1
            block = block.next()
            block_number += 1
            top = bottom
            if block.isValid():
                bottom = top + int(self.blockBoundingRect(block).height())
        return 0

    def line_number_area_mouse_press_event(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if event.position().x() > self.breakpoint_gutter_width():
            return
        line = self.line_number_at_gutter_pos(int(event.position().y()))
        if line > 0:
            self.sig_breakpoint_toggled.emit(self, line)
            event.accept()

    def line_number_area_mouse_move_event(self, event):
        if event.position().x() <= self.breakpoint_gutter_width():
            self.line_number_area.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.line_number_area.setCursor(Qt.CursorShape.ArrowCursor)

    def highlight_current_line(self):
        colors = self.editor_colors()
        selections = []

        current_selection = QTextEdit.ExtraSelection()
        current_selection.format.setBackground(colors["current_line"])
        current_selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        current_selection.cursor = self.textCursor()
        current_selection.cursor.clearSelection()
        selections.append(current_selection)

        if self.execution_line > 0:
            block = self.document().findBlockByLineNumber(self.execution_line - 1)
            if block.isValid():
                execution_selection = QTextEdit.ExtraSelection()
                execution_selection.format.setBackground(colors["execution_line"])
                execution_selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                execution_selection.cursor = self.textCursor()
                execution_selection.cursor.setPosition(block.position())
                execution_selection.cursor.clearSelection()
                selections.append(execution_selection)

        for search_range in self.search_ranges[:2000]:
            start, length = search_range
            selection = QTextEdit.ExtraSelection()
            if self.current_search_range == search_range:
                selection.format.setBackground(colors["search_current"])
                selection.format.setForeground(colors["search_current_text"])
            else:
                selection.format.setBackground(colors["search_match"])
            cursor = self.textCursor()
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            selection.cursor = cursor
            selections.append(selection)

        if self._jump_hover_range:
            start, length = self._jump_hover_range
            if length > 0:
                selection = QTextEdit.ExtraSelection()
                selection.format.setForeground(colors["jump_link"])
                selection.format.setUnderlineColor(colors["jump_link"])
                selection.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
                cursor = self.textCursor()
                cursor.setPosition(start)
                cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
                selection.cursor = cursor
                selections.append(selection)

        self.setExtraSelections(selections)

    def _draw_execution_arrow(self, painter, top):
        colors = self.editor_colors()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        center_y = top + self.fontMetrics().height() // 2
        half_height = max(4, self.fontMetrics().height() // 4)
        points = QPolygonF([
            QPointF(5.0, float(center_y - half_height)),
            QPointF(13.0, float(center_y)),
            QPointF(5.0, float(center_y + half_height)),
        ])
        painter.setBrush(colors["execution_arrow"])
        painter.setPen(colors["execution_arrow"])
        painter.drawPolygon(points)

    def line_number_area_paint_event(self, event):
        colors = self.editor_colors()
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), colors["line_number_area"])

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())
        current_block = self.textCursor().blockNumber()
        gutter_width = self.breakpoint_gutter_width()
        text_width = self.line_number_area.width() - gutter_width - 6

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                line = block_number + 1
                if line == self.execution_line:
                    self._draw_execution_arrow(painter, top)
                if line in self.breakpoint_markers:
                    enabled = self.breakpoint_markers.get(line, True)
                    radius = 5
                    center_y = top + self.fontMetrics().height() // 2
                    color = colors["breakpoint"] if enabled else colors["breakpoint_disabled"]
                    painter.setBrush(color)
                    painter.setPen(colors["breakpoint_border"] if enabled else colors["breakpoint_disabled"])
                    painter.drawEllipse(
                        gutter_width - 13,
                        center_y - radius,
                        radius * 2,
                        radius * 2
                    )
                if line == self.execution_line:
                    number_color = colors["execution_number"]
                else:
                    number_color = colors["current_number"] if block_number == current_block else colors["line_number"]
                painter.setPen(number_color)
                painter.drawText(
                    gutter_width, top, text_width, self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight, str(line))
            block = block.next()
            block_number += 1
            top = bottom
            if block.isValid():
                bottom = top + int(self.blockBoundingRect(block).height())


# ----------------- 带宽高带宽容性判定 -----------------
def check_bandwidth_feasibility(addr_size_list, freq):
    if not addr_size_list:
        return True
    sorted_items = sorted(addr_size_list, key=lambda x: x[0])
    total_bytes = 0
    num_blocks = 1
    curr_start = sorted_items[0][0]
    curr_end = curr_start + max(4, sorted_items[0][1])

    for addr, size in sorted_items[1:]:
        s = max(4, size)
        if addr - curr_end <= 256:
            curr_end = max(curr_end, addr + s)
        else:
            total_bytes += (curr_end - curr_start)
            curr_start = addr
            curr_end = addr + s
            num_blocks += 1
    total_bytes += (curr_end - curr_start)

    virtual_bytes_per_read = total_bytes + (num_blocks * 375)
    return (virtual_bytes_per_read * freq) <= 750000


class GlobalSearchDialog(QDialog):
    def __init__(self, owner, replace_mode=False, query=""):
        super().__init__(owner)
        self.owner = owner
        self.replace_mode = bool(replace_mode)
        self.results = []

        self.setWindowTitle("Replace in Files" if self.replace_mode else "Find in Files")
        self.resize(960, 640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        scope_text = owner.project_dir or "No project opened"
        self.lbl_scope = QLabel(f"Scope: {scope_text}")
        self.lbl_scope.setObjectName("SearchScopeLabel")
        layout.addWidget(self.lbl_scope)

        query_row = QHBoxLayout()
        query_row.setSpacing(6)
        query_row.addWidget(QLabel("Find:"))
        self.le_query = QLineEdit()
        self.le_query.setPlaceholderText("Text to find")
        self.le_query.setText(query or "")
        query_row.addWidget(self.le_query, 1)
        self.chk_case = QCheckBox("Match case")
        query_row.addWidget(self.chk_case)
        self.btn_search = QPushButton("Search")
        self.btn_search.setToolTip("Find in Files (Ctrl+Shift+F)")
        self.btn_search.clicked.connect(self.run_search)
        query_row.addWidget(self.btn_search)
        layout.addLayout(query_row)

        self.replace_row = QWidget()
        replace_layout = QHBoxLayout(self.replace_row)
        replace_layout.setContentsMargins(0, 0, 0, 0)
        replace_layout.setSpacing(6)
        replace_layout.addWidget(QLabel("Replace:"))
        self.le_replace = QLineEdit()
        self.le_replace.setPlaceholderText("Replacement text")
        replace_layout.addWidget(self.le_replace, 1)
        self.btn_replace_all = QPushButton("Replace All")
        self.btn_replace_all.setObjectName("SearchReplaceButton")
        self.btn_replace_all.clicked.connect(self.replace_all)
        replace_layout.addWidget(self.btn_replace_all)
        layout.addWidget(self.replace_row)
        self.replace_row.setVisible(self.replace_mode)

        self.lbl_status = QLabel("Ready")
        self.lbl_status.setObjectName("SearchStatusLabel")
        layout.addWidget(self.lbl_status)

        self.tbl_results = AutoTableWidget(0, 3, [0.26, 0.10, 0.64])
        self.tbl_results.setObjectName("SearchResultsTable")
        self.tbl_results.setHorizontalHeaderLabels(["File", "Line", "Preview"])
        self.tbl_results.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_results.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tbl_results.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_results.doubleClicked.connect(self.open_selected_result)
        self.tbl_results.setAlternatingRowColors(True)
        layout.addWidget(self.tbl_results, 1)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

        self.le_query.returnPressed.connect(self.run_search)
        shortcut_close = QShortcut(QKeySequence("Esc"), self)
        shortcut_close.activated.connect(self.reject)
        shortcut_open = QShortcut(QKeySequence("Return"), self.tbl_results)
        shortcut_open.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut_open.activated.connect(self.open_selected_result)

        self.le_query.setFocus()
        self.le_query.selectAll()
        if query:
            QTimer.singleShot(0, self.run_search)

    def run_search(self):
        query = self.le_query.text()
        if not query:
            self.results = []
            self.tbl_results.setRowCount(0)
            self.lbl_status.setText("Enter text to search.")
            return
        if not self.owner.project_dir:
            QMessageBox.warning(self, "Find in Files", "Open a project before searching in files.")
            return

        self.btn_search.setEnabled(False)
        self.lbl_status.setText("Searching...")
        QApplication.processEvents()
        try:
            self.results = self.owner.search_project_text(
                query,
                case_sensitive=self.chk_case.isChecked()
            )
        finally:
            self.btn_search.setEnabled(True)
        self.populate_results()

    def populate_results(self):
        self.tbl_results.setRowCount(len(self.results))
        for row, result in enumerate(self.results):
            file_item = QTableWidgetItem(result.get("rel_path", result.get("path", "")))
            file_item.setData(Qt.ItemDataRole.UserRole, result)
            line_item = QTableWidgetItem(str(result.get("line", "")))
            preview_item = QTableWidgetItem(result.get("preview", ""))
            for item in (file_item, line_item, preview_item):
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.tbl_results.setItem(row, 0, file_item)
            self.tbl_results.setItem(row, 1, line_item)
            self.tbl_results.setItem(row, 2, preview_item)
        if self.results:
            self.tbl_results.selectRow(0)

        files = {item.get("path") for item in self.results}
        truncated = " (limited)" if len(self.results) >= self.owner.search_result_limit else ""
        self.lbl_status.setText(
            f"{len(self.results)} matches in {len(files)} files{truncated}."
        )

    def selected_result(self):
        row = self.tbl_results.currentRow()
        if row < 0:
            return None
        item = self.tbl_results.item(row, 0)
        if not item:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def open_selected_result(self):
        result = self.selected_result()
        if not result:
            return
        self.owner.open_search_result(result)

    def replace_all(self):
        query = self.le_query.text()
        if not query:
            self.lbl_status.setText("Enter text to replace.")
            return
        if not self.owner.project_dir:
            QMessageBox.warning(self, "Replace in Files", "Open a project before replacing in files.")
            return

        matches = self.owner.search_project_text(
            query,
            case_sensitive=self.chk_case.isChecked()
        )
        if not matches:
            self.results = []
            self.populate_results()
            return

        files = {item.get("path") for item in matches}
        reply = QMessageBox.question(
            self,
            "Replace in Files",
            f"Replace {len(matches)} matches in {len(files)} files?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        stats = self.owner.replace_project_text(
            query,
            self.le_replace.text(),
            case_sensitive=self.chk_case.isChecked()
        )
        dirty_note = ""
        if stats.get("dirty_open_files"):
            dirty_note = f" {stats['dirty_open_files']} open modified file(s) remain unsaved."
        self.lbl_status.setText(
            f"Replaced {stats.get('matches', 0)} matches in {stats.get('files', 0)} files.{dirty_note}"
        )
        self.run_search()


class FloatingDebugDialog(QDialog):
    def __init__(self, owner, widget, title, previous_pane=None):
        super().__init__(owner, Qt.WindowType.Window)
        self.owner = owner
        self.widget = widget
        self.title = title
        self.previous_pane = previous_pane
        self._restoring = False
        self._shortcuts = []

        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, True)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, True)
        self.resize(920, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QFrame()
        header.setObjectName("FloatingWindowHeader")
        header.setFixedHeight(32)
        header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 4, 6, 4)
        header_layout.setSpacing(6)
        lbl_title = QLabel(title)
        lbl_title.setObjectName("FloatingWindowTitle")
        header_layout.addWidget(lbl_title, 1)
        self.btn_dock = owner._make_icon_button(
            "", "Dock back",
            self.dock_back,
            size=24,
            icon_kind="restore",
        )
        header_layout.addWidget(self.btn_dock)
        self.btn_close = owner._make_icon_button(
            "", "Close view",
            self.close,
            object_name="IconToolButtonWarn",
            size=24,
            icon_kind="close",
            warn=True,
        )
        header_layout.addWidget(self.btn_close)
        layout.addWidget(header)
        layout.addWidget(widget, 1)
        widget.show()
        self._install_shortcuts()

    def _add_shortcut(self, sequence, callback):
        shortcut = QShortcut(QKeySequence(sequence), self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(callback)
        self._shortcuts.append(shortcut)

    def _install_shortcuts(self):
        self._add_shortcut("F5", self.owner.continue_run)
        self._add_shortcut("F10", self.owner.step_over)
        self._add_shortcut("F11", self.owner.step_into)
        self._add_shortcut("Shift+F11", self.owner.step_out)

    def dock_back(self):
        if self.owner and not getattr(self.owner, "_closing", False):
            self.owner.restore_floating_debug_widget(self)

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self.widget, "focus_terminal"):
            widget = self.widget
            QTimer.singleShot(0, widget.focus_terminal)
        elif self.widget is not None:
            widget = self.widget
            QTimer.singleShot(0, lambda w=widget: w.setFocus(Qt.FocusReason.ActiveWindowFocusReason))

    def closeEvent(self, event):
        if not self._restoring and self.owner and not getattr(self.owner, "_closing", False):
            self.owner.close_floating_debug_dialog(self)
        event.accept()


class FloatingEditorDialog(QDialog):
    def __init__(self, owner, editor, title, previous_pane=None):
        super().__init__(owner, Qt.WindowType.Window)
        self.owner = owner
        self.editor = editor
        self.title = title
        self.previous_pane = previous_pane
        self._restoring = False
        self._shortcuts = []

        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, True)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, True)
        self.resize(980, 680)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QFrame()
        header.setObjectName("FloatingWindowHeader")
        header.setFixedHeight(32)
        header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 4, 6, 4)
        header_layout.setSpacing(6)
        self.lbl_title = QLabel(title)
        self.lbl_title.setObjectName("FloatingWindowTitle")
        header_layout.addWidget(self.lbl_title, 1)
        self.btn_dock = owner._make_icon_button(
            "", "Dock back",
            self.dock_back,
            size=24,
            icon_kind="restore",
        )
        header_layout.addWidget(self.btn_dock)
        self.btn_close = owner._make_icon_button(
            "", "Close file",
            self.close,
            object_name="IconToolButtonWarn",
            size=24,
            icon_kind="close",
            warn=True,
        )
        header_layout.addWidget(self.btn_close)
        layout.addWidget(header)
        layout.addWidget(editor, 1)
        editor.show()
        self._install_shortcuts()

    def _add_shortcut(self, sequence, callback):
        shortcut = QShortcut(QKeySequence(sequence), self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(callback)
        self._shortcuts.append(shortcut)

    def _install_shortcuts(self):
        self._add_shortcut("Ctrl+S", self.owner.save_current_file)
        self._add_shortcut("Ctrl+F", lambda: self.owner.show_find_bar(replace_mode=False))
        self._add_shortcut("Ctrl+R", lambda: self.owner.show_find_bar(replace_mode=True))
        self._add_shortcut("F5", self.owner.continue_run)
        self._add_shortcut("F10", self.owner.step_over)
        self._add_shortcut("F11", self.owner.step_into)
        self._add_shortcut("Shift+F11", self.owner.step_out)
        self._add_shortcut("Ctrl+0", self.owner.reset_editor_zoom)
        self._add_shortcut("Ctrl+-", lambda: self.owner.zoom_editors(-1))
        for sequence in ("Ctrl+=", "Ctrl++"):
            self._add_shortcut(sequence, lambda: self.owner.zoom_editors(1))
        for sequence in ("Alt+Left", "Ctrl+Alt+Left"):
            self._add_shortcut(sequence, self.owner.navigate_back)
        for sequence in ("Alt+Right", "Ctrl+Alt+Right"):
            self._add_shortcut(sequence, self.owner.navigate_forward)

    def dock_back(self):
        if self.owner and not getattr(self.owner, "_closing", False):
            self.owner.restore_floating_editor_widget(self)

    def showEvent(self, event):
        super().showEvent(event)
        if self.owner is not None and self.editor is not None:
            editor = self.editor
            self.owner._remember_active_editor(editor)
            QTimer.singleShot(0, lambda e=editor: e.setFocus(Qt.FocusReason.ActiveWindowFocusReason))

    def closeEvent(self, event):
        if not self._restoring and self.owner and not getattr(self.owner, "_closing", False):
            if not self.owner.close_floating_editor_dialog(self):
                event.ignore()
                return
        event.accept()


class FloatingToolDialog(QDialog):
    def __init__(self, owner, tool_id, frame, title, previous_area=None):
        super().__init__(owner, Qt.WindowType.Window)
        self.owner = owner
        self.tool_id = tool_id
        self.frame = frame
        self.title = title
        self.previous_area = previous_area
        self._restoring = False
        self._shortcuts = []

        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, True)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, True)
        self.resize(420, 620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(frame)
        frame.show()
        self._install_shortcuts()

    def _add_shortcut(self, sequence, callback):
        shortcut = QShortcut(QKeySequence(sequence), self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(callback)
        self._shortcuts.append(shortcut)

    def _install_shortcuts(self):
        self._add_shortcut("F5", self.owner.continue_run)
        self._add_shortcut("F10", self.owner.step_over)
        self._add_shortcut("F11", self.owner.step_into)
        self._add_shortcut("Shift+F11", self.owner.step_out)

    def showEvent(self, event):
        super().showEvent(event)
        if self.frame is not None:
            frame = self.frame
            QTimer.singleShot(0, lambda f=frame: f.setFocus(Qt.FocusReason.ActiveWindowFocusReason))

    def closeEvent(self, event):
        if not self._restoring and self.owner and not getattr(self.owner, "_closing", False):
            self.owner.close_floating_tool_window(self)
        event.accept()


class ToolWindowFrame(QWidget):
    def __init__(self, owner, tool_id, title, content, icon_kind=None):
        super().__init__()
        self.owner = owner
        self.tool_id = tool_id
        self.title = title
        self.content = content
        self.setObjectName("ToolWindowFrame")
        self.setProperty("toolWindowId", tool_id)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.header = QFrame()
        self.header.setObjectName("ToolWindowHeader")
        self.header.setProperty("toolWindowId", tool_id)
        self.header.setCursor(Qt.CursorShape.SizeAllCursor)
        self.header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.header.customContextMenuRequested.connect(
            lambda pos, tid=tool_id: owner.show_tool_window_menu(tid, pos)
        )
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(8, 3, 5, 3)
        header_layout.setSpacing(6)

        self.icon_label = QLabel("")
        self.icon_label.setObjectName("ToolWindowIcon")
        self.icon_label.setProperty("toolWindowId", tool_id)
        self.icon_label.setFixedWidth(18)
        if icon_kind:
            icon = owner._make_library_icon(icon_kind, accent=True)
            if not icon.isNull():
                self.icon_label.setPixmap(icon.pixmap(QSize(15, 15)))
            else:
                self.icon_label.setText(owner._unicode_icon_text(icon_kind))
        header_layout.addWidget(self.icon_label)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("ToolWindowTitle")
        self.title_label.setProperty("toolWindowId", tool_id)
        self.title_label.setCursor(Qt.CursorShape.SizeAllCursor)
        header_layout.addWidget(self.title_label, 1)

        self.btn_float = owner._make_icon_button(
            "", "Pop out tool window",
            lambda checked=False, tid=tool_id: owner.toggle_tool_window_float(tid),
            size=22,
            icon_kind="float",
        )
        header_layout.addWidget(self.btn_float)

        self.btn_close = owner._make_icon_button(
            "", "Hide tool window",
            lambda checked=False, tid=tool_id: owner.hide_tool_window(tid),
            object_name="IconToolButtonWarn",
            size=22,
            icon_kind="close",
            warn=True,
        )
        header_layout.addWidget(self.btn_close)

        layout.addWidget(self.header)
        layout.addWidget(content, 1)
        self.setFocusProxy(content)

    def refresh_icon(self):
        record = self.owner.tool_windows.get(self.tool_id, {}) if self.owner else {}
        icon_kind = record.get("icon_kind")
        if not icon_kind:
            return
        icon = self.owner._make_library_icon(icon_kind, accent=True)
        if not icon.isNull():
            self.icon_label.setText("")
            self.icon_label.setPixmap(icon.pixmap(QSize(15, 15)))

    def refresh_window_actions(self):
        record = self.owner.tool_windows.get(self.tool_id, {}) if self.owner else {}
        is_floating = record.get("area") == "floating"
        self.btn_float.setToolTip("Dock back" if is_floating else "Pop out tool window")
        self.btn_float.setProperty("iconKind", "restore" if is_floating else "float")
        self.owner._apply_button_icon(self.btn_float)


class DebugDropOverlay(QWidget):
    def __init__(self, owner, parent=None):
        super().__init__(parent)
        self.owner = owner
        self.zone = None
        self.zone_rects = {}
        self.labels = {}
        self.setObjectName("DebugDropOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def set_drop_state(self, zone, zone_rects, labels=None):
        self.zone = zone
        self.zone_rects = dict(zone_rects or {})
        self.labels = dict(labels or {})
        self.update()

    def paintEvent(self, event):
        if not self.zone_rects:
            return
        dark = bool(getattr(self.owner, "is_dark_mode", True))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(
            self.rect(),
            QColor(0, 0, 0, 58) if dark else QColor(28, 56, 92, 42)
        )

        label_map = {
            "left": "Split Left",
            "right": "Split Right",
            "top": "Split Up",
            "bottom": "Split Down",
            "center": "Move Here",
            "floating": "Pop Out",
        }
        if self.labels:
            label_map.update(self.labels)
        for zone, rect in self.zone_rects.items():
            if rect.isNull() or rect.width() < 8 or rect.height() < 8:
                continue
            active = zone == self.zone
            fill = QColor("#528bff" if dark else "#477be8")
            fill.setAlpha(92 if active else 34)
            border = QColor("#80aaff" if dark else "#2563eb")
            border.setAlpha(235 if active else 130)
            painter.setPen(QPen(border, 2 if active else 1))
            painter.setBrush(fill)
            painter.drawRoundedRect(QRectF(rect), 6, 6)
            painter.setPen(QColor("#eef4ff" if dark else "#0f172a"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label_map.get(zone, zone.title()))
        painter.end()


class DebuggerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Embedded Development Suite (Ozone LinkScope)")
        self.resize(1400, 850)

        self.elf_parser = None
        self.all_symbols = []
        self.symbol_lookup = {}
        self.current_firmware_path = None
        self.svd_file_path = ""
        self.svd_parser = None
        self.current_execution_file = ""
        self.current_execution_line = 0
        self.execution_follow_threshold = 25
        self.editor_font_size = 10
        self._find_matches = []
        self._find_current_index = -1
        self.search_result_limit = 5000
        self._nav_back_stack = []
        self._nav_forward_stack = []
        self._nav_restoring = False
        self.project_dir = ""
        self.tab_files = {}  # 跟踪编辑器打开的文件：editor_widget -> file_path
        self.openocd_path = self.auto_detect_openocd()
        self.flash_pending = False
        
        self.target_type = ""
        self.engine = None
        self.flash_worker = None
        self.build_worker = None
        self._zombie_engines = []
        self._bp_table_updating = False
        self._settings_loading = False
        self._closing = False
        self.editor_panes = []
        self.active_editor_tabs = None
        self.last_active_editor = None
        self.editor_floating_dialogs = []
        self._editor_tab_drag = None
        self.debug_panes = []
        self.active_debug_tabs = None
        self.closed_debug_tabs = []
        self.debug_floating_dialogs = []
        self._last_debug_sizes = []
        self._last_right_tool_width = 300
        self._debug_tab_drag = None
        self._debug_drop_overlay = None
        self.tool_windows = {}
        self.tool_floating_dialogs = []
        self._tool_window_drag = None

        self.scope_data_queue = multiprocessing.Queue()
        self.scope_cmd_queue = multiprocessing.Queue()
        self.scope_process = None
        self.scope_symbols = []
        self.current_scope_freq = 50
        self.scope_session_id = 0

        # 用户配置参数保存路径
        self.global_cfg_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "user_configs")
        if not os.path.exists(self.global_cfg_dir):
            try: os.makedirs(self.global_cfg_dir)
            except: pass

        self.scope_poll_timer = QTimer()
        self.scope_poll_timer.timeout.connect(self.poll_scope_cmds)
        self.scope_poll_timer.start(100)

        self.default_palette = QApplication.palette()
        self.is_dark_mode = True

        self.init_ui()
        self.load_settings()
        self.on_backend_changed(self.cb_backend.currentText())
        self.apply_theme()
        self.set_debug_controls_enabled(False)
        app = QApplication.instance()
        if app:
            app.installEventFilter(self)
        
        # 快捷键支持
        shortcut_save = QShortcut(QKeySequence("Ctrl+S"), self)
        shortcut_save.activated.connect(self.save_current_file)
        shortcut_build = QShortcut(QKeySequence("Ctrl+B"), self)
        shortcut_build.activated.connect(self.start_build)
        shortcut_continue = QShortcut(QKeySequence("F5"), self)
        shortcut_continue.activated.connect(self.continue_run)
        shortcut_step_over = QShortcut(QKeySequence("F10"), self)
        shortcut_step_over.activated.connect(self.step_over)
        shortcut_step_into = QShortcut(QKeySequence("F11"), self)
        shortcut_step_into.activated.connect(self.step_into)
        shortcut_step_out = QShortcut(QKeySequence("Shift+F11"), self)
        shortcut_step_out.activated.connect(self.step_out)
        for sequence in ("Alt+Left", "Ctrl+Alt+Left"):
            shortcut_nav_back = QShortcut(QKeySequence(sequence), self)
            shortcut_nav_back.activated.connect(self.navigate_back)
        for sequence in ("Alt+Right", "Ctrl+Alt+Right"):
            shortcut_nav_forward = QShortcut(QKeySequence(sequence), self)
            shortcut_nav_forward.activated.connect(self.navigate_forward)
        for sequence in ("Ctrl+=", "Ctrl++"):
            shortcut_zoom_in = QShortcut(QKeySequence(sequence), self)
            shortcut_zoom_in.activated.connect(lambda delta=1: self.zoom_editors(delta))
        shortcut_zoom_out = QShortcut(QKeySequence("Ctrl+-"), self)
        shortcut_zoom_out.activated.connect(lambda delta=-1: self.zoom_editors(delta))
        shortcut_zoom_reset = QShortcut(QKeySequence("Ctrl+0"), self)
        shortcut_zoom_reset.activated.connect(self.reset_editor_zoom)
        shortcut_find = QShortcut(QKeySequence("Ctrl+F"), self)
        shortcut_find.activated.connect(lambda: self.show_find_bar(replace_mode=False))
        shortcut_replace = QShortcut(QKeySequence("Ctrl+R"), self)
        shortcut_replace.activated.connect(lambda: self.show_find_bar(replace_mode=True))
        shortcut_find_files = QShortcut(QKeySequence("Ctrl+Shift+F"), self)
        shortcut_find_files.activated.connect(lambda: self.open_global_search(replace_mode=False))
        shortcut_replace_files = QShortcut(QKeySequence("Ctrl+Shift+R"), self)
        shortcut_replace_files.activated.connect(lambda: self.open_global_search(replace_mode=True))

    def _widget_from_event_object(self, obj):
        if isinstance(obj, QWidget):
            return obj
        if hasattr(obj, "parentWidget"):
            return obj.parentWidget()
        return None

    def _editor_from_event_object(self, obj):
        widget = self._widget_from_event_object(obj)
        while widget:
            if isinstance(widget, CodeEditor):
                return widget
            widget = widget.parentWidget()
        return None

    def _remember_active_editor(self, editor):
        if not isinstance(editor, CodeEditor) or editor not in getattr(self, "tab_files", {}):
            return
        self.last_active_editor = editor
        pane = self.find_editor_pane(editor)
        if pane is not None:
            self._set_active_editor_pane(pane)

    def _event_belongs_to_window(self, obj):
        widget = self._widget_from_event_object(obj)
        while widget:
            if widget is self:
                return True
            for dialog in getattr(self, "editor_floating_dialogs", []):
                if widget is dialog:
                    return True
            for dialog in getattr(self, "debug_floating_dialogs", []):
                if widget is dialog:
                    return True
            for dialog in getattr(self, "tool_floating_dialogs", []):
                if widget is dialog:
                    return True
            widget = widget.parentWidget()
        return False

    def eventFilter(self, obj, event):
        if self._handle_tool_window_drag_event(obj, event):
            return True
        if self._handle_editor_tab_drag_event(obj, event):
            return True
        if self._handle_debug_tab_drag_event(obj, event):
            return True

        if event.type() == QEvent.Type.FocusIn:
            self._remember_active_editor(self._editor_from_event_object(obj))

        if event.type() == QEvent.Type.MouseButtonPress and self._event_belongs_to_window(obj):
            editor = self._editor_from_event_object(obj)
            if editor:
                self._remember_active_editor(editor)
            if event.button() == Qt.MouseButton.XButton1:
                self.navigate_back()
                event.accept()
                return True
            if event.button() == Qt.MouseButton.XButton2:
                self.navigate_forward()
                event.accept()
                return True

        if event.type() == QEvent.Type.Wheel:
            editor = self._editor_from_event_object(obj)
            if editor and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                delta = event.angleDelta().y()
                if delta:
                    self.zoom_editors(1 if delta > 0 else -1)
                    event.accept()
                    return True

        return super().eventFilter(obj, event)

    def _event_global_pos(self, event):
        if hasattr(event, "globalPosition"):
            return event.globalPosition().toPoint()
        if hasattr(event, "globalPos"):
            return event.globalPos()
        return self.mapToGlobal(self.rect().center())

    def _debug_pane_from_tab_bar(self, tab_bar):
        if not isinstance(tab_bar, QTabBar):
            return None
        parent = tab_bar.parentWidget()
        while parent:
            if parent in self.debug_panes:
                return parent
            parent = parent.parentWidget()
        return None

    def _handle_debug_tab_drag_event(self, obj, event):
        event_type = event.type()
        if event_type == QEvent.Type.MouseButtonPress:
            pane = self._debug_pane_from_tab_bar(obj)
            if pane is None or event.button() != Qt.MouseButton.LeftButton:
                return False
            tab_bar = obj
            index = tab_bar.tabAt(event.position().toPoint())
            if index < 0:
                return False
            pane.setCurrentIndex(index)
            self._debug_tab_drag = {
                "pane": pane,
                "widget": pane.widget(index),
                "press_global": self._event_global_pos(event),
                "active": False,
                "zone": "center",
                "target_pane": pane,
            }
            return False

        state = self._debug_tab_drag
        if not state:
            return False

        if event_type == QEvent.Type.MouseMove:
            if not (event.buttons() & Qt.MouseButton.LeftButton):
                self._debug_tab_drag = None
                self._hide_debug_drop_overlay()
                return False
            global_pos = self._event_global_pos(event)
            if not state.get("active"):
                if (global_pos - state["press_global"]).manhattanLength() < QApplication.startDragDistance():
                    return False
                state["active"] = True
            self._update_debug_drop_overlay(global_pos)
            event.accept()
            return True

        if event_type == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            global_pos = self._event_global_pos(event)
            active = bool(state.get("active"))
            zone = state.get("zone", "center")
            target_pane = state.get("target_pane")
            source_pane = state.get("pane")
            widget = state.get("widget")
            self._debug_tab_drag = None
            self._hide_debug_drop_overlay()
            if active:
                self.move_debug_tab_to_zone(source_pane, widget, zone, target_pane, global_pos)
                event.accept()
                return True
            return False

        return False

    def _ensure_debug_drop_overlay(self):
        parent = self.centralWidget() or self
        if self._debug_drop_overlay is None or self._debug_drop_overlay.parentWidget() is not parent:
            self._debug_drop_overlay = DebugDropOverlay(self, parent)
        self._debug_drop_overlay.setGeometry(parent.rect())
        self._debug_drop_overlay.raise_()
        return self._debug_drop_overlay

    def _debug_drop_zone_rects(self):
        parent = self.centralWidget() or self
        parent_rect = parent.rect()
        if hasattr(self, "debug_root_splitter") and self.debug_root_splitter.isVisible():
            origin = self.debug_root_splitter.mapTo(parent, QPoint(0, 0))
            target = QRect(origin, self.debug_root_splitter.size())
        else:
            target = parent_rect.adjusted(18, int(parent_rect.height() * 0.58), -18, -18)

        target = target.intersected(parent_rect).adjusted(10, 10, -10, -10)
        if target.width() < 120 or target.height() < 80:
            target = parent_rect.adjusted(24, 24, -24, -24)

        side_w = max(84, min(170, target.width() // 4))
        band_h = max(58, min(118, target.height() // 4))
        left = QRect(target.left(), target.top(), side_w, target.height())
        right = QRect(target.right() - side_w + 1, target.top(), side_w, target.height())
        top = QRect(
            target.left() + side_w,
            target.top(),
            max(1, target.width() - side_w * 2),
            band_h
        )
        bottom = QRect(
            target.left() + side_w,
            target.bottom() - band_h + 1,
            max(1, target.width() - side_w * 2),
            band_h
        )
        center = QRect(
            target.left() + side_w,
            target.top() + band_h,
            max(1, target.width() - side_w * 2),
            max(1, target.height() - band_h * 2)
        )
        floating = QRect(parent_rect.right() - 176, parent_rect.top() + 18, 156, 56)
        return {
            "left": left,
            "right": right,
            "top": top,
            "bottom": bottom,
            "center": center,
            "floating": floating,
        }

    def _debug_drop_zone_at(self, global_pos):
        parent = self.centralWidget() or self
        local = parent.mapFromGlobal(global_pos)
        rects = self._debug_drop_zone_rects()
        for zone in ("floating", "left", "right", "top", "bottom", "center"):
            if rects.get(zone, QRect()).contains(local):
                return zone
        return "floating"

    def _debug_pane_at_global_pos(self, global_pos):
        for pane in self.debug_panes:
            if pane.isVisible() and QRect(pane.mapToGlobal(QPoint(0, 0)), pane.size()).contains(global_pos):
                return pane
        return None

    def _update_debug_drop_overlay(self, global_pos):
        overlay = self._ensure_debug_drop_overlay()
        rects = self._debug_drop_zone_rects()
        zone = self._debug_drop_zone_at(global_pos)
        target_pane = self._debug_pane_at_global_pos(global_pos)
        if self._debug_tab_drag is not None:
            self._debug_tab_drag["zone"] = zone
            self._debug_tab_drag["target_pane"] = target_pane or self._debug_tab_drag.get("pane")
        overlay.set_drop_state(zone, rects)
        overlay.show()

    def _hide_debug_drop_overlay(self):
        if self._debug_drop_overlay is not None:
            self._debug_drop_overlay.hide()

    def _editor_pane_from_tab_bar(self, tab_bar):
        if not isinstance(tab_bar, QTabBar):
            return None
        parent = tab_bar.parentWidget()
        while parent:
            if parent in self.editor_panes:
                return parent
            parent = parent.parentWidget()
        return None

    def _handle_editor_tab_drag_event(self, obj, event):
        event_type = event.type()
        if event_type == QEvent.Type.MouseButtonPress:
            pane = self._editor_pane_from_tab_bar(obj)
            if pane is None or event.button() != Qt.MouseButton.LeftButton:
                return False
            index = obj.tabAt(event.position().toPoint())
            if index < 0:
                return False
            pane.setCurrentIndex(index)
            self._set_active_editor_pane(pane)
            self._editor_tab_drag = {
                "pane": pane,
                "editor": pane.widget(index),
                "press_global": self._event_global_pos(event),
                "active": False,
                "zone": "center",
                "target_pane": pane,
            }
            return False

        state = self._editor_tab_drag
        if not state:
            return False

        if event_type == QEvent.Type.MouseMove:
            if not (event.buttons() & Qt.MouseButton.LeftButton):
                self._editor_tab_drag = None
                self._hide_debug_drop_overlay()
                return False
            global_pos = self._event_global_pos(event)
            if not state.get("active"):
                if (global_pos - state["press_global"]).manhattanLength() < QApplication.startDragDistance():
                    return False
                state["active"] = True
            self._update_editor_drop_overlay(global_pos)
            event.accept()
            return True

        if event_type == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            global_pos = self._event_global_pos(event)
            active = bool(state.get("active"))
            zone = state.get("zone", "center")
            target_pane = state.get("target_pane")
            source_pane = state.get("pane")
            editor = state.get("editor")
            self._editor_tab_drag = None
            self._hide_debug_drop_overlay()
            if active:
                self.move_editor_tab_to_zone(source_pane, editor, zone, target_pane, global_pos)
                event.accept()
                return True
            return False

        return False

    def _editor_drop_zone_rects(self):
        parent = self.centralWidget() or self
        parent_rect = parent.rect()
        if hasattr(self, "editor_root_splitter") and self.editor_root_splitter.isVisible():
            origin = self.editor_root_splitter.mapTo(parent, QPoint(0, 0))
            target = QRect(origin, self.editor_root_splitter.size())
        else:
            target = parent_rect.adjusted(24, 90, -24, -180)

        target = target.intersected(parent_rect).adjusted(10, 10, -10, -10)
        if target.width() < 160 or target.height() < 120:
            target = parent_rect.adjusted(24, 24, -24, -24)

        side_w = max(96, min(190, target.width() // 4))
        band_h = max(70, min(130, target.height() // 4))
        left = QRect(target.left(), target.top(), side_w, target.height())
        right = QRect(target.right() - side_w + 1, target.top(), side_w, target.height())
        top = QRect(
            target.left() + side_w,
            target.top(),
            max(1, target.width() - side_w * 2),
            band_h
        )
        bottom = QRect(
            target.left() + side_w,
            target.bottom() - band_h + 1,
            max(1, target.width() - side_w * 2),
            band_h
        )
        center = QRect(
            target.left() + side_w,
            target.top() + band_h,
            max(1, target.width() - side_w * 2),
            max(1, target.height() - band_h * 2)
        )
        floating = QRect(parent_rect.right() - 176, parent_rect.top() + 18, 156, 56)
        return {
            "left": left,
            "right": right,
            "top": top,
            "bottom": bottom,
            "center": center,
            "floating": floating,
        }

    def _editor_drop_zone_at(self, global_pos):
        parent = self.centralWidget() or self
        local = parent.mapFromGlobal(global_pos)
        rects = self._editor_drop_zone_rects()
        for zone in ("floating", "left", "right", "top", "bottom", "center"):
            if rects.get(zone, QRect()).contains(local):
                return zone
        return "floating"

    def _editor_pane_at_global_pos(self, global_pos):
        for pane in self.editor_panes:
            if pane.isVisible() and QRect(pane.mapToGlobal(QPoint(0, 0)), pane.size()).contains(global_pos):
                return pane
        return None

    def _update_editor_drop_overlay(self, global_pos):
        overlay = self._ensure_debug_drop_overlay()
        rects = self._editor_drop_zone_rects()
        zone = self._editor_drop_zone_at(global_pos)
        target_pane = self._editor_pane_at_global_pos(global_pos)
        if self._editor_tab_drag is not None:
            self._editor_tab_drag["zone"] = zone
            self._editor_tab_drag["target_pane"] = target_pane or self._editor_tab_drag.get("pane")
        overlay.set_drop_state(zone, rects)
        overlay.show()

    def _target_button_text(self):
        return f"Target: {self.target_type}" if self.target_type else "Target: Auto"

    def _set_target_type(self, target_type, save=True, announce=True):
        self.target_type = str(target_type or "").strip()
        if hasattr(self, "btn_target"):
            self.btn_target.setText(self._target_button_text())
        if save:
            QSettings("MyDebugger", "Config").setValue("target_type", self.target_type)
            self.save_project_settings()
        if announce and self.cb_backend.currentText() == "PyOCD" and self.engine and self.engine.isRunning():
            self.statusBar().showMessage(
                "PyOCD target updated. Restart Monitor to apply it to the active session.",
                4000
            )

    def _select_pyocd_target(self):
        dialog = PyOCDTargetDialog(current_target=self.target_type, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._set_target_type(dialog.selected_target())
            return True
        return False

    def _ensure_pyocd_debug_target(self, action_name):
        if self.cb_backend.currentText() != "PyOCD":
            return True
        if self.target_type:
            return True

        reply = QMessageBox.question(
            self,
            "PyOCD Target Required",
            f"PyOCD usually needs an explicit target for {action_name}.\nSelect one now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            if self._select_pyocd_target() and self.target_type:
                return True
            QMessageBox.warning(
                self,
                "PyOCD Target Required",
                "Please choose a specific PyOCD target before using debug controls."
            )
            return False
        return False

    def _drain_queue(self, q, max_items=5000):
        for _ in range(max_items):
            try:
                q.get_nowait()
            except Empty:
                break
            except Exception:
                break

    def _reset_scope_ipc(self):
        if self.scope_process and self.scope_process.is_alive():
            return
        self._drain_queue(self.scope_data_queue)
        self._drain_queue(self.scope_cmd_queue)
        self.scope_data_queue = multiprocessing.Queue()
        self.scope_cmd_queue = multiprocessing.Queue()

    def _next_scope_session_id(self):
        self.scope_session_id += 1
        return self.scope_session_id

    def _scope_message_parts(self, message):
        if not isinstance(message, tuple) or not message:
            return None, None, None
        cmd = message[0]
        if len(message) == 2:
            return cmd, None, message[1]
        if len(message) >= 3:
            return cmd, message[1], message[2]
        return cmd, None, None

    def _scope_session_matches(self, session_id):
        if session_id is None:
            return True
        try:
            return int(session_id) == int(self.scope_session_id)
        except (TypeError, ValueError):
            return False

    def _sync_scope_window(self, session_id=None):
        if session_id is None:
            session_id = self.scope_session_id
        if session_id != self.scope_session_id:
            return
        if not self.scope_process or not self.scope_process.is_alive():
            return
        self._push_scope_symbols(session_id)
        self.scope_data_queue.put(('THEME', int(session_id), self.is_dark_mode))

    def _invalidate_scope_session(self):
        self.scope_session_id = self._next_scope_session_id()

    def _icon_color_name(self, accent=False, warn=False):
        if warn:
            return "#e06c75" if self.is_dark_mode else "#e45649"
        if accent:
            return "#61afef" if self.is_dark_mode else "#4078f2"
        return "#abb2bf" if self.is_dark_mode else "#4b5263"

    def _icon_provider(self):
        if hasattr(self, "_qtawesome_provider"):
            return self._qtawesome_provider
        try:
            import qtawesome as qta
            self._qtawesome_provider = qta
        except Exception:
            self._qtawesome_provider = None
        return self._qtawesome_provider

    def _icon_font_family(self):
        if hasattr(self, "_icon_font_family_name"):
            return self._icon_font_family_name

        for path in (
            r"C:\Windows\Fonts\SegoeIcons.ttf",
            r"C:\Windows\Fonts\segmdl2.ttf",
        ):
            if not os.path.exists(path):
                continue
            font_id = QFontDatabase.addApplicationFont(path)
            if font_id < 0:
                continue
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families:
                self._icon_font_family_name = families[0]
                return self._icon_font_family_name

        self._icon_font_family_name = ""
        return self._icon_font_family_name

    def _icon_library_name(self, kind):
        return {
            "project": "msc.folder",
            "folder": "msc.folder",
            "file": "msc.file",
            "source": "msc.file-code",
            "header": "msc.symbol-struct",
            "asm": "msc.file-binary",
            "cmake": "msc.settings-gear",
            "linker": "msc.link",
            "chip": "msc.circuit-board",
            "json": "msc.json",
            "binary": "msc.file-binary",
            "text": "msc.note",
            "symbols": "msc.list-tree",
            "watch": "msc.eye-watch",
            "peripheral": "msc.chip",
            "debug": "msc.debug-alt",
            "terminal": "msc.terminal",
            "build": "msc.tools",
            "flash": "msc.cloud-download",
            "start": "msc.debug-start",
            "stop": "msc.debug-stop",
            "scope": "msc.graph-line",
            "light": "msc.lightbulb",
            "dark": "msc.color-mode",
            "load_svd": "msc.cloud-download",
            "reload": "msc.repo-sync",
            "refresh": "msc.refresh",
            "continue": "msc.debug-continue",
            "halt": "msc.debug-pause",
            "step_over": "msc.debug-step-over",
            "step_into": "msc.debug-step-into",
            "step_out": "msc.debug-step-out",
            "reset": "msc.debug-restart",
            "split_right": "msc.split-horizontal",
            "split_down": "msc.split-vertical",
            "float": "msc.multiple-windows",
            "restore": "msc.add",
            "minimize": "msc.chrome-minimize",
            "maximize": "msc.chrome-maximize",
            "close": "msc.chrome-close",
            "clear": "msc.clear-all",
        }.get(str(kind))

    def _font_icon_text(self, kind):
        return {
            "project": "\uE838",
            "folder": "\uE838",
            "file": "\uE7C3",
            "source": "\uE943",
            "header": "\uE943",
            "asm": "\uE7C3",
            "cmake": "\uE713",
            "linker": "\uE71B",
            "chip": "\uE964",
            "json": "\uE943",
            "binary": "\uE7C3",
            "text": "\uE7C3",
            "symbols": "\uE8FD",
            "watch": "\uE890",
            "peripheral": "\uE772",
            "debug": "\uE756",
            "terminal": "\uE756",
            "build": "\uE90F",
            "flash": "\uE945",
            "start": "\uE768",
            "stop": "\uE71A",
            "scope": "\uE9D9",
            "light": "\uE706",
            "dark": "\uE708",
            "load_svd": "\uE8E5",
            "reload": "\uE72C",
            "refresh": "\uE72C",
            "continue": "\uE768",
            "halt": "\uE769",
            "step_over": "\uE7A6",
            "step_into": "\uE74B",
            "step_out": "\uE74A",
            "reset": "\uE72C",
            "split_right": "◫",
            "split_down": "▤",
            "float": "\uE8A7",
            "restore": "\uE73F",
            "minimize": "\uE738",
            "maximize": "\uE740",
            "close": "\uE711",
            "clear": "\uE894",
        }.get(str(kind), "")

    def _unicode_icon_text(self, kind):
        return {
            "project": "▰",
            "folder": "▰",
            "file": "□",
            "source": "{}",
            "header": "H",
            "asm": "A",
            "cmake": "⚙",
            "linker": "↔",
            "chip": "▣",
            "json": "{}",
            "binary": "□",
            "text": "T",
            "symbols": "☷",
            "watch": "◉",
            "peripheral": "▣",
            "debug": "▷",
            "terminal": ">_",
            "build": "⚒",
            "flash": "⚡",
            "start": "▶",
            "stop": "■",
            "scope": "⌁",
            "light": "☼",
            "dark": "☾",
            "load_svd": "⇩",
            "reload": "↻",
            "refresh": "↻",
            "continue": "▶",
            "halt": "⏸",
            "step_over": "↷",
            "step_into": "↓",
            "step_out": "↑",
            "reset": "↻",
            "split_right": "◫",
            "split_down": "▤",
            "float": "↗",
            "restore": "+",
            "minimize": "−",
            "maximize": "□",
            "close": "×",
            "clear": "⌫",
        }.get(str(kind), "")

    def _apply_icon_text_font(self, btn, logical_size, use_icon_font):
        family = self._icon_font_family() if use_icon_font else ""
        if not family:
            family = "Segoe UI Symbol"
        font = btn.font()
        font.setFamily(family)
        font.setPointSize(max(9, int(logical_size * 0.72)))
        font.setBold(btn.objectName() == "ActivityButton")
        btn.setFont(font)

    def _make_library_icon(self, kind, accent=False, warn=False, color=None):
        provider = self._icon_provider()
        name = self._icon_library_name(kind)
        if provider is None or not name:
            return QIcon()
        try:
            return provider.icon(name, color=color or self._icon_color_name(accent=accent, warn=warn))
        except Exception:
            return QIcon()

    def _apply_button_icon(self, btn):
        kind = btn.property("iconKind")
        if not kind:
            return
        logical_size = btn.property("iconLogicalSize")
        if logical_size is None:
            logical_size = 22 if btn.objectName() == "ActivityButton" else max(16, min(20, btn.width() - 8))
        logical_size = int(logical_size)
        color = btn.property("iconColor")
        icon = self._make_library_icon(
            str(kind),
            bool(btn.property("iconAccent")),
            bool(btn.property("iconWarn")),
            str(color) if color else None,
        )
        if not icon.isNull():
            btn.setText("")
            btn.setIcon(icon)
            btn.setIconSize(QSize(logical_size, logical_size))
            return

        btn.setIcon(QIcon())
        has_icon_font = bool(self._icon_font_family())
        btn.setText(self._font_icon_text(kind) if has_icon_font else self._unicode_icon_text(kind))
        self._apply_icon_text_font(btn, logical_size, has_icon_font)

    def refresh_window_icons(self):
        self._sync_theme_button_icon()
        btn_monitor = getattr(self, "btn_monitor", None)
        if btn_monitor is not None and btn_monitor.objectName() == "TopIconButtonRun":
            btn_monitor.setProperty("iconColor", "#ffffff")
        for btn in self.findChildren(QPushButton):
            self._apply_button_icon(btn)
        for record in getattr(self, "tool_windows", {}).values():
            frame = record.get("frame")
            if hasattr(frame, "refresh_icon"):
                frame.refresh_icon()
        provider = getattr(self, "project_icon_provider", None)
        if provider is not None:
            provider.clear_cache()
        if hasattr(self, "tree_files"):
            self.tree_files.viewport().update()

    def _sync_theme_button_icon(self):
        btn = getattr(self, "btn_theme", None)
        if btn is not None:
            btn.setProperty("iconKind", "light" if self.is_dark_mode else "dark")
            btn.setText("")

    def _set_monitor_button_running(self, running):
        btn = getattr(self, "btn_monitor", None)
        if btn is None:
            return
        if running:
            btn.setObjectName("TopIconButtonStop")
            btn.setProperty("iconKind", "stop")
            btn.setProperty("iconColor", "#ffffff")
            btn.setToolTip("Stop Monitor")
        else:
            btn.setObjectName("TopIconButtonRun")
            btn.setProperty("iconKind", "start")
            btn.setProperty("iconColor", "#ffffff")
            btn.setToolTip("Start Monitor")
        btn.setText("")
        self._apply_button_icon(btn)

    def _make_icon_button(self, text, tooltip, slot, object_name="IconToolButton", size=30, icon_kind=None, accent=False, warn=False):
        btn = QPushButton(text)
        btn.setObjectName(object_name)
        btn.setToolTip(tooltip)
        btn.setFixedSize(size, size)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if icon_kind:
            btn.setText("")
            btn.setProperty("iconKind", icon_kind)
            btn.setProperty("iconAccent", bool(accent))
            btn.setProperty("iconWarn", bool(warn or object_name == "IconToolButtonWarn"))
            btn.setProperty("iconLogicalSize", max(16, min(20, size - 8)))
            self._apply_button_icon(btn)
        btn.clicked.connect(slot)
        return btn

    def _make_top_icon_button(self, icon_kind, tooltip, slot, object_name="TopIconButton", size=32, icon_color=None, accent=False, warn=False):
        btn = QPushButton("")
        btn.setObjectName(object_name or "TopIconButton")
        btn.setToolTip(tooltip)
        btn.setFixedSize(size, size)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setProperty("iconKind", icon_kind)
        btn.setProperty("iconAccent", bool(accent))
        btn.setProperty("iconWarn", bool(warn))
        btn.setProperty("iconLogicalSize", max(18, min(21, size - 10)))
        if icon_color:
            btn.setProperty("iconColor", icon_color)
        self._apply_button_icon(btn)
        btn.clicked.connect(slot)
        return btn

    def _make_activity_button(self, text, tooltip, slot, icon_kind=None):
        btn = QPushButton(text)
        btn.setObjectName("ActivityButton")
        btn.setToolTip(tooltip)
        btn.setCheckable(True)
        btn.setFixedSize(36, 36)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if icon_kind:
            btn.setText("")
            btn.setProperty("iconKind", icon_kind)
            btn.setProperty("iconAccent", True)
            btn.setProperty("iconLogicalSize", 22)
            self._apply_button_icon(btn)
        btn.clicked.connect(slot)
        return btn

    def _make_toolbar_separator(self):
        line = QFrame()
        line.setObjectName("ToolbarSeparator")
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFixedHeight(20)
        return line

    def _configure_splitter(self, splitter):
        splitter.setHandleWidth(6)
        splitter.setChildrenCollapsible(False)

    def _configure_debug_splitter(self, splitter):
        splitter.setObjectName("DebugContentSplitter")
        splitter.setHandleWidth(6)
        splitter.setChildrenCollapsible(True)
        splitter.setMinimumHeight(0)
        splitter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)

    def _configure_editor_splitter(self, splitter):
        splitter.setObjectName("EditorContentSplitter")
        splitter.setHandleWidth(6)
        splitter.setChildrenCollapsible(True)
        splitter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def _create_editor_tab_pane(self):
        pane = QTabWidget()
        pane.setObjectName("EditorTabPane")
        pane.setTabsClosable(True)
        pane.setMovable(True)
        pane.setMinimumWidth(180)
        pane.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        pane.tabBar().setObjectName("EditorTabBar")
        pane.tabBar().installEventFilter(self)
        pane.currentChanged.connect(lambda *_, p=pane: self._set_active_editor_pane(p))
        pane.currentChanged.connect(self.on_editor_tab_changed)
        pane.tabCloseRequested.connect(lambda index, p=pane: self.close_editor_tab(p, index))
        self.editor_panes.append(pane)
        self.active_editor_tabs = pane
        return pane

    def _set_active_editor_pane(self, pane):
        if pane in self.editor_panes:
            self.active_editor_tabs = pane

    def current_editor_pane(self):
        if self.active_editor_tabs in self.editor_panes:
            return self.active_editor_tabs
        return self.editor_panes[0] if self.editor_panes else None

    def find_editor_pane(self, editor):
        for pane in self.editor_panes:
            if pane.indexOf(editor) >= 0:
                return pane
        return None

    def iter_open_editors(self):
        return list(self.tab_files.keys())

    def add_editor_tab(self, editor, title, pane=None, tooltip=""):
        pane = pane if pane in self.editor_panes else self.current_editor_pane()
        if pane is None:
            pane = self._create_editor_tab_pane()
            self.editor_root_splitter.addWidget(pane)
        index = pane.addTab(editor, title)
        if tooltip:
            pane.setTabToolTip(index, tooltip)
        pane.setCurrentIndex(index)
        self.active_editor_tabs = pane
        self._remember_active_editor(editor)
        return index

    def _take_editor_tab(self, pane, index):
        if pane not in self.editor_panes or index < 0 or index >= pane.count():
            return None
        editor = pane.widget(index)
        tab = {
            "editor": editor,
            "title": pane.tabText(index),
            "tooltip": pane.tabToolTip(index),
            "icon": pane.tabIcon(index),
            "source_pane": pane,
        }
        pane.removeTab(index)
        if editor is not None:
            editor.setParent(None)
        return tab

    def _take_editor_tab_widget(self, pane, editor):
        if pane not in self.editor_panes or editor is None:
            return None
        return self._take_editor_tab(pane, pane.indexOf(editor))

    def _add_editor_tab_record(self, tab, pane=None):
        if not tab:
            return None, -1
        target = pane if pane in self.editor_panes else self.current_editor_pane()
        index = self.add_editor_tab(tab["editor"], tab["title"], target, tab["tooltip"])
        target = target if target in self.editor_panes else self.current_editor_pane()
        if target is not None and not tab["icon"].isNull():
            target.setTabIcon(index, tab["icon"])
        return target, index

    def _insert_editor_pane_next_to(self, source_pane, new_pane, orientation, after=True):
        parent = source_pane.parentWidget()
        if isinstance(parent, QSplitter) and parent.orientation() == orientation:
            index = parent.indexOf(source_pane)
            parent.insertWidget(index + (1 if after else 0), new_pane)
            parent.setSizes([1] * parent.count())
            return

        if isinstance(parent, QSplitter):
            index = parent.indexOf(source_pane)
            nested = QSplitter(orientation)
            self._configure_editor_splitter(nested)
            source_pane.setParent(None)
            parent.insertWidget(index, nested)
            if after:
                nested.addWidget(source_pane)
                nested.addWidget(new_pane)
            else:
                nested.addWidget(new_pane)
                nested.addWidget(source_pane)
            nested.setSizes([1, 1])
            return

        self.editor_root_splitter.addWidget(new_pane)

    def _remove_editor_pane_if_empty(self, pane):
        if pane not in self.editor_panes or pane.count() > 0:
            return
        if len(self.editor_panes) <= 1:
            return
        self.editor_panes.remove(pane)
        if self.active_editor_tabs is pane:
            self.active_editor_tabs = self.editor_panes[0] if self.editor_panes else None
        pane.setParent(None)
        pane.deleteLater()

    def _float_editor_tab_record(self, tab, previous_pane=None):
        if not tab:
            return None
        dialog = FloatingEditorDialog(self, tab["editor"], tab["title"].lstrip("*"), previous_pane=previous_pane)
        self.editor_floating_dialogs.append(dialog)
        dialog.show()
        return dialog

    def restore_floating_editor_widget(self, dialog):
        editor = getattr(dialog, "editor", None)
        if editor is None:
            return
        if dialog in self.editor_floating_dialogs:
            self.editor_floating_dialogs.remove(dialog)
        target = dialog.previous_pane if dialog.previous_pane in self.editor_panes else self.current_editor_pane()
        dialog._restoring = True
        dialog.editor = None
        if dialog.layout():
            dialog.layout().removeWidget(editor)
        editor.setParent(None)
        title = self.editor_tab_title(editor)
        self.add_editor_tab(editor, title, target)
        dialog.hide()
        dialog.deleteLater()

    def close_floating_editor_dialog(self, dialog):
        editor = getattr(dialog, "editor", None)
        if editor is None:
            return True
        if editor.document().isModified():
            title = self.editor_tab_title(editor, modified=False)
            reply = QMessageBox.question(
                dialog,
                "Save Changes?",
                f"Save changes to {title} before closing?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
            )
            if reply == QMessageBox.StandardButton.Yes:
                if not self.save_editor(editor):
                    return False
            elif reply == QMessageBox.StandardButton.Cancel:
                return False
        if dialog in self.editor_floating_dialogs:
            self.editor_floating_dialogs.remove(dialog)
        dialog._restoring = True
        dialog.editor = None
        if dialog.layout():
            dialog.layout().removeWidget(editor)
        if editor in self.tab_files:
            del self.tab_files[editor]
        if self.last_active_editor is editor:
            self.last_active_editor = None
        editor.setParent(None)
        editor.deleteLater()
        dialog.hide()
        dialog.deleteLater()
        return True

    def _refresh_floating_editor_title(self, dialog, title):
        if hasattr(dialog, "lbl_title"):
            dialog.lbl_title.setText(title)
        dialog.setWindowTitle(title)

    def move_editor_tab_to_zone(self, source_pane, editor, zone, target_pane=None, global_pos=None):
        if source_pane not in self.editor_panes or editor is None:
            return
        target_pane = target_pane if target_pane in self.editor_panes else source_pane
        zone = zone if zone in {"left", "right", "top", "bottom", "center", "floating"} else "center"

        if zone == "center" and target_pane is source_pane:
            index = source_pane.indexOf(editor)
            if index >= 0:
                source_pane.setCurrentIndex(index)
                self.active_editor_tabs = source_pane
            return

        tab = self._take_editor_tab_widget(source_pane, editor)
        if not tab:
            return

        if zone == "floating":
            self._float_editor_tab_record(tab, previous_pane=source_pane)
            self._remove_editor_pane_if_empty(source_pane)
            self.active_editor_tabs = self.current_editor_pane()
            return

        if zone == "center":
            self._add_editor_tab_record(tab, target_pane)
            self._remove_editor_pane_if_empty(source_pane)
            return

        orientation = Qt.Orientation.Vertical if zone in {"top", "bottom"} else Qt.Orientation.Horizontal
        insert_after = zone not in {"left", "top"}
        new_pane = self._create_editor_tab_pane()
        anchor = target_pane if target_pane in self.editor_panes else source_pane
        self._insert_editor_pane_next_to(anchor, new_pane, orientation, after=insert_after)
        self._add_editor_tab_record(tab, new_pane)
        self._remove_editor_pane_if_empty(source_pane)
        self.active_editor_tabs = new_pane

    def _create_debug_tab_pane(self):
        pane = QTabWidget()
        pane.setObjectName("DebugTabPane")
        pane.setTabsClosable(False)
        pane.setMovable(True)
        pane.setMinimumHeight(0)
        pane.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        pane.tabBar().setObjectName("DebugTabBar")
        pane.tabBar().installEventFilter(self)
        pane.currentChanged.connect(lambda *_, p=pane: self._set_active_debug_pane(p))
        pane.tabCloseRequested.connect(lambda index, p=pane: self.close_debug_tab(p, index))
        pane.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        pane.customContextMenuRequested.connect(lambda pos, p=pane: self.show_debug_pane_menu(p, pos))
        self.debug_panes.append(pane)
        self.active_debug_tabs = pane
        return pane

    def _set_active_debug_pane(self, pane):
        if pane in self.debug_panes:
            self.active_debug_tabs = pane

    def current_debug_pane(self):
        if self.active_debug_tabs in self.debug_panes:
            return self.active_debug_tabs
        return self.debug_panes[0] if self.debug_panes else None

    def add_debug_tab(self, widget, title, pane=None, tooltip=""):
        pane = pane if pane in self.debug_panes else self.current_debug_pane()
        if pane is None:
            pane = self._create_debug_tab_pane()
            self.debug_root_splitter.addWidget(pane)
        index = pane.addTab(widget, title)
        if tooltip:
            pane.setTabToolTip(index, tooltip)
        self._install_debug_tab_close_button(pane, index, widget)
        pane.setCurrentIndex(index)
        self.active_debug_tabs = pane
        return index

    def _install_debug_tab_close_button(self, pane, index, widget):
        tab_bar = pane.tabBar()
        btn = self._make_icon_button(
            "", "Close view",
            lambda checked=False, p=pane, w=widget: self.close_debug_tab(p, p.indexOf(w)),
            object_name="IconToolButtonWarn",
            size=18,
            icon_kind="close",
            warn=True,
        )
        btn.setFixedSize(18, 18)
        btn.setProperty("iconLogicalSize", 12)
        self._apply_button_icon(btn)
        tab_bar.setTabButton(index, QTabBar.ButtonPosition.RightSide, btn)

    def _take_debug_tab(self, pane, index):
        if pane not in self.debug_panes or index < 0 or index >= pane.count():
            return None
        widget = pane.widget(index)
        tab = {
            "widget": widget,
            "title": pane.tabText(index),
            "tooltip": pane.tabToolTip(index),
            "icon": pane.tabIcon(index),
            "source_pane": pane,
        }
        pane.removeTab(index)
        if widget is not None:
            widget.setParent(None)
        return tab

    def _take_debug_tab_widget(self, pane, widget):
        if pane not in self.debug_panes or widget is None:
            return None
        return self._take_debug_tab(pane, pane.indexOf(widget))

    def _add_debug_tab_record(self, tab, pane=None):
        if not tab:
            return None, -1
        target = pane if pane in self.debug_panes else self.current_debug_pane()
        index = self.add_debug_tab(tab["widget"], tab["title"], target, tab["tooltip"])
        target = target if target in self.debug_panes else self.current_debug_pane()
        if target is not None and not tab["icon"].isNull():
            target.setTabIcon(index, tab["icon"])
        tool_id = self._tool_window_id_for_frame(tab.get("widget"))
        if tool_id and tool_id in self.tool_windows:
            record = self.tool_windows[tool_id]
            record["area"] = "bottom"
            record["last_area"] = "bottom"
            record["tab_widget"] = None
            record["debug_pane"] = target
            record["dialog"] = None
            self.update_activity_buttons()
        return target, index

    def _float_debug_tab_record(self, tab, previous_pane=None):
        if not tab:
            return None
        dialog = FloatingDebugDialog(self, tab["widget"], tab["title"], previous_pane=previous_pane)
        self.debug_floating_dialogs.append(dialog)
        dialog.show()
        return dialog

    def _insert_debug_pane_next_to(self, source_pane, new_pane, orientation, after=True):
        parent = source_pane.parentWidget()
        if isinstance(parent, QSplitter) and parent.orientation() == orientation:
            index = parent.indexOf(source_pane)
            parent.insertWidget(index + (1 if after else 0), new_pane)
            parent.setSizes([1] * parent.count())
            return

        if isinstance(parent, QSplitter):
            index = parent.indexOf(source_pane)
            nested = QSplitter(orientation)
            self._configure_debug_splitter(nested)
            source_pane.setParent(None)
            parent.insertWidget(index, nested)
            if after:
                nested.addWidget(source_pane)
                nested.addWidget(new_pane)
            else:
                nested.addWidget(new_pane)
                nested.addWidget(source_pane)
            nested.setSizes([1, 1])
            return

        self.debug_root_splitter.addWidget(new_pane)

    def split_current_debug_tab(self, orientation):
        pane = self.current_debug_pane()
        if pane is None or pane.count() <= 0:
            return
        tab = self._take_debug_tab(pane, pane.currentIndex())
        if not tab:
            return
        new_pane = self._create_debug_tab_pane()
        self._insert_debug_pane_next_to(pane, new_pane, orientation)
        self._add_debug_tab_record(tab, new_pane)
        self.active_debug_tabs = new_pane
        self._remove_debug_pane_if_empty(pane)

    def move_debug_tab_to_zone(self, source_pane, widget, zone, target_pane=None, global_pos=None):
        if source_pane not in self.debug_panes or widget is None:
            return
        target_pane = target_pane if target_pane in self.debug_panes else source_pane
        zone = zone if zone in {"left", "right", "top", "bottom", "center", "floating"} else "center"
        tool_id = self._tool_window_id_for_frame(widget)
        if tool_id:
            self.move_tool_window_to_zone(tool_id, zone, global_pos)
            return

        if zone == "center" and target_pane is source_pane:
            index = source_pane.indexOf(widget)
            if index >= 0:
                source_pane.setCurrentIndex(index)
                self.active_debug_tabs = source_pane
            return

        tab = self._take_debug_tab_widget(source_pane, widget)
        if not tab:
            return

        if zone == "floating":
            self._float_debug_tab_record(tab, previous_pane=source_pane)
            self._remove_debug_pane_if_empty(source_pane)
            self.active_debug_tabs = self.current_debug_pane()
            return

        if zone == "center":
            self._add_debug_tab_record(tab, target_pane)
            self._remove_debug_pane_if_empty(source_pane)
            self.show_debug_tool_window()
            return

        orientation = Qt.Orientation.Vertical if zone in {"top", "bottom"} else Qt.Orientation.Horizontal
        insert_after = zone not in {"left", "top"}
        new_pane = self._create_debug_tab_pane()
        anchor = target_pane if target_pane in self.debug_panes else source_pane
        self._insert_debug_pane_next_to(anchor, new_pane, orientation, after=insert_after)
        self._add_debug_tab_record(tab, new_pane)
        self._remove_debug_pane_if_empty(source_pane)
        self.active_debug_tabs = new_pane
        self.show_debug_tool_window()

    def split_debug_tab_right(self):
        self.split_current_debug_tab(Qt.Orientation.Horizontal)

    def split_debug_tab_down(self):
        self.split_current_debug_tab(Qt.Orientation.Vertical)

    def _remove_debug_pane_if_empty(self, pane):
        if pane not in self.debug_panes or pane.count() > 0:
            return
        if len(self.debug_panes) <= 1:
            return
        self.debug_panes.remove(pane)
        if self.active_debug_tabs is pane:
            self.active_debug_tabs = self.debug_panes[0] if self.debug_panes else None
        pane.setParent(None)
        pane.deleteLater()

    def close_debug_tab(self, pane, index):
        tab = self._take_debug_tab(pane, index)
        if not tab:
            return
        tool_id = self._tool_window_id_for_frame(tab.get("widget"))
        if tool_id:
            record = self.tool_windows.get(tool_id)
            if record:
                record["area"] = "hidden"
                record["tab_widget"] = None
                record["debug_pane"] = None
                record["dialog"] = None
            tab["widget"].setParent(None)
            self._remove_debug_pane_if_empty(pane)
            self.update_activity_buttons()
            self.statusBar().showMessage(f"Hidden tool window: {tab['title']}", 2000)
            return
        self.closed_debug_tabs.append(tab)
        self._remove_debug_pane_if_empty(pane)
        self.statusBar().showMessage(f"Closed debug view: {tab['title']}", 2000)

    def close_current_debug_tab(self):
        pane = self.current_debug_pane()
        if pane is not None:
            self.close_debug_tab(pane, pane.currentIndex())

    def show_debug_pane_menu(self, pane, pos):
        self._set_active_debug_pane(pane)
        menu = QMenu(self)
        menu.addAction("Split Right", self.split_debug_tab_right)
        menu.addAction("Split Down", self.split_debug_tab_down)
        menu.addAction("Pop Out", self.float_current_debug_tab)
        menu.addSeparator()
        menu.addAction("Close View", self.close_current_debug_tab)
        menu.addAction("Restore Closed View...", self.show_restore_debug_menu)
        menu.addSeparator()
        menu.addAction("Hide Debug Window", self.hide_debug_tool_window)
        menu.exec(pane.mapToGlobal(pos))

    def show_restore_debug_menu(self):
        if not self.closed_debug_tabs:
            self.statusBar().showMessage("No closed debug views", 1500)
            return
        menu = QMenu(self)
        for idx, tab in enumerate(reversed(self.closed_debug_tabs)):
            original_index = len(self.closed_debug_tabs) - 1 - idx
            menu.addAction(tab["title"], lambda checked=False, i=original_index: self.restore_debug_tab(i))
        button = getattr(self, "btn_debug_restore", None)
        if button:
            menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        else:
            menu.exec(self.mapToGlobal(self.rect().center()))

    def restore_debug_tab(self, index=None):
        if not self.closed_debug_tabs:
            return
        if index is None:
            index = len(self.closed_debug_tabs) - 1
        if index < 0 or index >= len(self.closed_debug_tabs):
            return
        tab = self.closed_debug_tabs.pop(index)
        pane = self.current_debug_pane()
        tab_index = self.add_debug_tab(tab["widget"], tab["title"], pane, tab["tooltip"])
        target = pane or self.current_debug_pane()
        if target is not None and not tab["icon"].isNull():
            target.setTabIcon(tab_index, tab["icon"])
        self.show_debug_tool_window()

    def float_current_debug_tab(self):
        pane = self.current_debug_pane()
        if pane is None or pane.count() <= 0:
            return
        widget = pane.currentWidget()
        tool_id = self._tool_window_id_for_frame(widget)
        if tool_id:
            self._dock_tool_window_to_area(tool_id, "floating")
            return
        tab = self._take_debug_tab(pane, pane.currentIndex())
        if not tab:
            return
        dialog = FloatingDebugDialog(self, tab["widget"], tab["title"], previous_pane=pane)
        self.debug_floating_dialogs.append(dialog)
        self._remove_debug_pane_if_empty(pane)
        dialog.show()
        self.active_debug_tabs = self.current_debug_pane()

    def restore_floating_debug_widget(self, dialog):
        widget = getattr(dialog, "widget", None)
        if widget is None:
            return
        if dialog in self.debug_floating_dialogs:
            self.debug_floating_dialogs.remove(dialog)
        target = dialog.previous_pane if dialog.previous_pane in self.debug_panes else self.current_debug_pane()
        dialog._restoring = True
        dialog.widget = None
        if dialog.layout():
            dialog.layout().removeWidget(widget)
        widget.setParent(None)
        self.add_debug_tab(widget, dialog.title, target)
        dialog.hide()
        dialog.deleteLater()

    def close_floating_debug_dialog(self, dialog):
        widget = getattr(dialog, "widget", None)
        if widget is None:
            return
        if dialog in self.debug_floating_dialogs:
            self.debug_floating_dialogs.remove(dialog)
        dialog._restoring = True
        dialog.widget = None
        if dialog.layout():
            dialog.layout().removeWidget(widget)
        widget.setParent(None)
        self.closed_debug_tabs.append({
            "widget": widget,
            "title": dialog.title,
            "tooltip": "",
            "icon": QIcon(),
            "source_pane": dialog.previous_pane,
        })
        dialog.hide()
        dialog.deleteLater()
        self.statusBar().showMessage(f"Closed debug view: {dialog.title}", 2000)

    def activate_debug_widget(self, widget):
        for pane in list(self.debug_panes):
            index = pane.indexOf(widget)
            if index >= 0:
                pane.setCurrentIndex(index)
                self.active_debug_tabs = pane
                return True
        for dialog in list(self.debug_floating_dialogs):
            if getattr(dialog, "widget", None) is widget:
                dialog.raise_()
                dialog.activateWindow()
                return True
        for index, tab in enumerate(list(self.closed_debug_tabs)):
            if tab.get("widget") is widget:
                self.restore_debug_tab(index)
                return self.activate_debug_widget(widget)
        return False

    def hide_debug_tool_window(self):
        if not hasattr(self, "debug_panel") or not self.debug_panel.isVisible():
            return
        self._last_debug_sizes = self.middle_splitter.sizes()
        self.debug_panel.hide()
        self.middle_splitter.setSizes([max(1, sum(self._last_debug_sizes)), 0])
        self.update_activity_buttons()

    def show_debug_tool_window(self):
        if not hasattr(self, "debug_panel"):
            return
        self.debug_panel.show()
        if self._last_debug_sizes and len(self._last_debug_sizes) >= 2 and self._last_debug_sizes[1] > 0:
            self.middle_splitter.setSizes(self._last_debug_sizes)
        else:
            total = max(600, self.middle_splitter.height())
            editor_min = self.editor_container.minimumHeight() if hasattr(self, "editor_container") else 100
            debug_height = max(220, total // 3)
            self.middle_splitter.setSizes([max(editor_min, total - debug_height), debug_height])
        self.update_activity_buttons()

    def toggle_debug_tool_window(self):
        if hasattr(self, "debug_panel") and self.debug_panel.isVisible():
            self.hide_debug_tool_window()
        else:
            self.show_debug_tool_window()

    def maximize_debug_tool_window(self):
        if not hasattr(self, "debug_panel"):
            return
        self.show_debug_tool_window()
        total = max(300, self.middle_splitter.height())
        editor_min = self.editor_container.minimumHeight() if hasattr(self, "editor_container") else 100
        self.middle_splitter.setSizes([editor_min, max(80, total - editor_min)])

    def minimize_debug_tool_window(self):
        if not hasattr(self, "debug_panel"):
            return
        self.show_debug_tool_window()
        total = max(300, self.middle_splitter.height())
        self.middle_splitter.setSizes([max(1, total - self.debug_panel.minimumHeight()), self.debug_panel.minimumHeight()])

    def _tool_window_drag_id_from_object(self, obj):
        widget = self._widget_from_event_object(obj)
        if isinstance(widget, QPushButton):
            if widget.objectName() == "ActivityButton":
                tool_id = widget.property("toolWindowId")
                return str(tool_id) if tool_id else None
            return None
        while widget:
            name = widget.objectName()
            if name in {"ToolWindowHeader", "ToolWindowTitle", "ToolWindowIcon"}:
                tool_id = widget.property("toolWindowId")
                if tool_id:
                    return str(tool_id)
            widget = widget.parentWidget()
        return None

    def _handle_tool_window_drag_event(self, obj, event):
        event_type = event.type()
        if event_type == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            tool_id = self._tool_window_drag_id_from_object(obj)
            if not tool_id or tool_id not in self.tool_windows:
                return False
            self._tool_window_drag = {
                "tool_id": tool_id,
                "press_global": self._event_global_pos(event),
                "active": False,
                "zone": "floating",
            }
            return False

        state = self._tool_window_drag
        if not state:
            return False

        if event_type == QEvent.Type.MouseMove:
            if not (event.buttons() & Qt.MouseButton.LeftButton):
                self._tool_window_drag = None
                self._hide_debug_drop_overlay()
                return False
            global_pos = self._event_global_pos(event)
            if not state.get("active"):
                if (global_pos - state["press_global"]).manhattanLength() < QApplication.startDragDistance():
                    return False
                state["active"] = True
            self._update_tool_drop_overlay(global_pos)
            event.accept()
            return True

        if event_type == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            global_pos = self._event_global_pos(event)
            active = bool(state.get("active"))
            tool_id = state.get("tool_id")
            zone = state.get("zone", "floating")
            self._tool_window_drag = None
            self._hide_debug_drop_overlay()
            if active and tool_id:
                self.move_tool_window_to_zone(tool_id, zone, global_pos)
                event.accept()
                return True
            return False

        return False

    def _tool_drop_zone_rects(self):
        parent = self.centralWidget() or self
        parent_rect = parent.rect()
        target = parent_rect.adjusted(14, 14, -14, -14)
        if target.width() < 200 or target.height() < 160:
            target = parent_rect.adjusted(8, 8, -8, -8)

        side_w = max(92, min(190, target.width() // 5))
        band_h = max(64, min(130, target.height() // 5))
        left = QRect(target.left(), target.top(), side_w, target.height())
        right = QRect(target.right() - side_w + 1, target.top(), side_w, target.height())
        top = QRect(
            target.left() + side_w,
            target.top(),
            max(1, target.width() - side_w * 2),
            band_h
        )
        bottom = QRect(
            target.left() + side_w,
            target.bottom() - band_h + 1,
            max(1, target.width() - side_w * 2),
            band_h
        )
        center = QRect(
            target.left() + side_w,
            target.top() + band_h,
            max(1, target.width() - side_w * 2),
            max(1, target.height() - band_h * 2)
        )
        floating = QRect(parent_rect.right() - 176, parent_rect.top() + 18, 156, 56)
        return {
            "left": left,
            "right": right,
            "top": top,
            "bottom": bottom,
            "center": center,
            "floating": floating,
        }

    def _tool_drop_zone_at(self, global_pos):
        parent = self.centralWidget() or self
        local = parent.mapFromGlobal(global_pos)
        rects = self._tool_drop_zone_rects()
        if not parent.rect().contains(local):
            return "floating"
        for zone in ("floating", "left", "right", "top", "bottom", "center"):
            if rects.get(zone, QRect()).contains(local):
                return zone
        return "floating"

    def _update_tool_drop_overlay(self, global_pos):
        overlay = self._ensure_debug_drop_overlay()
        rects = self._tool_drop_zone_rects()
        zone = self._tool_drop_zone_at(global_pos)
        if self._tool_window_drag is not None:
            self._tool_window_drag["zone"] = zone
        overlay.set_drop_state(zone, rects, {
            "left": "Dock Left",
            "right": "Dock Right",
            "top": "Dock Debug",
            "bottom": "Dock Bottom",
            "center": "Dock Debug",
            "floating": "Pop Out",
        })
        overlay.show()

    def register_tool_window(self, tool_id, title, content, icon_kind, area):
        frame = ToolWindowFrame(self, tool_id, title, content, icon_kind)
        self.tool_windows[tool_id] = {
            "id": tool_id,
            "title": title,
            "frame": frame,
            "content": content,
            "icon_kind": icon_kind,
            "default_area": area,
            "area": "hidden",
            "last_area": area,
            "tab_widget": None,
            "debug_pane": None,
            "dialog": None,
        }
        self._dock_tool_window_to_area(tool_id, area, skip_remove=True, activate=False)
        return frame

    def _tool_window_id_for_frame(self, frame):
        for tool_id, record in self.tool_windows.items():
            if record.get("frame") is frame:
                return tool_id
        return None

    def _side_tabs_for_area(self, area):
        if area == "left":
            return getattr(self, "left_tabs", None)
        if area == "right":
            return getattr(self, "right_tool_tabs", None)
        return None

    def _expand_left_tool_area(self):
        if not hasattr(self, "left_tabs"):
            return
        self.left_tabs.show()
        sizes = self.main_splitter.sizes()
        if len(sizes) >= 4 and sizes[1] <= 12:
            total = max(900, sum(sizes))
            left_bar = self.left_activity_bar.width() if hasattr(self, "left_activity_bar") else 44
            right_bar = self.right_activity_bar.width() if hasattr(self, "right_activity_bar") else 44
            self.main_splitter.setSizes([left_bar, 260, max(360, total - left_bar - right_bar - 260), right_bar])
        elif len(sizes) >= 3 and sizes[1] <= 12:
            total = max(900, sum(sizes))
            self.main_splitter.setSizes([44, 260, max(300, total - 304)])

    def _expand_right_tool_area(self):
        if not hasattr(self, "right_tool_tabs"):
            return
        self.right_tool_tabs.show()
        sizes = self.right_splitter.sizes()
        if len(sizes) >= 2 and sizes[1] <= 12:
            total = max(700, sum(sizes))
            width = max(220, min(int(self._last_right_tool_width or 300), max(220, total - 320)))
            self.right_splitter.setSizes([max(320, total - width), width])

    def _remove_tool_window_from_container(self, tool_id):
        record = self.tool_windows.get(tool_id)
        if not record:
            return
        frame = record.get("frame")
        area = record.get("area")

        if area in {"left", "right"}:
            tabs = record.get("tab_widget") or self._side_tabs_for_area(area)
            if tabs is not None:
                index = tabs.indexOf(frame)
                if index >= 0:
                    tabs.removeTab(index)
                if tabs.count() <= 0:
                    tabs.hide()
        elif area in {"bottom", "top", "center", "debug"}:
            for pane in list(self.debug_panes):
                index = pane.indexOf(frame)
                if index >= 0:
                    pane.removeTab(index)
                    self._remove_debug_pane_if_empty(pane)
                    break
        elif area == "floating":
            dialog = record.get("dialog")
            if dialog is not None:
                dialog._restoring = True
                if dialog.layout() and frame is not None:
                    dialog.layout().removeWidget(frame)
                dialog.frame = None
                if dialog in self.tool_floating_dialogs:
                    self.tool_floating_dialogs.remove(dialog)
                dialog.close()
                dialog.deleteLater()

        if frame is not None:
            frame.setParent(None)
        record["tab_widget"] = None
        record["debug_pane"] = None
        record["dialog"] = None

    def _dock_tool_window_to_side(self, tool_id, area, skip_remove=False, activate=True):
        record = self.tool_windows.get(tool_id)
        tabs = self._side_tabs_for_area(area)
        if not record or tabs is None:
            return
        frame = record["frame"]
        if not skip_remove:
            self._remove_tool_window_from_container(tool_id)
        was_empty = tabs.count() <= 0
        if tabs.indexOf(frame) < 0:
            tabs.addTab(frame, record["title"])
        if activate or was_empty:
            tabs.setCurrentWidget(frame)
        record["area"] = area
        record["last_area"] = area
        record["tab_widget"] = tabs
        record["debug_pane"] = None
        record["dialog"] = None
        if activate:
            if area == "left":
                self._expand_left_tool_area()
            else:
                self._expand_right_tool_area()
        self.update_activity_buttons()

    def _dock_tool_window_to_debug(self, tool_id, area="bottom", skip_remove=False, activate=True):
        record = self.tool_windows.get(tool_id)
        if not record:
            return
        frame = record["frame"]
        if not skip_remove:
            self._remove_tool_window_from_container(tool_id)
        pane = self.current_debug_pane()
        if pane is None:
            pane = self._create_debug_tab_pane()
            self.debug_root_splitter.addWidget(pane)
        if pane.indexOf(frame) < 0:
            self.add_debug_tab(frame, record["title"], pane)
        pane.setCurrentWidget(frame)
        record["area"] = area
        record["last_area"] = area
        record["tab_widget"] = None
        record["debug_pane"] = pane
        record["dialog"] = None
        if activate:
            self.show_debug_tool_window()
            self.activate_debug_widget(frame)
        self.update_activity_buttons()

    def _float_tool_window(self, tool_id, skip_remove=False):
        record = self.tool_windows.get(tool_id)
        if not record:
            return
        frame = record["frame"]
        previous_area = record.get("area")
        if previous_area in {"hidden", "floating"}:
            previous_area = record.get("last_area") or record.get("default_area")
        if not skip_remove:
            self._remove_tool_window_from_container(tool_id)
        dialog = FloatingToolDialog(self, tool_id, frame, record["title"], previous_area=previous_area)
        self.tool_floating_dialogs.append(dialog)
        record["area"] = "floating"
        record["dialog"] = dialog
        record["tab_widget"] = None
        record["debug_pane"] = None
        if previous_area not in {"floating", "hidden", None}:
            record["last_area"] = previous_area
        dialog.show()
        self.update_activity_buttons()

    def toggle_tool_window_float(self, tool_id):
        record = self.tool_windows.get(tool_id)
        if not record:
            return
        if record.get("area") == "floating":
            target_area = record.get("last_area") or record.get("default_area") or "right"
            if target_area == "floating":
                target_area = record.get("default_area") or "right"
            self._dock_tool_window_to_area(tool_id, target_area)
        else:
            self._dock_tool_window_to_area(tool_id, "floating")

    def _dock_tool_window_to_area(self, tool_id, area, skip_remove=False, activate=True):
        area = area if area in {"left", "right", "bottom", "top", "center", "debug", "floating"} else "floating"
        if area in {"left", "right"}:
            self._dock_tool_window_to_side(tool_id, area, skip_remove=skip_remove, activate=activate)
        elif area == "floating":
            self._float_tool_window(tool_id, skip_remove=skip_remove)
        else:
            self._dock_tool_window_to_debug(tool_id, area=area, skip_remove=skip_remove, activate=activate)

    def move_tool_window_to_zone(self, tool_id, zone, global_pos=None):
        if tool_id not in self.tool_windows:
            return
        zone_to_area = {
            "left": "left",
            "right": "right",
            "top": "bottom",
            "bottom": "bottom",
            "center": "bottom",
            "floating": "floating",
        }
        self._dock_tool_window_to_area(tool_id, zone_to_area.get(zone, "floating"))

    def restore_floating_tool_window(self, dialog):
        tool_id = getattr(dialog, "tool_id", None)
        record = self.tool_windows.get(tool_id)
        frame = getattr(dialog, "frame", None)
        if not record or frame is None:
            return
        if dialog in self.tool_floating_dialogs:
            self.tool_floating_dialogs.remove(dialog)
        dialog._restoring = True
        dialog.frame = None
        if dialog.layout():
            dialog.layout().removeWidget(frame)
        frame.setParent(None)
        record["area"] = "hidden"
        record["dialog"] = None
        target_area = dialog.previous_area or record.get("last_area") or record.get("default_area")
        if target_area == "floating":
            target_area = record.get("default_area", "right")
        self._dock_tool_window_to_area(tool_id, target_area, skip_remove=True)
        dialog.hide()
        dialog.deleteLater()

    def close_floating_tool_window(self, dialog):
        tool_id = getattr(dialog, "tool_id", None)
        record = self.tool_windows.get(tool_id)
        frame = getattr(dialog, "frame", None)
        if not record or frame is None:
            return
        if dialog in self.tool_floating_dialogs:
            self.tool_floating_dialogs.remove(dialog)
        dialog._restoring = True
        dialog.frame = None
        if dialog.layout():
            dialog.layout().removeWidget(frame)
        frame.setParent(None)
        record["area"] = "hidden"
        record["tab_widget"] = None
        record["debug_pane"] = None
        record["dialog"] = None
        dialog.hide()
        dialog.deleteLater()
        self.update_activity_buttons()

    def show_tool_window(self, tool_id):
        record = self.tool_windows.get(tool_id)
        if not record:
            return
        area = record.get("area")
        frame = record.get("frame")
        if area in {"left", "right"}:
            tabs = record.get("tab_widget") or self._side_tabs_for_area(area)
            if tabs is not None and tabs.indexOf(frame) >= 0:
                tabs.setCurrentWidget(frame)
                if area == "left":
                    self._expand_left_tool_area()
                else:
                    self._expand_right_tool_area()
                self.update_activity_buttons()
                return
        if area in {"bottom", "top", "center", "debug"}:
            if self.activate_debug_widget(frame):
                self.show_debug_tool_window()
                self.update_activity_buttons()
                return
        if area == "floating":
            dialog = record.get("dialog")
            if dialog is not None:
                dialog.show()
                dialog.raise_()
                dialog.activateWindow()
                self.update_activity_buttons()
                return

        target_area = record.get("last_area") or record.get("default_area") or "right"
        if target_area == "floating":
            target_area = record.get("default_area") or "right"
        self._dock_tool_window_to_area(tool_id, target_area)

    def hide_tool_window(self, tool_id):
        record = self.tool_windows.get(tool_id)
        if not record:
            return
        area = record.get("area")
        frame = record.get("frame")
        if area == "left":
            self.hide_left_tool_window()
        elif area == "right":
            self.hide_right_tool_window()
        elif area in {"bottom", "top", "center", "debug"}:
            self._remove_tool_window_from_container(tool_id)
            frame.setParent(None)
            record["area"] = "hidden"
        elif area == "floating":
            self._remove_tool_window_from_container(tool_id)
            frame.setParent(None)
            record["area"] = "hidden"
        self.update_activity_buttons()

    def toggle_tool_window(self, tool_id):
        if self.is_tool_window_active(tool_id):
            self.hide_tool_window(tool_id)
        else:
            self.show_tool_window(tool_id)

    def is_tool_window_active(self, tool_id):
        record = self.tool_windows.get(tool_id)
        if not record:
            return False
        area = record.get("area")
        frame = record.get("frame")
        if area in {"left", "right"}:
            tabs = record.get("tab_widget") or self._side_tabs_for_area(area)
            return bool(tabs is not None and tabs.isVisible() and tabs.currentWidget() is frame)
        if area in {"bottom", "top", "center", "debug"}:
            if not hasattr(self, "debug_panel") or not self.debug_panel.isVisible():
                return False
            return any(pane.isVisible() and pane.currentWidget() is frame for pane in self.debug_panes)
        if area == "floating":
            dialog = record.get("dialog")
            return bool(dialog is not None and dialog.isVisible())
        return False

    def show_tool_window_menu(self, tool_id, pos=None):
        if tool_id not in self.tool_windows:
            return
        menu = QMenu(self)
        menu.addAction("Dock Left", lambda: self._dock_tool_window_to_area(tool_id, "left"))
        menu.addAction("Dock Right", lambda: self._dock_tool_window_to_area(tool_id, "right"))
        menu.addAction("Dock Bottom", lambda: self._dock_tool_window_to_area(tool_id, "bottom"))
        menu.addSeparator()
        menu.addAction("Pop Out", lambda: self._dock_tool_window_to_area(tool_id, "floating"))
        menu.addAction("Hide", lambda: self.hide_tool_window(tool_id))
        frame = self.tool_windows[tool_id].get("frame")
        header = getattr(frame, "header", None)
        if header is not None and pos is not None:
            menu.exec(header.mapToGlobal(pos))
        else:
            menu.exec(self.mapToGlobal(self.rect().center()))

    def update_editor_container_minimum_height(self):
        if not hasattr(self, "editor_container"):
            return
        line_height = max(16, create_code_font(self.editor_font_size).pointSize() + 8)
        self.editor_container.setMinimumHeight(max(84, line_height * 3 + 42))

    def update_activity_buttons(self):
        if hasattr(self, "btn_activity_project"):
            self.btn_activity_project.setChecked(self.is_tool_window_active("project"))
        if hasattr(self, "btn_activity_symbols"):
            self.btn_activity_symbols.setChecked(self.is_tool_window_active("symbols"))
        if hasattr(self, "btn_activity_watch"):
            self.btn_activity_watch.setChecked(self.is_tool_window_active("watch"))
        if hasattr(self, "btn_activity_svd"):
            self.btn_activity_svd.setChecked(self.is_tool_window_active("svd"))
        if hasattr(self, "btn_activity_debug") and hasattr(self, "debug_panel"):
            self.btn_activity_debug.setChecked(self.debug_panel.isVisible())
        for record in getattr(self, "tool_windows", {}).values():
            frame = record.get("frame")
            if hasattr(frame, "refresh_window_actions"):
                frame.refresh_window_actions()

    def show_left_tool_window(self, tab_index=0):
        tool_ids = ["project", "symbols"]
        if hasattr(self, "tool_windows") and 0 <= int(tab_index) < len(tool_ids):
            tool_id = tool_ids[int(tab_index)]
            if tool_id in self.tool_windows:
                self.show_tool_window(tool_id)
                return
        if not hasattr(self, "left_tabs"):
            return
        self.left_tabs.setCurrentIndex(max(0, min(int(tab_index), self.left_tabs.count() - 1)))
        self._expand_left_tool_area()
        self.update_activity_buttons()

    def hide_left_tool_window(self):
        if not hasattr(self, "left_tabs"):
            return
        self.left_tabs.hide()
        self.update_activity_buttons()

    def toggle_left_tool_window(self, tab_index=0):
        if not hasattr(self, "left_tabs"):
            return
        if self.left_tabs.isVisible() and self.left_tabs.currentIndex() == tab_index:
            self.hide_left_tool_window()
        else:
            self.show_left_tool_window(tab_index)

    def toggle_project_tool_window(self):
        self.toggle_tool_window("project")

    def toggle_symbols_tool_window(self):
        self.toggle_tool_window("symbols")

    def show_right_tool_window(self, tab_index=0):
        tool_ids = ["watch", "svd"]
        if hasattr(self, "tool_windows") and 0 <= int(tab_index) < len(tool_ids):
            tool_id = tool_ids[int(tab_index)]
            if tool_id in self.tool_windows:
                self.show_tool_window(tool_id)
                return
        if not hasattr(self, "right_tool_tabs"):
            return
        self.right_tool_tabs.setCurrentIndex(max(0, min(int(tab_index), self.right_tool_tabs.count() - 1)))
        self._expand_right_tool_area()
        self.update_activity_buttons()

    def hide_right_tool_window(self):
        if not hasattr(self, "right_tool_tabs") or not self.right_tool_tabs.isVisible():
            return
        sizes = self.right_splitter.sizes()
        if len(sizes) >= 2 and sizes[1] > 12:
            self._last_right_tool_width = sizes[1]
        self.right_tool_tabs.hide()
        if len(sizes) >= 2:
            self.right_splitter.setSizes([max(1, sum(sizes)), 0])
        self.update_activity_buttons()

    def toggle_right_tool_window(self, tab_index=0):
        if not hasattr(self, "right_tool_tabs"):
            return
        if self.right_tool_tabs.isVisible() and self.right_tool_tabs.currentIndex() == tab_index:
            self.hide_right_tool_window()
        else:
            self.show_right_tool_window(tab_index)

    def show_watch_tool_window(self):
        self.show_tool_window("watch")

    def hide_watch_tool_window(self):
        self.hide_tool_window("watch")

    def toggle_watch_tool_window(self):
        self.toggle_tool_window("watch")

    def show_svd_tool_window(self):
        self.show_tool_window("svd")

    def hide_svd_tool_window(self):
        self.hide_tool_window("svd")

    def toggle_svd_tool_window(self):
        self.toggle_tool_window("svd")

    # ----------------- UI 布局构建 -----------------
    def create_find_bar(self):
        self.find_bar = QFrame()
        self.find_bar.setObjectName("FindBar")
        self.find_bar.setVisible(False)

        layout = QHBoxLayout(self.find_bar)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(6)

        layout.addWidget(QLabel("Find"))
        self.le_find = QLineEdit()
        self.le_find.setObjectName("FindInput")
        self.le_find.setPlaceholderText("Search in current file")
        self.le_find.textChanged.connect(lambda *_: self.update_find_results())
        layout.addWidget(self.le_find, 1)

        self.lbl_find_status = QLabel("0/0")
        self.lbl_find_status.setObjectName("FindStatusLabel")
        layout.addWidget(self.lbl_find_status)

        self.btn_find_prev = QPushButton("Prev")
        self.btn_find_prev.setToolTip("Previous match (Shift+Enter)")
        self.btn_find_prev.clicked.connect(self.find_previous_match)
        layout.addWidget(self.btn_find_prev)

        self.btn_find_next = QPushButton("Next")
        self.btn_find_next.setToolTip("Next match (Enter)")
        self.btn_find_next.clicked.connect(self.find_next_match)
        layout.addWidget(self.btn_find_next)

        self.chk_find_case = QCheckBox("Aa")
        self.chk_find_case.setToolTip("Match case")
        self.chk_find_case.stateChanged.connect(lambda *_: self.update_find_results())
        layout.addWidget(self.chk_find_case)

        self.lbl_replace = QLabel("Replace")
        self.le_replace = QLineEdit()
        self.le_replace.setObjectName("FindInput")
        self.le_replace.setPlaceholderText("Replacement")
        self.btn_replace_current = QPushButton("Replace")
        self.btn_replace_current.clicked.connect(self.replace_current_match)
        self.btn_replace_all_current = QPushButton("All")
        self.btn_replace_all_current.setToolTip("Replace all in current file")
        self.btn_replace_all_current.clicked.connect(self.replace_all_in_current_file)
        self.find_replace_widgets = [
            self.lbl_replace,
            self.le_replace,
            self.btn_replace_current,
            self.btn_replace_all_current,
        ]
        for widget in self.find_replace_widgets:
            layout.addWidget(widget)
            widget.setVisible(False)

        self.btn_find_close = self._make_icon_button("", "Close search (Esc)", self.hide_find_bar, size=24, icon_kind="close", warn=True)
        layout.addWidget(self.btn_find_close)

        shortcut_next = QShortcut(QKeySequence("Return"), self.find_bar)
        shortcut_next.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_next.activated.connect(self.find_next_match)
        shortcut_enter_next = QShortcut(QKeySequence("Enter"), self.find_bar)
        shortcut_enter_next.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_enter_next.activated.connect(self.find_next_match)
        shortcut_prev = QShortcut(QKeySequence("Shift+Return"), self.find_bar)
        shortcut_prev.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_prev.activated.connect(self.find_previous_match)
        shortcut_enter_prev = QShortcut(QKeySequence("Shift+Enter"), self.find_bar)
        shortcut_enter_prev.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_enter_prev.activated.connect(self.find_previous_match)
        shortcut_close = QShortcut(QKeySequence("Esc"), self.find_bar)
        shortcut_close.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut_close.activated.connect(self.hide_find_bar)

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ================= 1. 顶部控制工具栏 =================
        toolbar_frame = QFrame()
        toolbar_frame.setObjectName("ToolbarFrame")
        toolbar_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        toolbar_layout = QVBoxLayout(toolbar_frame)
        toolbar_layout.setContentsMargins(10, 6, 10, 6)
        toolbar_layout.setSpacing(6)

        # -- Toolbar Row 1: 项目与构建操作 --
        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.lbl_title = QLabel("Embedded Tool")
        self.lbl_title.setObjectName("ProjectTitle")
        row1.addWidget(self.lbl_title)

        btn_select_proj = QPushButton("Open")
        btn_select_proj.setToolTip("Open Project")
        btn_select_proj.clicked.connect(self.select_project_folder)
        row1.addWidget(btn_select_proj)

        self.btn_save = QPushButton("Save")
        self.btn_save.setToolTip("Save Current File (Ctrl+S)")
        self.btn_save.clicked.connect(self.save_current_file)
        row1.addWidget(self.btn_save)

        row1.addSpacing(8)
        row1.addWidget(QLabel("Backend:"))
        self.cb_backend = QComboBox()
        self.cb_backend.addItems(["PyOCD", "OpenOCD"])
        self.cb_backend.currentTextChanged.connect(self.on_backend_changed)
        row1.addWidget(self.cb_backend)

        self.btn_target = QPushButton("Target: Auto")
        self.btn_target.clicked.connect(self.select_target)
        row1.addWidget(self.btn_target)

        row1.addStretch()

        self.cb_build_type = QComboBox()
        self.cb_build_type.addItems(["Debug", "Release", "MinSizeRel"])
        row1.addWidget(self.cb_build_type)

        self.btn_build = self._make_top_icon_button(
            "build", "Build Project (Ctrl+B)", self.start_build,
            object_name="TopIconButtonBuild"
        )
        row1.addWidget(self.btn_build)

        self.btn_flash = self._make_top_icon_button(
            "flash", "Flash Target", self.start_flash,
            object_name="TopIconButtonDownload", icon_color="#ffffff"
        )
        row1.addWidget(self.btn_flash)

        self.btn_monitor = self._make_top_icon_button(
            "start", "Start/Stop Monitor", self.toggle_monitor,
            object_name="TopIconButtonRun", icon_color="#ffffff"
        )
        row1.addWidget(self.btn_monitor)

        self.btn_scope = self._make_top_icon_button("scope", "Open Oscilloscope", self.open_scope)
        row1.addWidget(self.btn_scope)

        self.btn_theme = self._make_top_icon_button("light", "Toggle Theme", self.toggle_theme)
        row1.addWidget(self.btn_theme)

        toolbar_layout.addLayout(row1)

        # -- Toolbar Row 2: 调试与环境高级选项 --
        row2 = QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(QLabel("CMake Options:"))
        self.le_cmake_opts = QLineEdit()
        self.le_cmake_opts.setPlaceholderText("e.g. -DROBOT_ID=1")
        self.le_cmake_opts.setMinimumWidth(90)
        self.le_cmake_opts.textChanged.connect(self.save_project_settings)
        row2.addWidget(self.le_cmake_opts, stretch=3)

        row2.addSpacing(8)
        row2.addWidget(QLabel("Flash:"))
        self.cb_flash_mode = QComboBox()
        self.cb_flash_mode.addItems(["Run", "Program", "Erase"])
        self.cb_flash_mode.currentTextChanged.connect(self.save_project_settings)
        row2.addWidget(self.cb_flash_mode)

        self.lbl_cfg = QLabel("OpenOCD Config:")
        row2.addWidget(self.lbl_cfg)
        self.cb_cfg_file = QComboBox()
        self.cb_cfg_file.setMinimumWidth(120)
        self.cb_cfg_file.currentIndexChanged.connect(self.save_project_settings)
        row2.addWidget(self.cb_cfg_file, stretch=2)

        self.btn_browse_cfg = QPushButton("...")
        self.btn_browse_cfg.setToolTip("Browse OpenOCD Config")
        self.btn_browse_cfg.clicked.connect(self.browse_cfg)
        row2.addWidget(self.btn_browse_cfg)

        toolbar_layout.addLayout(row2)
        main_layout.addWidget(toolbar_frame, stretch=0)

        # ================= 2. 主分割视窗 (左右结构) =================
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._configure_splitter(self.main_splitter)
        main_layout.addWidget(self.main_splitter, stretch=1)

        self.left_activity_bar = QFrame()
        self.left_activity_bar.setObjectName("LeftActivityBar")
        self.left_activity_bar.setFixedWidth(44)
        self.activity_bar = self.left_activity_bar
        left_activity_layout = QVBoxLayout(self.left_activity_bar)
        left_activity_layout.setContentsMargins(4, 6, 4, 6)
        left_activity_layout.setSpacing(6)

        self.btn_activity_project = self._make_activity_button("", "Project", self.toggle_project_tool_window, "project")
        self.btn_activity_project.setProperty("toolWindowId", "project")
        left_activity_layout.addWidget(self.btn_activity_project)
        self.btn_activity_symbols = self._make_activity_button("", "Symbols", self.toggle_symbols_tool_window, "symbols")
        self.btn_activity_symbols.setProperty("toolWindowId", "symbols")
        left_activity_layout.addWidget(self.btn_activity_symbols)
        left_activity_layout.addStretch()
        self.btn_activity_debug = self._make_activity_button("", "Debug", self.toggle_debug_tool_window, "debug")
        left_activity_layout.addWidget(self.btn_activity_debug)

        self.main_splitter.addWidget(self.left_activity_bar)

        # -- Left Column Tabs (File Tree & Symbol List) --
        self.left_tabs = QTabWidget()
        self.left_tabs.setObjectName("ToolWindowTabs")
        self.left_tabs.setMinimumWidth(120)
        self.left_tabs.currentChanged.connect(lambda *_: self.update_activity_buttons())
        self.left_tabs.tabBar().hide()
        
        # Tab 1: File System Tree
        self.file_model = QFileSystemModel()
        self.project_icon_provider = ProjectFileIconProvider(self)
        self.file_model.setIconProvider(self.project_icon_provider)
        self.file_model.setRootPath("")
        self.tree_files = QTreeView()
        self.tree_files.setModel(self.file_model)
        self.tree_files.setHeaderHidden(True)
        for i in range(1, 4): self.tree_files.hideColumn(i) # 仅显示文件名
        self.tree_files.doubleClicked.connect(self.on_file_double_clicked)
        self.project_tool_frame = self.register_tool_window("project", "Project", self.tree_files, "project", "left")

        # Tab 2: Symbols List
        self.symbol_widget = QWidget()
        sym_layout = QVBoxLayout(self.symbol_widget)
        sym_layout.setContentsMargins(5, 5, 5, 5)
        self.search_symbols = QLineEdit()
        self.search_symbols.setPlaceholderText("Filter symbols...")
        self.search_symbols.textChanged.connect(self.filter_symbols)
        sym_layout.addWidget(self.search_symbols)

        self.tbl_syms = AutoTableWidget(0, 3, [0.45, 0.30, 0.25])
        self.tbl_syms.setHorizontalHeaderLabels(["Name", "Type", "Addr"])
        self.tbl_syms.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_syms.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_syms.doubleClicked.connect(self.add_watch_from_table)
        # 右键菜单用于设置断点
        self.tbl_syms.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl_syms.customContextMenuRequested.connect(self.on_symbol_context_menu)
        sym_layout.addWidget(self.tbl_syms)
        self.symbols_tool_frame = self.register_tool_window("symbols", "Symbols", self.symbol_widget, "symbols", "left")

        self.main_splitter.addWidget(self.left_tabs)

        # ================= 3. 居中与右侧面板分割 (编辑器/调试面板与监视器) =================
        self.right_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._configure_splitter(self.right_splitter)
        self.main_splitter.addWidget(self.right_splitter)

        self.right_activity_bar = QFrame()
        self.right_activity_bar.setObjectName("RightActivityBar")
        self.right_activity_bar.setFixedWidth(44)
        right_activity_layout = QVBoxLayout(self.right_activity_bar)
        right_activity_layout.setContentsMargins(4, 6, 4, 6)
        right_activity_layout.setSpacing(6)
        self.btn_activity_watch = self._make_activity_button("", "Watch", self.toggle_watch_tool_window, "watch")
        self.btn_activity_watch.setProperty("toolWindowId", "watch")
        right_activity_layout.addWidget(self.btn_activity_watch)
        self.btn_activity_svd = self._make_activity_button("", "Peripheral Registers", self.toggle_svd_tool_window, "peripheral")
        self.btn_activity_svd.setProperty("toolWindowId", "svd")
        right_activity_layout.addWidget(self.btn_activity_svd)
        right_activity_layout.addStretch()
        self.main_splitter.addWidget(self.right_activity_bar)

        # -- Middle Panel (Editor & Debug Panel) --
        self.middle_splitter = QSplitter(Qt.Orientation.Vertical)
        self._configure_splitter(self.middle_splitter)
        self.middle_splitter.setMinimumWidth(260)
        self.right_splitter.addWidget(self.middle_splitter)

        # TabWidget 1: Editor Tabs
        self.editor_container = QWidget()
        editor_container_layout = QVBoxLayout(self.editor_container)
        editor_container_layout.setContentsMargins(0, 0, 0, 0)
        editor_container_layout.setSpacing(0)

        self.editor_root_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._configure_editor_splitter(self.editor_root_splitter)
        self.tab_widget = self._create_editor_tab_pane()
        self.editor_root_splitter.addWidget(self.tab_widget)
        editor_container_layout.addWidget(self.editor_root_splitter, 1)

        self.create_find_bar()
        editor_container_layout.addWidget(self.find_bar)
        self.middle_splitter.addWidget(self.editor_container)

        # Debug tool window: compact controls + debug tabs
        self.debug_panel = QFrame()
        self.debug_panel.setObjectName("DebugPanel")
        self.debug_panel.setMinimumHeight(34)
        self.debug_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        debug_panel_layout = QVBoxLayout(self.debug_panel)
        debug_panel_layout.setContentsMargins(0, 0, 0, 0)
        debug_panel_layout.setSpacing(0)

        debug_toolbar = QHBoxLayout()
        debug_toolbar.setContentsMargins(6, 4, 6, 4)
        debug_toolbar.setSpacing(5)
        lbl_debug = QLabel("Debug")
        lbl_debug.setObjectName("DebugToolTitle")
        debug_toolbar.addWidget(lbl_debug)

        self.btn_continue = self._make_icon_button("", "Continue (F5)", self.continue_run, icon_kind="continue", accent=True)
        debug_toolbar.addWidget(self.btn_continue)

        self.btn_halt = self._make_icon_button("", "Halt Target", self.halt_target, "IconToolButtonWarn", icon_kind="halt", warn=True)
        debug_toolbar.addWidget(self.btn_halt)

        self.btn_step_over = self._make_icon_button("", "Step Over (F10)", self.step_over, icon_kind="step_over")
        debug_toolbar.addWidget(self.btn_step_over)

        self.btn_step_into = self._make_icon_button("", "Step Into (F11)", self.step_into, icon_kind="step_into")
        debug_toolbar.addWidget(self.btn_step_into)

        self.btn_step_out = self._make_icon_button("", "Step Out (Shift+F11)", self.step_out, icon_kind="step_out")
        debug_toolbar.addWidget(self.btn_step_out)

        self.btn_reset = self._make_icon_button("", "Reset Target", self.on_reset_click, "IconToolButtonAccent", icon_kind="reset", accent=True)
        debug_toolbar.addWidget(self.btn_reset)

        debug_toolbar.addWidget(self._make_toolbar_separator())
        debug_toolbar.addStretch()
        self.btn_debug_split_right = self._make_icon_button("", "Split current debug view right", self.split_debug_tab_right, size=26, icon_kind="split_right")
        debug_toolbar.addWidget(self.btn_debug_split_right)
        self.btn_debug_split_down = self._make_icon_button("", "Split current debug view down", self.split_debug_tab_down, size=26, icon_kind="split_down")
        debug_toolbar.addWidget(self.btn_debug_split_down)
        self.btn_debug_float = self._make_icon_button("", "Pop out current debug view", self.float_current_debug_tab, size=26, icon_kind="float")
        debug_toolbar.addWidget(self.btn_debug_float)
        self.btn_debug_restore = self._make_icon_button("", "Restore closed debug view", self.show_restore_debug_menu, size=26, icon_kind="restore")
        debug_toolbar.addWidget(self.btn_debug_restore)
        debug_toolbar.addWidget(self._make_toolbar_separator())
        self.btn_debug_min = self._make_icon_button("", "Minimize debug window", self.minimize_debug_tool_window, size=26, icon_kind="minimize")
        debug_toolbar.addWidget(self.btn_debug_min)
        self.btn_debug_max = self._make_icon_button("", "Maximize debug window", self.maximize_debug_tool_window, size=26, icon_kind="maximize")
        debug_toolbar.addWidget(self.btn_debug_max)
        self.btn_debug_close = self._make_icon_button("", "Hide debug window", self.hide_debug_tool_window, "IconToolButtonWarn", size=26, icon_kind="close", warn=True)
        debug_toolbar.addWidget(self.btn_debug_close)
        debug_panel_layout.addLayout(debug_toolbar)

        self.debug_root_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._configure_debug_splitter(self.debug_root_splitter)
        self.debug_tabs = self._create_debug_tab_pane()
        self.debug_root_splitter.addWidget(self.debug_tabs)
        debug_panel_layout.addWidget(self.debug_root_splitter, 1)
        self.middle_splitter.addWidget(self.debug_panel)
        self.update_editor_container_minimum_height()

        # Console Tab
        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setFont(create_code_font(10))
        self.add_debug_tab(self.txt_log, "Console")

        self.terminal_panel = TerminalPanel(self)
        self.add_debug_tab(self.terminal_panel, "Terminal")

        # Breakpoints Tab
        bp_widget = QWidget()
        bp_layout = QVBoxLayout(bp_widget)
        bp_layout.setContentsMargins(5, 5, 5, 5)
        
        bp_add_layout = QHBoxLayout()
        self.le_bp_addr = QLineEdit()
        self.le_bp_addr.setPlaceholderText("Address/function, optional condition: main if r0 == 3")
        btn_add_bp = QPushButton("Add Breakpoint")
        btn_add_bp.clicked.connect(self.add_breakpoint_manually)
        bp_add_layout.addWidget(self.le_bp_addr)
        bp_add_layout.addWidget(btn_add_bp)
        bp_layout.addLayout(bp_add_layout)
        
        self.tbl_breakpoints = AutoTableWidget(0, 6, [0.10, 0.18, 0.26, 0.26, 0.10, 0.10])
        self.tbl_breakpoints.setHorizontalHeaderLabels(["On", "Address", "Symbol", "Condition", "Hits", "Action"])
        self.tbl_breakpoints.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_breakpoints.itemChanged.connect(self.on_breakpoint_item_changed)
        bp_layout.addWidget(self.tbl_breakpoints)
        self.add_debug_tab(bp_widget, "Breakpoints")

        # Call Stack & Registers Tab
        stack_widget = QWidget()
        stack_layout = QHBoxLayout(stack_widget)
        stack_layout.setContentsMargins(5, 5, 5, 5)
        
        stack_left = QWidget()
        stack_left_layout = QVBoxLayout(stack_left)
        stack_left_layout.setContentsMargins(0, 0, 0, 0)
        
        stack_btn_layout = QHBoxLayout()
        btn_refresh_stack = QPushButton("Refresh")
        btn_refresh_stack.setToolTip("Refresh Call Stack and Registers")
        btn_refresh_stack.clicked.connect(self.request_regs_and_stack)
        stack_btn_layout.addWidget(btn_refresh_stack)
        stack_btn_layout.addStretch()
        stack_left_layout.addLayout(stack_btn_layout)

        self.tbl_stack = AutoTableWidget(0, 5, [0.10, 0.30, 0.35, 0.10, 0.15])
        self.tbl_stack.setHorizontalHeaderLabels(["Frame", "Function", "Source File", "Line", "PC"])
        self.tbl_stack.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_stack.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_stack.doubleClicked.connect(self.on_stack_frame_double_clicked)
        stack_left_layout.addWidget(self.tbl_stack)
        stack_layout.addWidget(stack_left, stretch=3)

        # Core Registers Sidebar
        reg_widget = QWidget()
        reg_layout = QVBoxLayout(reg_widget)
        reg_layout.setContentsMargins(0, 0, 0, 0)
        reg_layout.addWidget(QLabel("Core Registers (Halted):"))
        self.tbl_regs = AutoTableWidget(0, 3, [0.35, 0.35, 0.30])
        self.tbl_regs.setHorizontalHeaderLabels(["Register", "Hex", "Decimal"])
        self.tbl_regs.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_regs.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        reg_layout.addWidget(self.tbl_regs)
        stack_layout.addWidget(reg_widget, stretch=1)

        self.add_debug_tab(stack_widget, "Threads & Registers")

        self.svd_panel = SvdRegisterPanel()
        self.svd_panel.sig_load_requested.connect(self.select_svd_file)
        self.svd_panel.sig_reload_requested.connect(self.reload_svd_file)
        self.svd_panel.sig_refresh_requested.connect(self.request_svd_registers)
        self.right_tool_tabs = QTabWidget()
        self.right_tool_tabs.setObjectName("ToolWindowTabs")
        self.right_tool_tabs.setMinimumWidth(180)
        self.right_tool_tabs.currentChanged.connect(lambda *_: self.update_activity_buttons())
        self.right_tool_tabs.tabBar().hide()

        # -- Right Panel (Watch Tree) --
        self.tree_watch = WatchTreeWidget()
        self.tree_watch.setObjectName("WatchToolWindow")
        self.tree_watch.setMinimumWidth(150)
        self.tree_watch.setAlternatingRowColors(True)
        self.tree_watch.sig_targets_changed.connect(self.sync_engine_targets)
        self.tree_watch.sig_memory_write_req.connect(self.on_memory_write)
        self.tree_watch.sig_add_to_scope.connect(self.add_to_scope_from_tree)
        self.watch_tool_frame = self.register_tool_window("watch", "Watch", self.tree_watch, "watch", "right")
        self.svd_tool_frame = self.register_tool_window("svd", "Peripheral Registers", self.svd_panel, "peripheral", "right")
        self.right_splitter.addWidget(self.right_tool_tabs)

        # 设置分割窗口尺寸比例
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 0)
        self.main_splitter.setStretchFactor(2, 1)
        self.main_splitter.setStretchFactor(3, 0)
        self.right_splitter.setStretchFactor(0, 1)
        self.right_splitter.setStretchFactor(1, 0)
        self.middle_splitter.setStretchFactor(0, 1)
        self.middle_splitter.setStretchFactor(1, 0)
        self.main_splitter.setSizes([44, 250, 1150, 44])
        self.right_splitter.setSizes([850, 300])
        self.middle_splitter.setSizes([500, 300])
        self.update_activity_buttons()

        self.statusBar().showMessage("Ready")

    # ----------------- 路径与环境自动探测 -----------------
    def auto_detect_openocd(self):
        for root, dirs, files in os.walk(TOOLS_DIR):
            for file in files:
                if file.lower() == "openocd.exe":
                    return os.path.join(root, file)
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
                project_cfgs = glob.glob(os.path.join(self.project_dir, "**", "*.cfg"), recursive=True)
                for cfg in project_cfgs:
                    self.cb_cfg_file.addItem(
                        f"[Project] {os.path.relpath(cfg, self.project_dir)}",
                        os.path.normpath(cfg)
                    )

            # 恢复已保存的参数配置
            if self.project_dir:
                cfg_save_path = os.path.join(self.project_dir, ".arm_builder.json")
                if os.path.exists(cfg_save_path):
                    try:
                        with open(cfg_save_path, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                            saved_path = data.get("cfg_path")
                            if saved_path:
                                index = self.cb_cfg_file.findData(saved_path)
                                if index != -1:
                                    self.cb_cfg_file.setCurrentIndex(index)
                                else:
                                    if os.path.exists(saved_path):
                                        self.cb_cfg_file.addItem(f"[External] {os.path.basename(saved_path)}", saved_path)
                                        self.cb_cfg_file.setCurrentIndex(self.cb_cfg_file.count() - 1)
                            self.cb_flash_mode.setCurrentText(data.get("flash_mode", "Run"))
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
        finally:
            self.cb_cfg_file.blockSignals(False)
            self._settings_loading = False
        self.on_backend_changed(self.cb_backend.currentText())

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
        if not self.project_dir: return
        data = {
            "cfg_path": self.cb_cfg_file.currentData(),
            "flash_mode": self.cb_flash_mode.currentText(),
            "cmake_options": self.le_cmake_opts.text(),
            "backend_type": self.cb_backend.currentText(),
            "target_type": self.target_type,
            "svd_path": self.svd_file_path,
            "breakpoints": self.serialize_breakpoints()
        }
        try:
            with open(os.path.join(self.project_dir, ".arm_builder.json"), 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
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

    # ----------------- 界面控制与逻辑切换 -----------------
    def on_backend_changed(self, text):
        is_openocd = (text == "OpenOCD")
        self.lbl_cfg.setVisible(is_openocd)
        self.cb_cfg_file.setVisible(is_openocd)
        self.btn_browse_cfg.setVisible(is_openocd)
        self.save_project_settings()

    def select_project_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Open CMake Project")
        if folder:
            self.project_dir = folder
            self.elf_parser = None
            self.current_firmware_path = None
            self.svd_file_path = ""
            self.svd_parser = None
            if hasattr(self, "svd_panel"):
                self.svd_panel.set_empty_state("Select an SVD file to populate the register tree.")
            self.clear_execution_location()
            self.all_symbols = []
            self.symbol_lookup = {}
            self.filter_symbols("")
            self.restore_breakpoints([])

            user_cfg_dir = os.path.join(self.project_dir, "user_configs")
            if not os.path.exists(user_cfg_dir):
                try: os.makedirs(user_cfg_dir)
                except: pass

            self.lbl_title.setText(f" {os.path.basename(folder)} ")
            self.file_model.setRootPath(self.project_dir)
            self.tree_files.setRootIndex(self.file_model.index(self.project_dir))
            if hasattr(self, "terminal_panel"):
                self.terminal_panel.set_working_directory(self.project_dir)
            
            self.scan_cfg_files()

            # 如果检测到 build 下有编译好的 elf，自动加载图纸
            elf_file = self.get_latest_elf()
            if elf_file:
                self.load_elf_symbols(elf_file)

    def on_file_double_clicked(self, index):
        path = self.file_model.filePath(index)
        if os.path.isfile(path):
            self.open_file_in_tab(path)

    def open_file_in_tab(self, path):
        # 如果已经打开了，直接切换过去
        for pane in self.editor_panes:
            for i in range(pane.count()):
                editor = pane.widget(i)
                if self.tab_files.get(editor) == path:
                    pane.setCurrentIndex(i)
                    self._set_active_editor_pane(pane)
                    self.refresh_editor_breakpoint_markers(editor)
                    self.refresh_editor_execution_marker(editor)
                    return
        for dialog in list(self.editor_floating_dialogs):
            editor = getattr(dialog, "editor", None)
            if self.tab_files.get(editor) == path:
                dialog.raise_()
                dialog.activateWindow()
                self.refresh_editor_breakpoint_markers(editor)
                self.refresh_editor_execution_marker(editor)
                return

        # 检查是否为二进制文件
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
        except UnicodeDecodeError:
            try:
                with open(path, 'r', encoding='gbk', errors='ignore') as f:
                    content = f.read()
            except Exception:
                self.append_log(f"<span style='color:#e06c75'>Cannot read binary file: {path}</span><br>")
                return

        editor = CodeEditor()
        editor.set_code_font_size(self.editor_font_size)
        editor.setPlainText(content)
        editor.document().setModified(False)

        file_name = os.path.basename(path)
        ext = os.path.splitext(path)[1].lower()
        if ext in ['.c', '.h', '.cpp', '.hpp', '.cc', '.cxx', '.hh', '.hxx', '.ipp']:
            editor.highlighter = CCppHighlighter(editor.document())
        elif file_name == "CMakeLists.txt" or ext == ".cmake":
            editor.highlighter = CMakeHighlighter(editor.document())

        editor.document().modificationChanged.connect(
            lambda modified, e=editor: self.on_editor_modification_changed(e, modified)
        )
        editor.sig_breakpoint_toggled.connect(self.on_editor_breakpoint_toggled)
        editor.sig_jump_requested.connect(self.on_editor_jump_requested)
        editor.sig_navigation_requested.connect(self.on_editor_navigation_requested)
        editor.sig_zoom_requested.connect(self.zoom_editors)

        self.tab_files[editor] = path
        self.add_editor_tab(editor, file_name)
        self.refresh_editor_breakpoint_markers(editor)
        self.refresh_editor_execution_marker(editor)

    def editor_tab_title(self, editor, modified=None):
        path = self.tab_files.get(editor, "")
        base = os.path.basename(path) if path else "Untitled"
        if modified is None and hasattr(editor, "document"):
            modified = editor.document().isModified()
        return f"*{base}" if modified else base

    def on_editor_modification_changed(self, editor, modified):
        pane = self.find_editor_pane(editor)
        if pane is not None:
            index = pane.indexOf(editor)
            if index != -1:
                pane.setTabText(index, self.editor_tab_title(editor, bool(modified)))
            return
        for dialog in list(self.editor_floating_dialogs):
            if getattr(dialog, "editor", None) is editor:
                self._refresh_floating_editor_title(dialog, self.editor_tab_title(editor, bool(modified)).lstrip("*"))
                return

    def on_editor_changed(self, editor):
        self.on_editor_modification_changed(editor, editor.document().isModified())

    def close_editor_tab(self, pane, index):
        if pane not in self.editor_panes or index < 0 or index >= pane.count():
            return False
        editor = pane.widget(index)
        if editor and editor.document().isModified():
            title = self.editor_tab_title(editor, modified=False)
            reply = QMessageBox.question(
                self, 'Save Changes?', f'Save changes to {title} before closing?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
            )
            if reply == QMessageBox.StandardButton.Yes:
                if not self.save_editor(editor):
                    return False
            elif reply == QMessageBox.StandardButton.Cancel:
                return False

        if editor in self.tab_files:
            del self.tab_files[editor]
        if self.last_active_editor is editor:
            self.last_active_editor = None
        pane.removeTab(index)
        self._remove_editor_pane_if_empty(pane)
        editor.deleteLater()
        return True

    def close_tab(self, index):
        return self.close_editor_tab(self.current_editor_pane(), index)

    def save_current_file(self):
        editor = self.active_code_editor()
        if editor:
            self.save_editor(editor)

    def save_editor(self, editor):
        path = self.tab_files.get(editor)
        if not path:
            return False
        try:
            content = editor.toPlainText()
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)

            editor.document().setModified(False)
            pane = self.find_editor_pane(editor)
            if pane is not None:
                index = pane.indexOf(editor)
                if index != -1:
                    pane.setTabText(index, self.editor_tab_title(editor, modified=False))
            for dialog in list(self.editor_floating_dialogs):
                if getattr(dialog, "editor", None) is editor:
                    self._refresh_floating_editor_title(dialog, self.editor_tab_title(editor, modified=False))
            self.append_log(f"<span style='color:#98c379'>[Saved] {os.path.basename(path)}</span><br>")
            return True
        except Exception as e:
            QMessageBox.critical(self, "Save Failed", str(e))
            return False

    def save_all_modified_tabs(self):
        for editor in self.iter_open_editors():
            if editor and editor.document().isModified():
                self.save_editor(editor)

    def append_log(self, html_text):
        self.txt_log.appendHtml(html_text)

    def active_code_editor(self):
        app = QApplication.instance()
        focus_widget = app.focusWidget() if app is not None else None
        focused_editor = self._editor_from_event_object(focus_widget)
        if focused_editor in self.tab_files:
            self._remember_active_editor(focused_editor)
            return focused_editor

        if self.last_active_editor in self.tab_files:
            return self.last_active_editor

        pane = self.current_editor_pane() if hasattr(self, "editor_panes") else None
        editor = pane.currentWidget() if pane is not None else None
        if isinstance(editor, CodeEditor):
            self._remember_active_editor(editor)
            return editor
        return None

    def on_editor_tab_changed(self, _index):
        pane = self.current_editor_pane()
        editor = pane.currentWidget() if pane is not None else None
        if isinstance(editor, CodeEditor):
            self._remember_active_editor(editor)
        else:
            editor = self.active_code_editor()
        if editor:
            self._remember_active_editor(editor)
            self.refresh_editor_breakpoint_markers(editor)
            self.refresh_editor_execution_marker(editor)
        if hasattr(self, "find_bar") and self.find_bar.isVisible():
            self.update_find_results()

    def _current_search_seed(self, editor=None):
        editor = editor or self.active_code_editor()
        if not editor:
            return ""

        cursor = editor.textCursor()
        if cursor.hasSelection():
            selected = cursor.selectedText().replace(chr(8233), "\n").strip()
            if selected and "\n" not in selected and len(selected) <= 200:
                return selected

        if hasattr(editor, "word_under_cursor"):
            return editor.word_under_cursor()
        return ""

    def set_find_replace_mode(self, replace_mode):
        if not hasattr(self, "find_replace_widgets"):
            return
        for widget in self.find_replace_widgets:
            widget.setVisible(bool(replace_mode))

    def show_find_bar(self, replace_mode=False):
        editor = self.active_code_editor()
        if not editor:
            self.statusBar().showMessage("Open a source file before searching.", 2000)
            return

        self.set_find_replace_mode(replace_mode)
        seed = self._current_search_seed(editor)
        self.find_bar.setVisible(True)
        if seed:
            self.le_find.setText(seed)
        else:
            self.update_find_results()
        self.le_find.setFocus()
        self.le_find.selectAll()

    def hide_find_bar(self):
        if hasattr(self, "find_bar"):
            self.find_bar.setVisible(False)
        self._find_matches = []
        self._find_current_index = -1
        for editor in list(self.tab_files.keys()):
            if hasattr(editor, "clear_search_ranges"):
                editor.clear_search_ranges()

    def _literal_matches(self, text, query, case_sensitive=False, limit=None):
        if not text or not query:
            return []
        haystack = text if case_sensitive else text.lower()
        needle = query if case_sensitive else query.lower()
        if not needle:
            return []

        matches = []
        start = 0
        step = max(1, len(needle))
        while True:
            pos = haystack.find(needle, start)
            if pos < 0:
                break
            matches.append((pos, len(query)))
            if limit is not None and len(matches) >= limit:
                break
            start = pos + step
        return matches

    def _find_index_at_or_after_cursor(self, editor, matches):
        if not matches:
            return -1
        position = editor.textCursor().selectionStart()
        for index, (start, _length) in enumerate(matches):
            if start >= position:
                return index
        return 0

    def _sync_find_status(self):
        total = len(self._find_matches)
        if total <= 0:
            self.lbl_find_status.setText("0/0")
            enabled = False
        else:
            self.lbl_find_status.setText(f"{self._find_current_index + 1}/{total}")
            enabled = True
        for button in (
            self.btn_find_prev,
            self.btn_find_next,
            self.btn_replace_current,
            self.btn_replace_all_current,
        ):
            button.setEnabled(enabled)

    def update_find_results(self):
        if not hasattr(self, "le_find"):
            return
        editor = self.active_code_editor()
        if not editor:
            return

        query = self.le_find.text()
        matches = self._literal_matches(
            editor.toPlainText(),
            query,
            case_sensitive=self.chk_find_case.isChecked()
        )
        previous = None
        if 0 <= self._find_current_index < len(self._find_matches):
            previous = self._find_matches[self._find_current_index]

        self._find_matches = matches
        if not matches:
            self._find_current_index = -1
            if hasattr(editor, "clear_search_ranges"):
                editor.clear_search_ranges()
            self._sync_find_status()
            return

        if previous in matches:
            self._find_current_index = matches.index(previous)
        else:
            self._find_current_index = self._find_index_at_or_after_cursor(editor, matches)
        self._select_find_match(self._find_current_index, center=False)
        self._sync_find_status()

    def _select_find_match(self, index, center=False):
        editor = self.active_code_editor()
        if not editor or not (0 <= index < len(self._find_matches)):
            return False

        self._find_current_index = index
        start, length = self._find_matches[index]
        cursor = editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        if center:
            editor.centerCursor()
        else:
            editor.ensureCursorVisible()
        if hasattr(editor, "set_search_ranges"):
            editor.set_search_ranges(self._find_matches, self._find_matches[index])
        self._sync_find_status()
        return True

    def find_next_match(self):
        if not self._find_matches:
            self.update_find_results()
        if not self._find_matches:
            return
        next_index = (self._find_current_index + 1) % len(self._find_matches)
        self._select_find_match(next_index)

    def find_previous_match(self):
        if not self._find_matches:
            self.update_find_results()
        if not self._find_matches:
            return
        prev_index = (self._find_current_index - 1) % len(self._find_matches)
        self._select_find_match(prev_index)

    def replace_current_match(self):
        editor = self.active_code_editor()
        if not editor:
            return
        if not self._find_matches:
            self.update_find_results()
        if not self._find_matches or not (0 <= self._find_current_index < len(self._find_matches)):
            return

        start, length = self._find_matches[self._find_current_index]
        cursor = editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(self.le_replace.text())
        self.update_find_results()

    def replace_all_in_current_file(self):
        editor = self.active_code_editor()
        query = self.le_find.text()
        if not editor or not query:
            return
        pattern = re.compile(
            re.escape(query),
            0 if self.chk_find_case.isChecked() else re.IGNORECASE
        )
        new_text, count = pattern.subn(lambda _match: self.le_replace.text(), editor.toPlainText())
        if count <= 0:
            self.statusBar().showMessage("No matches in current file.", 1800)
            return

        cursor = editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(new_text)
        cursor.endEditBlock()
        self.statusBar().showMessage(f"Replaced {count} matches in current file.", 2500)
        self.update_find_results()

    def open_global_search(self, replace_mode=False):
        seed = self._current_search_seed()
        dialog = GlobalSearchDialog(self, replace_mode=replace_mode, query=seed)
        dialog.exec()

    def _search_skip_dir(self, dirname):
        name = dirname.lower()
        return (
            name in {
                ".git", ".hg", ".svn", ".idea", ".vs", "__pycache__",
                "build", "dist", "node_modules", ".venv", "venv", "env",
            }
            or name.startswith("cmake-build")
        )

    def _search_skip_file(self, path):
        ext = os.path.splitext(path)[1].lower()
        if ext in {
            ".elf", ".axf", ".bin", ".o", ".obj", ".a", ".lib", ".dll",
            ".exe", ".pyc", ".pyd", ".png", ".jpg", ".jpeg", ".gif",
            ".bmp", ".ico", ".zip", ".7z", ".rar", ".pdf",
        }:
            return True
        try:
            if os.path.getsize(path) > 2 * 1024 * 1024:
                return True
            with open(path, "rb") as f:
                return b"\0" in f.read(2048)
        except Exception:
            return True

    def iter_project_search_files(self):
        if not self.project_dir:
            return
        for root, dirs, files in os.walk(self.project_dir):
            dirs[:] = [name for name in dirs if not self._search_skip_dir(name)]
            for name in files:
                path = os.path.join(root, name)
                if not self._search_skip_file(path):
                    yield os.path.normpath(path)

    def find_open_editor_for_path(self, path):
        for editor, editor_path in self.tab_files.items():
            if self.source_paths_match(editor_path, path):
                return editor
        return None

    def read_project_text(self, path):
        editor = self.find_open_editor_for_path(path)
        if editor:
            return editor.toPlainText()
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except UnicodeDecodeError:
            try:
                with open(path, "r", encoding="gbk", errors="ignore") as f:
                    return f.read()
            except Exception:
                return None
        except Exception:
            return None

    def search_project_text(self, query, case_sensitive=False):
        results = []
        if not self.project_dir or not query:
            return results

        scanned = 0
        for path in self.iter_project_search_files():
            scanned += 1
            text = self.read_project_text(path)
            if text is None:
                continue
            remaining = self.search_result_limit - len(results)
            if remaining <= 0:
                break
            for start, length in self._literal_matches(text, query, case_sensitive, limit=remaining):
                line_start = text.rfind("\n", 0, start) + 1
                line_end = text.find("\n", start)
                if line_end < 0:
                    line_end = len(text)
                preview = text[line_start:line_end].strip()
                if len(preview) > 240:
                    preview = preview[:237] + "..."
                try:
                    rel_path = os.path.relpath(path, self.project_dir)
                except ValueError:
                    rel_path = path
                results.append({
                    "path": path,
                    "rel_path": rel_path,
                    "line": text.count("\n", 0, start) + 1,
                    "column": start - line_start,
                    "length": length,
                    "preview": preview,
                })
                if len(results) >= self.search_result_limit:
                    break
            if scanned % 200 == 0:
                QApplication.processEvents()
        return results

    def select_text_location(self, editor, line_num, column=0, length=0, center=True):
        if not isinstance(editor, QPlainTextEdit):
            return False
        block = editor.document().findBlockByLineNumber(int(line_num) - 1)
        if not block.isValid():
            return False
        start = block.position() + max(0, int(column or 0))
        cursor = editor.textCursor()
        cursor.setPosition(start)
        if length and length > 0:
            cursor.setPosition(start + int(length), QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        if center:
            editor.centerCursor()
        else:
            editor.ensureCursorVisible()
        return True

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
        candidates = []
        if os.path.isabs(raw):
            candidates.append(raw)
        if self.project_dir:
            candidates.append(os.path.normpath(os.path.join(self.project_dir, raw)))
            candidates.append(os.path.normpath(os.path.join(self.project_dir, os.path.basename(raw))))

        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                return candidate

        if self.project_dir:
            basename = os.path.basename(raw)
            for candidate in glob.glob(os.path.join(self.project_dir, "**", basename), recursive=True):
                if self.source_paths_match(candidate, raw):
                    return os.path.normpath(candidate)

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

        self.open_file_in_tab(abs_path)
        editor = self.find_open_editor_for_path(abs_path) or self.active_code_editor()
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

    # ----------------- 编译与烧录流程 -----------------
    def start_build(self):
        if not self.project_dir: return

        self.save_all_modified_tabs()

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
        self.build_worker.start()

    def on_build_finished(self, success):
        self.build_worker = None
        if not self.flash_pending:
            self.btn_build.setEnabled(True)
            self.btn_flash.setEnabled(True)

        if success:
            self.append_log("<br><span style='color: #98c379; font-weight: bold;'>✓ Build completed successfully.</span><br>")
            # 自动加载 ELF 符号表
            elf_file = self.get_latest_elf()
            if elf_file:
                self.load_elf_symbols(elf_file)
                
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
        self.flash_worker.start()

    def on_flash_finished(self, success):
        self.flash_worker = None
        self.btn_build.setEnabled(True)
        self.btn_flash.setEnabled(True)
        if success:
            self.append_log("<br><span style='color: #98c379; font-weight: bold;'>✓ Flash completed successfully.</span><br>")
        else:
            self.append_log("<br><span style='color: #e06c75; font-weight: bold;'>✗ Flash failed.</span><br>")

    # ----------------- ELF 解析 -----------------
    def load_elf_symbols(self, elf_path):
        try:
            self.current_firmware_path = elf_path
            self.lbl_title.setText(f" Embedded Tool - {os.path.basename(elf_path)}")
            
            # 使用高性能 ElfParser 解析 DWARF 行号索引和符号表
            self.elf_parser = ElfParser(elf_path)
            self.all_symbols = self.elf_parser.parse()
            self.symbol_lookup = {s.name: s for s in self.all_symbols}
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

    def filter_symbols(self, txt):
        if not hasattr(self, 'all_symbols'): return
        txt = txt.lower()
        res = [s for s in self.all_symbols if txt in s.name.lower()][:500]
        self.tbl_syms.setRowCount(0)
        self.tbl_syms.setRowCount(len(res))
        for r, s in enumerate(res):
            i = QTableWidgetItem(s.name)
            i.setData(Qt.ItemDataRole.UserRole, s)
            self.tbl_syms.setItem(r, 0, i)
            self.tbl_syms.setItem(r, 1, QTableWidgetItem(s.type_name))
            self.tbl_syms.setItem(r, 2, QTableWidgetItem(f"0x{s.addr:X}"))

    def add_watch_from_table(self, idx):
        sym = self.tbl_syms.item(idx.row(), 0).data(Qt.ItemDataRole.UserRole)
        self.tree_watch.add_symbol(sym)
        self.sync_engine_targets()

    # ----------------- 调试控制命令 -----------------
    def select_target(self):
        if self.cb_backend.currentText() == "PyOCD":
            if self._select_pyocd_target():
                return
        text, ok = QInputDialog.getText(
            self, "Target Chip Selection",
            "Enter Chip Type (e.g. stm32g431):\nLeave empty for auto/default.",
            text=self.target_type
        )
        if ok:
            self._set_target_type(text)

    def toggle_monitor(self):
        self.btn_monitor.setEnabled(False)
        QTimer.singleShot(100, lambda: self.btn_monitor.setEnabled(True) if hasattr(self, 'btn_monitor') else None)

        if self.engine and self.engine.isRunning():
            self.engine.stop_engine()

            if self.scope_process:
                if self.scope_process.is_alive():
                    self.scope_process.terminate()
                    self.scope_process.join(0.5)
                self.scope_process = None
                self._invalidate_scope_session()
                self._drain_queue(self.scope_data_queue)
                self._drain_queue(self.scope_cmd_queue)

            try: self.engine.sig_data.disconnect()
            except: pass
            try: self.engine.sig_status.disconnect()
            except: pass
            try: self.engine.sig_error.disconnect()
            except: pass
            try: self.engine.sig_regs_and_stack.disconnect()
            except: pass
            try: self.engine.sig_svd_registers.disconnect()
            except: pass
            try: self.engine.sig_breakpoint_hit.disconnect()
            except: pass

            self._zombie_engines.append(self.engine)
            zombie_ref = self.engine
            zombie_ref.finished.connect(lambda: self._cleanup_zombie(zombie_ref))
            self.engine = None

            self._set_monitor_button_running(False)
            self.set_debug_controls_enabled(False)
            self.apply_theme()
            self.tree_watch.update_status("Stopped")
            self.clear_execution_location()

            # 清空寄存器表和栈
            self.tbl_regs.setRowCount(0)
            self.tbl_stack.setRowCount(0)
            if hasattr(self, "svd_panel"):
                self.svd_panel.clear_values()
                self.svd_panel.set_running_state(True)
        else:
            config = self.get_backend_config()
            
            # 检测 OpenOCD 的配置文件是否已选
            if config["backend"] == "openocd" and (not config["cfg_file"] or not os.path.exists(config["cfg_file"])):
                QMessageBox.warning(self, "Warning", "Please select a valid OpenOCD .cfg file first!")
                return

            self._reset_scope_ipc()
            self.engine = MonitorEngine(self.scope_data_queue, config)
            self.engine.sig_status.connect(self.on_monitor_status)
            self.engine.sig_data.connect(self.tree_watch.update_data)
            self.engine.sig_error.connect(self.on_monitor_error)
            self.engine.sig_regs_and_stack.connect(self.on_regs_and_stack_received)
            self.engine.sig_svd_registers.connect(self.on_svd_registers_received)
            self.engine.sig_breakpoint_hit.connect(self.on_breakpoint_hit)

            self.engine.start()
            self.sync_svd_plan()
            self.sync_engine_targets()
            if hasattr(self, "svd_panel"):
                self.svd_panel.set_running_state(True)

            # 同步 breakpoints
            for bp in self.iter_breakpoints():
                self.engine.set_breakpoint(bp)

            self._set_monitor_button_running(True)
            self.set_debug_controls_enabled(True)
            self.apply_theme()

    def _cleanup_zombie(self, ref):
        if ref in self._zombie_engines: self._zombie_engines.remove(ref)
        ref.deleteLater()

    def on_monitor_error(self, error_msg):
        if self.engine and self.engine.isRunning(): self.toggle_monitor()
        QMessageBox.critical(self, "Connection Error", error_msg)
        self.set_debug_controls_enabled(False)

    def on_monitor_status(self, message):
        text = str(message or "")
        self.statusBar().showMessage(text)
        if self._status_indicates_target_running(text):
            self.mark_target_running()
        if self.cb_backend.currentText() != "PyOCD":
            return
        if "target=" not in text:
            return
        target_name = text.split("target=", 1)[1].strip()
        if not target_name or target_name == self.target_type:
            return
        if target_name.lower() == "cortex_m" and self.target_type:
            return
        self._set_target_type(target_name, save=True, announce=False)

    def _status_indicates_target_running(self, text):
        normalized = str(text or "").strip().lower()
        if not normalized:
            return False
        return (
            normalized == "running"
            or normalized == "resumed"
            or normalized == "reset target"
            or " running to " in normalized
            or normalized.startswith("breakpoint skipped:")
            or normalized.endswith("target is running")
        )

    def ensure_debug_engine(self):
        if self.engine and self.engine.isRunning():
            return True
        QMessageBox.warning(self, "Warning", "Monitor must be running to control CPU state!")
        return False

    def set_debug_controls_enabled(self, enabled):
        for btn in (
            getattr(self, "btn_continue", None),
            getattr(self, "btn_halt", None),
            getattr(self, "btn_step_over", None),
            getattr(self, "btn_step_into", None),
            getattr(self, "btn_step_out", None),
            getattr(self, "btn_reset", None),
        ):
            if btn is not None:
                btn.setEnabled(bool(enabled))

    def continue_run(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Continue"):
            return
        self.mark_target_running()
        self.engine.continue_run()
        self.statusBar().showMessage("Sent Continue Command")

    def halt_target(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Halt"):
            return
        if hasattr(self, "svd_panel"):
            self.svd_panel.set_running_state(True)
        self.engine.halt_target()
        self.statusBar().showMessage("Sent Halt Command")

    def step_into(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Step Into"):
            return
        self.mark_target_running()
        self.engine.step_into()
        self.statusBar().showMessage("Sent Step Into Command")

    def step_over(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Step Over"):
            return
        self.mark_target_running()
        self.engine.step_over()
        self.statusBar().showMessage("Sent Step Over Command")

    def step_out(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Step Out"):
            return
        self.mark_target_running()
        self.engine.step_out()
        self.statusBar().showMessage("Sent Step Out Command")

    def toggle_halt(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Toggle Halt"):
            return
        self.mark_target_running()
        self.engine.toggle_halt()
        QTimer.singleShot(200, self.request_regs_and_stack)

    def on_reset_click(self):
        if self.engine and self.engine.isRunning():
            self.mark_target_running()
            self.engine.trigger_reset()
            self.statusBar().showMessage("Sent Reset Command")
            QTimer.singleShot(200, self.request_regs_and_stack)
            # 延时更新寄存器
            QTimer.singleShot(200, self.request_regs_and_stack)
        else:
            QMessageBox.warning(self, "Warning", "Monitor must be running to reset target CPU!")

    def sync_engine_targets(self):
        if self.engine and self.engine.isRunning():
            self.engine.update_targets(self.tree_watch.get_watch_symbols())

    def sync_svd_plan(self):
        if self.engine and self.engine.isRunning() and hasattr(self, "svd_panel"):
            self.engine.update_svd_plan(self.svd_panel.build_refresh_plan())

    def select_svd_file(self):
        start_dir = self.project_dir or os.path.dirname(self.svd_file_path) or self.global_cfg_dir
        f, _ = QFileDialog.getOpenFileName(
            self,
            "Select SVD File",
            start_dir,
            "SVD Files (*.svd);;XML Files (*.xml);;All Files (*)"
        )
        if f:
            self.load_svd_file(f, save=True, announce=True)

    def reload_svd_file(self):
        if self.svd_file_path:
            self.load_svd_file(self.svd_file_path, save=False, announce=False)
        else:
            self.select_svd_file()

    def load_svd_file(self, path, save=True, announce=True, quiet=False):
        path = os.path.normpath(str(path or "").strip())
        if not path:
            return False
        if not os.path.exists(path):
            if not quiet:
                QMessageBox.warning(self, "SVD Load Error", f"SVD file not found:\n{path}")
            if hasattr(self, "svd_panel"):
                self.svd_panel.set_empty_state("Select an SVD file to populate the register tree.")
            return False

        try:
            parser = SvdParser()
            device = parser.parse_file(path)
        except Exception as e:
            if not quiet:
                QMessageBox.warning(self, "SVD Load Error", f"Failed to parse SVD:\n{e}")
            return False

        self.svd_parser = parser
        self.svd_file_path = path
        if hasattr(self, "svd_panel"):
            self.svd_panel.set_device(device, path)
            if self.engine and self.engine.isRunning():
                self.svd_panel.set_running_state(True)
        self.sync_svd_plan()
        if save:
            self.save_project_settings()
        if announce:
            self.statusBar().showMessage(f"Loaded SVD: {os.path.basename(path)}", 4000)
        return True

    def request_svd_registers(self):
        if self.engine and self.engine.isRunning():
            self.sync_svd_plan()
            self.engine.read_svd_registers()
        elif hasattr(self, "svd_panel"):
            self.svd_panel.clear_values()

    def on_svd_registers_received(self, payload):
        if not hasattr(self, "svd_panel"):
            return
        values, halted, message = {}, False, ""
        if isinstance(payload, tuple):
            if len(payload) >= 3:
                values, halted, message = payload[0], payload[1], payload[2]
            elif len(payload) == 2:
                values, halted = payload
            elif len(payload) == 1:
                values = payload[0]
                halted = True
        elif isinstance(payload, dict):
            values = payload
            halted = True
        self.svd_panel.apply_refresh_result(values or {}, bool(halted), str(message or ""))

    # ----------------- 示波器桥接 -----------------
    def open_scope(self):
        if not self.engine or not self.engine.isRunning():
            QMessageBox.warning(self, "Warning", "Please start Monitor first!")
            return

        if self.scope_process:
            if self.scope_process.is_alive():
                return
            self.scope_process.join(0.2)
            self.scope_process = None

        session_id = self._next_scope_session_id()
        self._drain_queue(self.scope_data_queue)
        self._drain_queue(self.scope_cmd_queue)

        from ui.scope_window import run_scope_app
        self.scope_process = multiprocessing.Process(
            target=run_scope_app,
            args=(self.scope_data_queue, self.scope_cmd_queue, self.is_dark_mode, session_id)
        )
        self.scope_process.start()
        self.scope_data_queue.put(('RESET', int(session_id), None))
        self._push_scope_symbols(session_id)
        self.engine.update_scope_targets(self.scope_symbols)
        self.engine.set_scope_freq(self.current_scope_freq)
        QTimer.singleShot(150, lambda sid=session_id: self._sync_scope_window(sid))

    def poll_scope_cmds(self):
        while True:
            try:
                msg = self.scope_cmd_queue.get_nowait()
                cmd, session_id, payload = self._scope_message_parts(msg)
                if cmd is None:
                    continue
                if not self._scope_session_matches(session_id):
                    continue
                if cmd == 'SET_FREQ':
                    self.current_scope_freq = payload
                    if self.engine:
                        self.engine.set_scope_freq(payload)
                elif cmd == 'REMOVE_SYMBOL':
                    self.remove_scope_symbol(payload)
                elif cmd == 'CLEAR_SYMBOLS':
                    self.clear_scope_symbols()
                elif cmd == 'CLOSED':
                    self.on_scope_closed(session_id)
            except Empty:
                break
            except:
                break

    def on_scope_closed(self, session_id=None):
        if session_id is not None and not self._scope_session_matches(session_id):
            return
        self._invalidate_scope_session()
        if self.engine and self.engine.isRunning():
            self.engine.update_scope_targets([])
        if self.scope_process:
            self.scope_process.join(0.5)
            if self.scope_process.is_alive():
                self.scope_process.terminate()
                self.scope_process.join(0.5)
            self.scope_process = None
        self._drain_queue(self.scope_data_queue)

    def add_to_scope_from_tree(self, payload):
        abs_addr, node_info = payload
        sym = SymbolInfo(name=node_info.name, addr=abs_addr, size=node_info.size, type_name=node_info.type_name)

        test_list = [(s.addr, s.size) for s in self.scope_symbols] + [(sym.addr, sym.size)]

        if not check_bandwidth_feasibility(test_list, self.current_scope_freq):
            QMessageBox.warning(
                self, "Bandwidth Limit Exceeded",
                "Adding this variable exceeds the 6Mbps USB physical bandwidth limit at the current frequency.\n\n"
                "Tip: Try reducing the sampling rate or removing other variables."
            )
            return

        if not self.scope_process or not self.scope_process.is_alive():
            self.open_scope()

        if any(s.addr == sym.addr for s in self.scope_symbols):
            return

        self.scope_symbols.append(sym)
        self._push_scope_symbols()

        if self.engine and self.engine.isRunning():
            self.engine.update_scope_targets(self.scope_symbols)

        self.statusBar().showMessage(f"Added '{sym.name}' to Scope", 3000)

    def remove_scope_symbol(self, addr):
        try:
            clean_addr = int(addr)
        except (TypeError, ValueError):
            return

        before = len(self.scope_symbols)
        self.scope_symbols = [s for s in self.scope_symbols if s.addr != clean_addr]
        if len(self.scope_symbols) == before:
            return

        self._push_scope_symbols()
        if self.engine and self.engine.isRunning():
            active = self.scope_symbols if self.scope_process and self.scope_process.is_alive() else []
            self.engine.update_scope_targets(active)
        self.statusBar().showMessage(f"Removed scope variable at 0x{clean_addr:X}", 3000)

    def clear_scope_symbols(self):
        if not self.scope_symbols:
            return
        self.scope_symbols.clear()
        self._push_scope_symbols()
        if self.engine and self.engine.isRunning():
            self.engine.update_scope_targets([])
        self.statusBar().showMessage("Cleared scope variables", 3000)

    def _push_scope_symbols(self, session_id=None):
        if session_id is None:
            session_id = self.scope_session_id
        sym_dict = {
            s.addr: {
                'name': s.name,
                'size': s.size,
                'type_name': getattr(s, 'type_name', '')
            }
            for s in self.scope_symbols
        }
        self.scope_data_queue.put(('SYMBOLS', int(session_id), sym_dict))

    def on_memory_write(self, addr, data):
        if self.engine and self.engine.isRunning():
            self.engine.enqueue_write(addr, data)
        else:
            QMessageBox.warning(self, "Warning", "Monitor must be running to modify memory!")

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

    # ==========================================
    # 核心新特性：回溯机制 (Stack Backtrace)
    # ==========================================
    def request_regs_and_stack(self):
        if self.engine and self.engine.isRunning():
            self.engine.read_regs_and_stack()
        else:
            self.tbl_stack.setRowCount(0)
            self.tbl_regs.setRowCount(0)

    def on_regs_and_stack_received(self, regs, stack_bytes):
        self.tbl_regs.setRowCount(0)
        self.tbl_stack.setRowCount(0)
        
        if not regs:
            # CPU is running, we cannot trace
            self.clear_execution_location()
            self.tbl_regs.setRowCount(1)
            self.tbl_regs.setItem(0, 0, QTableWidgetItem("CPU RUNNING"))
            self.tbl_regs.setItem(0, 1, QTableWidgetItem("-"))
            self.tbl_regs.setItem(0, 2, QTableWidgetItem("-"))
            return

        if self.elf_parser:
            pc = int(regs.get("pc", 0)) & ~1
            file_path, line_num = self.elf_parser.get_line_by_pc(pc)
            if file_path and line_num:
                self.set_execution_location(file_path, line_num, follow=True)

        # 1. 刷新内核寄存器栏目
        self.tbl_regs.setRowCount(len(regs))
        for r_idx, name in enumerate(sorted(regs.keys())):
            val = regs[name]
            self.tbl_regs.setItem(r_idx, 0, QTableWidgetItem(name.upper()))
            self.tbl_regs.setItem(r_idx, 1, QTableWidgetItem(f"0x{val:08X}"))
            self.tbl_regs.setItem(r_idx, 2, QTableWidgetItem(str(val)))

        # 2. 调用核心算法解构 PC 栈关系
        frames = self.walk_stack(regs, stack_bytes)
        self.tbl_stack.setRowCount(len(frames))
        for f_idx, frame in enumerate(frames):
            self.tbl_stack.setItem(f_idx, 0, QTableWidgetItem(f"#{frame['num']}"))
            self.tbl_stack.setItem(f_idx, 1, QTableWidgetItem(frame['func']))
            self.tbl_stack.setItem(f_idx, 2, QTableWidgetItem(os.path.basename(frame['file'])))
            self.tbl_stack.setItem(f_idx, 3, QTableWidgetItem(str(frame['line']) if frame['line'] else "-"))
            self.tbl_stack.setItem(f_idx, 4, QTableWidgetItem(f"0x{frame['pc']:08X}"))
            
            # 将源路径和行号数据写入整行元组用于双击跳转
            for col in range(5):
                item = self.tbl_stack.item(f_idx, col)
                if item:
                    item.setData(Qt.ItemDataRole.UserRole, (frame['file'], frame['line']))

        # 自动切换到 Call Stack 选项卡
        self.show_debug_tool_window()
        self.activate_debug_widget(self.tbl_stack.parentWidget().parentWidget())

    def walk_stack(self, regs, stack_bytes):
        frames = []
        pc = regs.get("pc", 0)
        sp = regs.get("sp", 0)
        lr = regs.get("lr", 0)
        r7 = regs.get("r7", 0)

        # 默认当前停滞的 PC 为 Frame 0
        frames.append(pc)
        
        # 默认当前的 Link Register (即返回地址) 为 Frame 1
        if lr > 0 and (lr & ~1) != (pc & ~1):
            frames.append(lr)

        # 1. 尝试以 R7 Frame Pointer 进行链表迭代回溯 (前提是 RAM 指针有效)
        fp_walk_success = False
        if len(stack_bytes) >= 8 and sp > 0:
            curr_fp = r7
            for _ in range(15):
                # 计算在 512 字节栈缓冲的偏移
                offset = curr_fp - sp
                if 0 <= offset <= len(stack_bytes) - 8:
                    next_fp = int.from_bytes(stack_bytes[offset:offset+4], 'little')
                    next_pc = int.from_bytes(stack_bytes[offset+4:offset+8], 'little')
                    
                    # 验证栈指针增长的单调性以防死循环或打穿 RAM 边界
                    if next_fp > curr_fp and next_fp > 0x10000000 and next_pc > 0x08000000:
                        frames.append(next_pc)
                        curr_fp = next_fp
                        fp_walk_success = True
                    else:
                        break
                else:
                    break

        # 2. 如果 R7 回溯失败（由于 GCC `-fomit-frame-pointer` 优化导致 r7 被挪用作通用寄存器），
        # 启用启发式物理栈扫描 (Stack Scanning Heuristics)
        if not fp_walk_success and len(stack_bytes) >= 4 and sp > 0:
            # 扫描 SP 往上 512 字节范围内所有满足 Flash 地址范围且在 ELF 函数段内的字
            for i in range(0, len(stack_bytes) - 4, 4):
                val = int.from_bytes(stack_bytes[i:i+4], 'little')
                val_clean = val & ~1 # 清理 Thumb LSB
                
                if self.elf_parser:
                    func_name = self.elf_parser.get_function_by_pc(val_clean)
                    if func_name and val_clean not in frames:
                        # 确保不与已获取的 pc 或 lr 重复
                        frames.append(val)

        # 3. 关联映射 ELF DWARF 蓝图符号信息
        resolved = []
        for idx, f_pc in enumerate(frames):
            f_pc_clean = f_pc & ~1
            func_name = "unknown"
            file_name = "unknown"
            line_num = 0
            
            if self.elf_parser:
                func_name = self.elf_parser.get_function_by_pc(f_pc_clean) or f"0x{f_pc_clean:08X}"
                file_name, line_num = self.elf_parser.get_line_by_pc(f_pc_clean)
                if not file_name:
                    file_name = "unknown"
            
            resolved.append({
                'num': idx,
                'pc': f_pc_clean,
                'func': func_name,
                'file': file_name,
                'line': line_num
            })
        return resolved

    def on_stack_frame_double_clicked(self, idx):
        item = self.tbl_stack.item(idx.row(), idx.column())
        if not item: return
        
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data: return
        
        file_path, line_num = data
        if not file_path or file_path == "unknown": return
        self.open_source_location(file_path, line_num)

    # ----------------- 配置与主题 -----------------
    def load_settings(self):
        s = QSettings("MyDebugger", "Config")
        t = s.value("target_type")
        self._set_target_type(t, save=False)
        try:
            self.set_editor_font_size(int(s.value("editor_font_size", self.editor_font_size)), save=False)
        except (TypeError, ValueError):
            self.set_editor_font_size(10, save=False)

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
        if self.scope_process and self.scope_process.is_alive():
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
            self.flash_worker.terminate()
            self.flash_worker.wait(1000)
            
        if self.build_worker and self.build_worker.isRunning():
            self.build_worker.terminate()
            self.build_worker.wait(1000)

        if hasattr(self, "terminal_panel"):
            self.terminal_panel.stop_shell()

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
