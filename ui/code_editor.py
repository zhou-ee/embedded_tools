import re

from PyQt6.QtCore import QPoint, QPointF, QRect, QRegularExpression, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QFontDatabase, QPainter, QPolygonF, QSyntaxHighlighter,
    QTextCharFormat, QTextCursor, QTextFormat,
)
from PyQt6.QtWidgets import QApplication, QFrame, QPlainTextEdit, QTextEdit, QWidget


def create_code_font(point_size=10):
    preferred_families = ["JetBrains Mono", "Cascadia Mono", "Consolas", "Courier New"]
    available_families = set(QFontDatabase.families())
    family = next((name for name in preferred_families if name in available_families), "monospace")
    font = QFont(family, point_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    font.setPointSize(int(point_size))
    return font


# ----------------- C/C++ 语法高亮类 -----------------
class CCppHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.commentStartExpression = QRegularExpression(r"/\*")
        self.commentEndExpression = QRegularExpression(r"\*/")
        self.highlightingRules = []
        self.semantic_tokens = {}
        self.semantic_token_formats = {}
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
                "variable": "#e06c75",
                "macro": "#d19a66",
                "namespace": "#56b6c2",
                "number": "#d19a66",
                "string": "#98c379",
                "comment": "#5c6370",
            }
        return {
            "keyword": "#a626a4",
            "type": "#986801",
            "preprocessor": "#c18401",
            "function": "#4078f2",
            "variable": "#e45649",
            "macro": "#986801",
            "namespace": "#0184bc",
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
        self.semantic_token_formats = {
            "namespace": self._make_format(colors["namespace"]),
            "type": self._make_format(colors["type"]),
            "class": self._make_format(colors["type"]),
            "enum": self._make_format(colors["type"]),
            "struct": self._make_format(colors["type"]),
            "typeParameter": self._make_format(colors["type"]),
            "parameter": self._make_format(colors["variable"]),
            "variable": self._make_format(colors["variable"]),
            "property": self._make_format(colors["variable"]),
            "enumMember": self._make_format(colors["variable"]),
            "function": self._make_format(colors["function"]),
            "method": self._make_format(colors["function"]),
            "macro": self._make_format(colors["macro"]),
        }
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

        self._apply_semantic_tokens(text)

    def set_semantic_tokens(self, tokens):
        by_line = {}
        for token in tokens or []:
            try:
                line = int(token.get("line", -1))
                start = int(token.get("start", -1))
                length = int(token.get("length", 0))
            except (TypeError, ValueError):
                continue
            if line < 0 or start < 0 or length <= 0:
                continue
            by_line.setdefault(line, []).append({
                "start": start,
                "length": length,
                "type": str(token.get("type", "")),
            })
        self.semantic_tokens = by_line
        self.rehighlight()

    def clear_semantic_tokens(self):
        self.semantic_tokens = {}
        self.rehighlight()

    def _apply_semantic_tokens(self, text):
        if not self.semantic_tokens:
            return
        line = self.currentBlock().blockNumber()
        tokens = self.semantic_tokens.get(line)
        if not tokens:
            return
        text_len = len(text)
        for token in tokens:
            fmt = self.semantic_token_formats.get(token.get("type"))
            if fmt is None:
                continue
            start = int(token.get("start", 0))
            length = int(token.get("length", 0))
            if 0 <= start < text_len and length > 0:
                self.setFormat(start, min(length, text_len - start), fmt)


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
        self.diagnostic_ranges = []
        self._jump_hover_range = None
        self._last_jump_document_position = None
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

    def set_diagnostic_ranges(self, ranges):
        self.diagnostic_ranges = [
            {
                "start": int(item.get("start", 0)),
                "length": max(1, int(item.get("length", 1))),
                "severity": int(item.get("severity", 3) or 3),
                "message": str(item.get("message", "") or ""),
            }
            for item in (ranges or [])
        ]
        self.highlight_current_line()

    def clear_diagnostics(self):
        self.set_diagnostic_ranges([])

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
                "diagnostic_error": QColor("#e06c75"),
                "diagnostic_warning": QColor("#d19a66"),
                "diagnostic_info": QColor("#56b6c2"),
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
            "diagnostic_error": QColor("#e45649"),
            "diagnostic_warning": QColor("#c18401"),
            "diagnostic_info": QColor("#0184bc"),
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
            pos = event.position().toPoint()
            cursor, word = self.jump_word_at_position(pos)
            if word:
                self._last_jump_document_position = self._stable_jump_position(cursor)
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
            cursor = self.textCursor()
            cursor.select(QTextCursor.SelectionType.WordUnderCursor)
            word = cursor.selectedText().strip()
            if word:
                self._last_jump_document_position = self._stable_jump_position(cursor)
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

    def _stable_jump_position(self, cursor):
        if cursor is None or not cursor.hasSelection():
            return self.textCursor().position()
        start = cursor.selectionStart()
        length = cursor.selectionEnd() - start
        if length <= 0:
            return start
        return start + min(max(1, length // 2), length - 1)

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

        document_limit = max(0, self.document().characterCount() - 1)
        for diagnostic in self.diagnostic_ranges[:1000]:
            start = max(0, min(int(diagnostic.get("start", 0)), document_limit))
            length = max(1, int(diagnostic.get("length", 1)))
            severity = int(diagnostic.get("severity", 3) or 3)
            selection = QTextEdit.ExtraSelection()
            if severity == 1:
                underline = colors["diagnostic_error"]
            elif severity == 2:
                underline = colors["diagnostic_warning"]
            else:
                underline = colors["diagnostic_info"]
            selection.format.setUnderlineColor(underline)
            selection.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            cursor = self.textCursor()
            cursor.setPosition(start)
            cursor.setPosition(min(start + length, document_limit), QTextCursor.MoveMode.KeepAnchor)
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
