import re

from PyQt6.QtCore import QPoint, QPointF, QRect, QRegularExpression, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetrics, QFontMetricsF, QKeySequence, QPainter, QPolygonF, QSyntaxHighlighter,
    QTextCharFormat, QTextCursor, QTextFormat, QTextLayout, QTextOption,
)
from PyQt6.QtWidgets import (
    QApplication, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
    QPlainTextEdit, QTextEdit, QVBoxLayout, QWidget
)


def create_code_font(point_size=10):
    preferred_families = ["JetBrains Mono", "Cascadia Mono", "Consolas", "Courier New"]
    available_families = set(QFontDatabase.families())
    fallback = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    family = next((name for name in preferred_families if name in available_families), fallback.family())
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


class DiagnosticTooltipPopup(QFrame):
    def __init__(self, owner=None):
        flags = (
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        super().__init__(owner, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setObjectName("DiagnosticTooltipPopup")

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._max_text_width = 700
        self._preview_lines = 2
        self._last_has_elided = False

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 120))
        self.setGraphicsEffect(shadow)

    def _clear_layout(self):
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _style_for_theme(self, is_dark):
        if is_dark:
            return {
                "frame": "background:#2f3542; border:1px solid #464f5f; border-radius:8px;",
                "message_bg": "background:#2f3542; border-top-left-radius:8px; border-top-right-radius:8px;",
                "message_solo_bg": "background:#2f3542; border-radius:8px;",
                "action_bg": "background:#272d38; border-top:1px solid #3c4452; border-bottom-left-radius:8px; border-bottom-right-radius:8px;",
                "text": "#d9dfeb",
                "title": "#c5ccd8",
                "muted": "#929dad",
                "link": "#74a8ff",
                "error": "#ff6b6b",
                "warning": "#f2b86d",
                "info": "#66c7d8",
            }
        return {
            "frame": "background:#ffffff; border:1px solid #c7ced8; border-radius:8px;",
            "message_bg": "background:#ffffff; border-top-left-radius:8px; border-top-right-radius:8px;",
            "message_solo_bg": "background:#ffffff; border-radius:8px;",
            "action_bg": "background:#f3f6fa; border-top:1px solid #d8dee8; border-bottom-left-radius:8px; border-bottom-right-radius:8px;",
            "text": "#2f3540",
            "title": "#4b5563",
            "muted": "#6b7280",
            "link": "#2563eb",
            "error": "#dc2626",
            "warning": "#b45309",
            "info": "#0284c7",
        }

    def _severity_color(self, severity, palette):
        severity = int(severity or 3)
        if severity == 1:
            return palette["error"]
        if severity == 2:
            return palette["warning"]
        return palette["info"]

    def _tooltip_font(self, point_size, bold=False):
        app = QApplication.instance()
        font = QFont(app.font() if app is not None else self.font())
        font.setPointSize(int(point_size))
        font.setBold(bool(bold))
        return font

    def _normalize_tooltip_text(self, text):
        return re.sub(r"\s+", " ", str(text or "").strip())

    def _wrapped_ranges(self, text, font, max_width, max_lines=None):
        if not text:
            return []
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout = QTextLayout(text, font)
        layout.setTextOption(option)
        ranges = []
        layout.beginLayout()
        try:
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(max_width)
                ranges.append((line.textStart(), line.textLength()))
                if max_lines is not None and len(ranges) >= max_lines:
                    break
        finally:
            layout.endLayout()
        return ranges

    def _elide_text_to_lines(self, text, font, max_lines):
        text = self._normalize_tooltip_text(text)
        if not text:
            return "", False
        max_lines = max(1, int(max_lines))
        ranges = self._wrapped_ranges(text, font, self._max_text_width, max_lines + 1)
        if len(ranges) <= max_lines:
            return "\n".join(
                text[start:start + length].strip()
                for start, length in ranges
                if text[start:start + length].strip()
            ), False

        metrics = QFontMetrics(font)
        lines = [
            text[start:start + length].strip()
            for start, length in ranges[:max_lines - 1]
        ]
        last_start = ranges[max_lines - 1][0]
        remainder = text[last_start:].strip()
        lines.append(metrics.elidedText(remainder, Qt.TextElideMode.ElideRight, self._max_text_width))
        return "\n".join(line for line in lines if line), True

    def _diagnostic_title(self, diagnostic):
        code = str(diagnostic.get("code", "") or "").strip()
        source = str(diagnostic.get("source", "") or "").strip()
        if source and code:
            return f"{source}: {code}"
        if source:
            return source
        if code:
            return code
        severity = int(diagnostic.get("severity", 3) or 3)
        if severity == 1:
            return "Error"
        if severity == 2:
            return "Warning"
        return "Inspection"

    def set_diagnostics(self, diagnostics, is_dark=True, expanded=False):
        self._clear_layout()
        self._last_has_elided = False
        palette = self._style_for_theme(is_dark)
        text_font = self._tooltip_font(9)
        title_font = self._tooltip_font(8, bold=True)
        action_font = self._tooltip_font(9)
        shortcut_font = self._tooltip_font(8)
        self.setStyleSheet(
            f"""
            QFrame#DiagnosticTooltipPopup {{{palette['frame']}}}
            QWidget#DiagnosticTooltipMessage {{{palette['message_bg']}}}
            QWidget#DiagnosticTooltipActions {{{palette['action_bg']}}}
            QLabel#DiagnosticTooltipTitle {{
                color: {palette['title']};
                padding-bottom: 1px;
            }}
            QLabel#DiagnosticTooltipText {{
                color: {palette['text']};
            }}
            QLabel#DiagnosticTooltipAction {{
                color: {palette['link']};
                padding-right: 10px;
            }}
            QLabel#DiagnosticTooltipShortcut {{
                color: {palette['muted']};
                padding-right: 18px;
            }}
            """
        )

        compact_limit = 2
        expanded_limit = 8
        all_diagnostics = list(diagnostics or [])
        visible_diagnostics = all_diagnostics[:expanded_limit if expanded else compact_limit]
        if not visible_diagnostics:
            self.hide()
            return

        message_box = QWidget(self)
        message_box.setObjectName("DiagnosticTooltipMessage")
        message_layout = QHBoxLayout(message_box)
        message_layout.setContentsMargins(12, 9, 12, 8)
        message_layout.setSpacing(0)

        message_column = QVBoxLayout()
        message_column.setContentsMargins(0, 0, 0, 0)
        message_column.setSpacing(7 if expanded else 5)
        for diagnostic in visible_diagnostics:
            message = str(diagnostic.get("message", "") or "").strip()
            title_text = self._diagnostic_title(diagnostic)
            display_source = message or title_text
            if not display_source:
                continue
            if expanded:
                display_text = self._normalize_tooltip_text(message or title_text)
                was_elided = False
            else:
                display_text, was_elided = self._elide_text_to_lines(
                    display_source,
                    text_font,
                    self._preview_lines,
                )
            self._last_has_elided = self._last_has_elided or was_elided

            row = QWidget(message_box)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(7)

            marker = QLabel("!")
            marker.setFixedSize(14, 14)
            marker.setAlignment(Qt.AlignmentFlag.AlignCenter)
            marker_color = self._severity_color(diagnostic.get('severity', 3), palette)
            marker.setStyleSheet(
                f"color:{marker_color}; border:1px solid {marker_color}; "
                "font-size:10px; font-weight:700; border-radius:7px;"
            )
            row_layout.addWidget(marker, 0, Qt.AlignmentFlag.AlignTop)

            text_column = QVBoxLayout()
            text_column.setContentsMargins(0, 0, 0, 0)
            text_column.setSpacing(2)

            if expanded:
                title = QLabel(title_text)
                title.setObjectName("DiagnosticTooltipTitle")
                title.setFont(title_font)
                title.setWordWrap(True)
                title.setMaximumWidth(self._max_text_width)
                title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                text_column.addWidget(title)

            label = QLabel(display_text)
            label.setObjectName("DiagnosticTooltipText")
            label.setFont(text_font)
            label.setWordWrap(bool(expanded))
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setMaximumWidth(self._max_text_width)
            text_column.addWidget(label)

            row_layout.addLayout(text_column, 1)
            message_column.addWidget(row)

        message_layout.addLayout(message_column, 1)
        self._layout.addWidget(message_box)

        if len(all_diagnostics) > len(visible_diagnostics):
            self._last_has_elided = True
        if expanded or not self._last_has_elided:
            message_box.setStyleSheet(
                f"QWidget#DiagnosticTooltipMessage {{{palette['message_solo_bg']}}}"
            )
            self.adjustSize()
            return

        primary = visible_diagnostics[0]
        actions = QWidget(self)
        actions.setObjectName("DiagnosticTooltipActions")
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(12, 6, 12, 7)
        actions_layout.setSpacing(0)

        severity_marker = QLabel("!")
        severity_marker.setFixedSize(14, 14)
        severity_marker.setAlignment(Qt.AlignmentFlag.AlignCenter)
        primary_color = self._severity_color(primary.get('severity', 3), palette)
        severity_marker.setStyleSheet(
            f"color:{primary_color}; border:1px solid {primary_color}; "
            "border-radius:7px; font-size:10px; font-weight:700;"
        )
        actions_layout.addWidget(severity_marker)
        actions_layout.addSpacing(7)

        action = QLabel("Show full message")
        action.setObjectName("DiagnosticTooltipAction")
        action.setFont(action_font)
        actions_layout.addWidget(action)

        shortcut = QLabel("Alt+Enter")
        shortcut.setObjectName("DiagnosticTooltipShortcut")
        shortcut.setFont(shortcut_font)
        actions_layout.addWidget(shortcut)

        actions_layout.addStretch(1)

        self._layout.addWidget(actions)
        self.adjustSize()

    def show_at(self, global_pos):
        self.adjustSize()
        pos = QPoint(global_pos.x() + 16, global_pos.y() + 18)
        screen = QApplication.screenAt(global_pos) or QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            width = self.width()
            height = self.height()
            if pos.x() + width > available.right() - 8:
                pos.setX(max(available.left() + 8, available.right() - width - 8))
            if pos.y() + height > available.bottom() - 8:
                pos.setY(max(available.top() + 8, global_pos.y() - height - 18))
        self.move(pos)
        self.show()
        self.raise_()

    def enterEvent(self, event):
        owner = self.parent()
        if owner is not None and hasattr(owner, "_cancel_diagnostic_tooltip_hide"):
            owner._cancel_diagnostic_tooltip_hide()
        super().enterEvent(event)

    def leaveEvent(self, event):
        owner = self.parent()
        if owner is not None and hasattr(owner, "_schedule_diagnostic_tooltip_hide"):
            owner._schedule_diagnostic_tooltip_hide()
        super().leaveEvent(event)


class CodeEditor(QPlainTextEdit):
    sig_breakpoint_toggled = pyqtSignal(object, int)
    sig_jump_requested = pyqtSignal(object, str)
    sig_add_watch_requested = pyqtSignal(object, str)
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
        self.indent_size = 4
        self._diagnostic_tooltip_key = None
        self._diagnostic_tooltip_popup = None
        self._diagnostic_tooltip_diagnostics = []
        self._diagnostic_tooltip_global_pos = QPoint()
        self._diagnostic_tooltip_expanded = False
        self._diagnostic_hover_timer = QTimer(self)
        self._diagnostic_hover_timer.setSingleShot(True)
        self._diagnostic_hover_timer.timeout.connect(self._show_pending_diagnostic_tooltip)
        self._diagnostic_hide_timer = QTimer(self)
        self._diagnostic_hide_timer.setSingleShot(True)
        self._diagnostic_hide_timer.timeout.connect(self.clear_diagnostic_tooltip)
        self._pending_diagnostic_hover = None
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
        self._update_tab_stop_distance()
        self.update_line_number_area_width(0)
        self.highlight_current_line()

    def _update_tab_stop_distance(self):
        metrics = QFontMetricsF(self.document().defaultFont())
        space_width = metrics.horizontalAdvance(" ")
        if space_width <= 0:
            space_width = QFontMetricsF(self.font()).horizontalAdvance(" ")
        self.setTabStopDistance(max(1.0, space_width * self.indent_size))

    def _line_visual_column(self, text):
        column = 0
        for char in text:
            if char == "\t":
                column += self.indent_size - (column % self.indent_size)
            else:
                column += 1
        return column

    def _cursor_visual_column(self, cursor=None):
        cursor = cursor or self.textCursor()
        block = cursor.block()
        prefix = block.text()[:max(0, cursor.position() - block.position())]
        return self._line_visual_column(prefix)

    def _selected_blocks(self, cursor):
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        start_block = self.document().findBlock(start)
        end_block = self.document().findBlock(end)
        if end > start and end == end_block.position() and end_block.previous().isValid():
            end_block = end_block.previous()
        blocks = []
        block = start_block
        while block.isValid():
            blocks.append(block)
            if block == end_block:
                break
            block = block.next()
        return blocks

    def _indent_selection(self, cursor):
        blocks = self._selected_blocks(cursor)
        if not blocks:
            return
        cursor.beginEditBlock()
        try:
            for block in reversed(blocks):
                cursor.setPosition(block.position())
                cursor.insertText(" " * self.indent_size)
        finally:
            cursor.endEditBlock()

    def _unindent_selection(self, cursor):
        blocks = self._selected_blocks(cursor)
        if not blocks:
            return
        cursor.beginEditBlock()
        try:
            for block in reversed(blocks):
                text = block.text()
                remove_count = 0
                if text.startswith("\t"):
                    remove_count = 1
                else:
                    while remove_count < min(self.indent_size, len(text)) and text[remove_count] == " ":
                        remove_count += 1
                if remove_count:
                    cursor.setPosition(block.position())
                    cursor.setPosition(block.position() + remove_count, QTextCursor.MoveMode.KeepAnchor)
                    cursor.removeSelectedText()
        finally:
            cursor.endEditBlock()

    def insert_indent(self):
        cursor = self.textCursor()
        if cursor.hasSelection():
            self._indent_selection(cursor)
            return
        column = self._cursor_visual_column(cursor)
        spaces = self.indent_size - (column % self.indent_size)
        cursor.insertText(" " * max(1, spaces))

    def remove_indent(self):
        cursor = self.textCursor()
        if cursor.hasSelection():
            self._unindent_selection(cursor)
            return
        block = cursor.block()
        offset = cursor.position() - block.position()
        text_before_cursor = block.text()[:offset]
        if not text_before_cursor:
            return
        if text_before_cursor.endswith("\t"):
            remove_count = 1
        else:
            remove_count = 0
            index = len(text_before_cursor) - 1
            while index >= 0 and text_before_cursor[index] == " " and remove_count < self.indent_size:
                remove_count += 1
                index -= 1
        if remove_count:
            cursor.setPosition(cursor.position() - remove_count, QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()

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
        self.clear_diagnostic_tooltip()
        self.diagnostic_ranges = [
            {
                "start": int(item.get("start", 0)),
                "length": max(1, int(item.get("length", 1))),
                "severity": int(item.get("severity", 3) or 3),
                "message": str(item.get("message", "") or ""),
                "source": str(item.get("source", "") or ""),
                "code": str(item.get("code", "") or ""),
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
        self.clear_diagnostic_tooltip()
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

    def contextMenuEvent(self, event):
        pos = event.pos()
        word = self.watch_word_at_position(pos)
        try:
            menu = self.createStandardContextMenu(pos)
        except TypeError:
            menu = self.createStandardContextMenu()
        if word:
            menu.addSeparator()
            action = menu.addAction(f"Add '{word}' to Watch")
            action.triggered.connect(lambda _checked=False, w=word: self.sig_add_watch_requested.emit(self, w))
        menu.exec(event.globalPos())
        menu.deleteLater()

    def mouseMoveEvent(self, event):
        self._last_mouse_pos = event.position().toPoint()
        modifiers = event.modifiers() | QApplication.keyboardModifiers()
        self.update_jump_hover(self._last_mouse_pos, modifiers)
        self.schedule_diagnostic_tooltip(self._last_mouse_pos, event.globalPosition().toPoint())
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):
        if self._handle_standard_edit_shortcut(event):
            return
        if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            modifiers = event.modifiers()
            command_modifiers = (
                Qt.KeyboardModifier.ControlModifier
                | Qt.KeyboardModifier.AltModifier
                | Qt.KeyboardModifier.MetaModifier
            )
            if not (modifiers & command_modifiers):
                if event.key() == Qt.Key.Key_Backtab or modifiers & Qt.KeyboardModifier.ShiftModifier:
                    self.remove_indent()
                else:
                    self.insert_indent()
                event.accept()
                return
        if event.key() == Qt.Key.Key_Escape:
            popup = self._diagnostic_tooltip_popup
            if popup is not None and popup.isVisible():
                self.clear_diagnostic_tooltip()
                event.accept()
                return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            event.modifiers() & Qt.KeyboardModifier.AltModifier
        ):
            popup = self._diagnostic_tooltip_popup
            if (
                popup is not None
                and popup.isVisible()
                and self._diagnostic_tooltip_diagnostics
            ):
                self.show_diagnostic_tooltip(
                    self._diagnostic_tooltip_diagnostics,
                    self._diagnostic_tooltip_global_pos,
                    expanded=True,
                )
                event.accept()
                return
            if self.show_diagnostic_tooltip_at_cursor(expanded=True):
                event.accept()
                return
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

    def _handle_standard_edit_shortcut(self, event):
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo()
        elif event.matches(QKeySequence.StandardKey.Redo):
            self.redo()
        elif event.matches(QKeySequence.StandardKey.Cut):
            self.cut()
        elif event.matches(QKeySequence.StandardKey.Copy):
            self.copy()
        elif event.matches(QKeySequence.StandardKey.Paste):
            self.paste()
        elif event.matches(QKeySequence.StandardKey.SelectAll):
            self.selectAll()
        else:
            return False
        event.accept()
        return True

    def keyReleaseEvent(self, event):
        super().keyReleaseEvent(event)
        if event.key() in {Qt.Key.Key_Control, Qt.Key.Key_Meta}:
            self.update_jump_hover(self._last_mouse_pos, QApplication.keyboardModifiers())

    def leaveEvent(self, event):
        self.clear_jump_hover()
        self._schedule_diagnostic_tooltip_hide()
        super().leaveEvent(event)

    def focusOutEvent(self, event):
        self.clear_jump_hover()
        self._schedule_diagnostic_tooltip_hide()
        super().focusOutEvent(event)

    def wheelEvent(self, event):
        self.clear_diagnostic_tooltip()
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

    def watch_word_at_position(self, pos):
        if not self.viewport().rect().contains(pos):
            return ""
        cursor = self.cursorForPosition(pos)
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        word = cursor.selectedText().strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", word or ""):
            return ""
        return word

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

    def _diagnostics_at_position(self, document_position):
        if not self.diagnostic_ranges:
            return []
        document_limit = max(0, self.document().characterCount() - 1)
        pos = max(0, min(int(document_position), document_limit))
        candidates = (pos, max(0, pos - 1))
        matches = []
        seen = set()
        for diagnostic in self.diagnostic_ranges[:1000]:
            start = max(0, min(int(diagnostic.get("start", 0)), document_limit))
            length = max(1, int(diagnostic.get("length", 1)))
            end = min(start + length, document_limit)
            if any(start <= candidate < max(start + 1, end) for candidate in candidates):
                key = (
                    start,
                    length,
                    int(diagnostic.get("severity", 3) or 3),
                    diagnostic.get("message", ""),
                    diagnostic.get("source", ""),
                    diagnostic.get("code", ""),
                )
                if key not in seen:
                    seen.add(key)
                    matches.append(diagnostic)
        return matches

    def _ensure_diagnostic_tooltip_popup(self):
        if self._diagnostic_tooltip_popup is None:
            self._diagnostic_tooltip_popup = DiagnosticTooltipPopup(self)
        return self._diagnostic_tooltip_popup

    def _diagnostic_key(self, diagnostics):
        return tuple(
            (
                int(item.get("start", 0)),
                int(item.get("length", 1)),
                int(item.get("severity", 3) or 3),
                str(item.get("message", "") or ""),
                str(item.get("source", "") or ""),
                str(item.get("code", "") or ""),
            )
            for item in diagnostics[:6]
        )

    def schedule_diagnostic_tooltip(self, pos, global_pos):
        if not self.viewport().rect().contains(pos):
            self._pending_diagnostic_hover = None
            self._diagnostic_hover_timer.stop()
            self._schedule_diagnostic_tooltip_hide()
            return
        cursor = self.cursorForPosition(pos)
        diagnostics = self._diagnostics_at_position(cursor.position())
        if not diagnostics:
            self._pending_diagnostic_hover = None
            self._diagnostic_hover_timer.stop()
            self._schedule_diagnostic_tooltip_hide()
            return
        key = self._diagnostic_key(diagnostics)
        if self._diagnostic_tooltip_key == key:
            popup = self._diagnostic_tooltip_popup
            if popup is not None and popup.isVisible():
                self._cancel_diagnostic_tooltip_hide()
            return
        self._pending_diagnostic_hover = {
            "pos": QPoint(pos),
            "global_pos": QPoint(global_pos),
            "key": key,
        }
        self._diagnostic_hover_timer.start(650)

    def _show_pending_diagnostic_tooltip(self):
        pending = self._pending_diagnostic_hover
        if not pending:
            return
        pos = pending.get("pos", QPoint())
        if not self.viewport().rect().contains(pos):
            self._schedule_diagnostic_tooltip_hide()
            return
        cursor = self.cursorForPosition(pos)
        diagnostics = self._diagnostics_at_position(cursor.position())
        if not diagnostics or self._diagnostic_key(diagnostics) != pending.get("key"):
            self._schedule_diagnostic_tooltip_hide()
            return
        self.show_diagnostic_tooltip(diagnostics, pending.get("global_pos", self.mapToGlobal(pos)))

    def show_diagnostic_tooltip(self, diagnostics, global_pos, expanded=False):
        if not diagnostics:
            return False
        key = self._diagnostic_key(diagnostics)
        self._diagnostic_tooltip_key = key
        self._diagnostic_tooltip_diagnostics = list(diagnostics or [])
        self._diagnostic_tooltip_global_pos = QPoint(global_pos)
        self._diagnostic_tooltip_expanded = bool(expanded)
        self._cancel_diagnostic_tooltip_hide()
        popup = self._ensure_diagnostic_tooltip_popup()
        popup.set_diagnostics(diagnostics, self.is_dark_mode(), expanded=expanded)
        popup.show_at(global_pos)
        return True

    def show_diagnostic_tooltip_at_cursor(self, expanded=False):
        cursor = self.textCursor()
        diagnostics = self._diagnostics_at_position(cursor.position())
        if not diagnostics:
            block = cursor.block()
            block_start = block.position() if block.isValid() else cursor.position()
            block_end = block_start + max(0, len(block.text()))
            diagnostics = [
                diagnostic for diagnostic in self.diagnostic_ranges[:1000]
                if int(diagnostic.get("start", 0)) <= block_end
                and int(diagnostic.get("start", 0)) + int(diagnostic.get("length", 1)) >= block_start
            ]
        if not diagnostics:
            return False
        rect = self.cursorRect(cursor)
        global_pos = self.viewport().mapToGlobal(rect.bottomRight())
        return self.show_diagnostic_tooltip(diagnostics, global_pos, expanded=expanded)

    def _schedule_diagnostic_tooltip_hide(self):
        self._diagnostic_hover_timer.stop()
        self._pending_diagnostic_hover = None
        self._diagnostic_hide_timer.start(1500)

    def _cancel_diagnostic_tooltip_hide(self):
        self._diagnostic_hide_timer.stop()

    def clear_diagnostic_tooltip(self):
        self._diagnostic_hover_timer.stop()
        self._diagnostic_hide_timer.stop()
        self._pending_diagnostic_hover = None
        popup = self._diagnostic_tooltip_popup
        if self._diagnostic_tooltip_key is None and not (popup and popup.isVisible()):
            return
        self._diagnostic_tooltip_key = None
        self._diagnostic_tooltip_diagnostics = []
        self._diagnostic_tooltip_global_pos = QPoint()
        self._diagnostic_tooltip_expanded = False
        if popup is not None:
            popup.hide()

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
