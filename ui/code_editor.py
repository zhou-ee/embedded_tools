import re

from PyQt6.QtCore import QPoint, QPointF, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetrics, QFontMetricsF, QKeySequence, QPainter, QPolygonF, QSyntaxHighlighter,
    QStandardItem, QStandardItemModel, QTextCharFormat, QTextCursor, QTextFormat, QTextLayout, QTextOption,
)
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QCompleter, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
    QListView, QPlainTextEdit, QStyle, QStyledItemDelegate, QTextEdit, QVBoxLayout, QWidget
)


CPP_KEYWORD_WORDS = {
    "if", "else", "for", "while", "do", "switch", "case", "default",
    "break", "continue", "return", "goto", "namespace", "using",
    "template", "typename", "new", "delete", "sizeof", "typedef",
    "virtual", "override", "inline", "extern", "volatile", "const",
    "static", "mutable", "public", "private", "protected", "class",
    "struct", "enum", "union", "operator", "friend", "try", "catch",
    "throw", "constexpr", "consteval", "constinit", "noexcept",
    "auto",
}

CPP_TYPE_WORDS = {
    "void", "bool", "char", "wchar_t", "char8_t", "char16_t", "char32_t",
    "short", "int", "long", "float", "double", "signed", "unsigned",
    "size_t", "ssize_t", "ptrdiff_t",
    "int8_t", "int16_t", "int32_t", "int64_t",
    "uint8_t", "uint16_t", "uint32_t", "uint64_t",
    "int_least8_t", "int_least16_t", "int_least32_t", "int_least64_t",
    "uint_least8_t", "uint_least16_t", "uint_least32_t", "uint_least64_t",
    "int_fast8_t", "int_fast16_t", "int_fast32_t", "int_fast64_t",
    "uint_fast8_t", "uint_fast16_t", "uint_fast32_t", "uint_fast64_t",
    "intmax_t", "uintmax_t",
}

CPP_ATTRIBUTE_WORDS = {
    "__attribute__", "__attribute", "__declspec", "__declspec__",
}

CPP_ATTRIBUTE_ARGUMENT_WORDS = {
    "weak", "weakref", "alias", "packed", "aligned", "section",
    "used", "unused", "naked", "noinline", "always_inline", "flatten",
    "hot", "cold", "interrupt", "noreturn", "returns_nonnull",
    "warn_unused_result", "nonnull", "deprecated", "fallthrough",
    "maybe_unused", "constructor", "destructor", "visibility", "format",
    "format_arg", "pure", "const", "malloc", "cleanup", "mode", "optimize",
}

CMAKE_ARGUMENT_KEYWORDS = {
    "PUBLIC", "PRIVATE", "INTERFACE", "STATIC", "SHARED", "MODULE", "OBJECT",
    "IMPORTED", "ALIAS", "GLOBAL", "EXCLUDE_FROM_ALL", "SYSTEM", "BEFORE",
    "AFTER", "CACHE", "FORCE", "PARENT_SCOPE", "INTERNAL", "BOOL", "STRING",
    "FILEPATH", "PATH", "VERSION", "LANGUAGES", "REQUIRED", "QUIET",
    "OPTIONAL", "CONFIG", "COMPONENTS", "NO_MODULE", "NO_DEFAULT_PATH",
    "COMMAND", "DEPENDS", "WORKING_DIRECTORY", "COMMENT", "VERBATIM",
    "OUTPUT", "BYPRODUCTS", "TARGET", "SOURCES", "DESTINATION", "FILES",
    "DIRECTORY", "RUNTIME", "LIBRARY", "ARCHIVE", "INCLUDES", "PROPERTY",
    "PROPERTIES", "NAME", "VALUE", "TRUE", "FALSE", "ON", "OFF", "YES",
    "NO", "AND", "OR", "NOT", "MATCHES", "LESS", "GREATER", "EQUAL",
    "STREQUAL", "STRLESS", "STRGREATER", "DEFINED", "EXISTS", "IS_DIRECTORY",
    "IS_ABSOLUTE", "POLICY", "NEW", "OLD",
}

CMAKE_FLOW_COMMANDS = {
    "if", "elseif", "else", "endif", "foreach", "endforeach",
    "while", "endwhile", "function", "endfunction", "macro", "endmacro",
    "break", "continue", "return",
}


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
        self.semantic_tokens = {}
        self.semantic_token_formats = {}
        self.lexical_formats = {}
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
        self.semantic_token_formats = {
            "keyword": self._make_format(colors["keyword"], bold=True),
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
            "comment": self._make_format(colors["comment"], italic=True),
            "string": self._make_format(colors["string"]),
            "number": self._make_format(colors["number"]),
        }
        self.lexical_formats = {
            "keyword": self._make_format(colors["keyword"], bold=True),
            "type": self._make_format(colors["type"]),
            "attribute": self._make_format(colors["macro"]),
            "preprocessor": self._make_format(colors["preprocessor"]),
            "comment": self._make_format(colors["comment"], italic=True),
            "string": self._make_format(colors["string"]),
            "number": self._make_format(colors["number"]),
        }
        self.rehighlight()

    def highlightBlock(self, text):
        self._apply_keyword_and_type_words(text)
        self._apply_lexical_gaps(text)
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
        if by_line == self.semantic_tokens:
            return
        previous_lines = set(self.semantic_tokens.keys())
        self.semantic_tokens = by_line
        self._rehighlight_lines(previous_lines | set(by_line.keys()))

    def clear_semantic_tokens(self):
        if not self.semantic_tokens:
            return
        previous_lines = set(self.semantic_tokens.keys())
        self.semantic_tokens = {}
        self._rehighlight_lines(previous_lines)

    def _rehighlight_lines(self, line_numbers):
        if not line_numbers:
            return
        document = self.document()
        normalized_lines = set()
        for line in line_numbers:
            try:
                line = int(line)
            except (TypeError, ValueError):
                continue
            if line >= 0:
                normalized_lines.add(line)
        for line in sorted(normalized_lines):
            block = document.findBlockByLineNumber(line)
            if block.isValid():
                self.rehighlightBlock(block)

    def _apply_preprocessor_line(self, text):
        stripped = text.lstrip()
        if not stripped.startswith("#"):
            return
        offset = len(text) - len(stripped)
        end = offset + 1
        while end < len(text) and (text[end].isalpha() or text[end] == "_"):
            end += 1
        self.setFormat(offset, max(1, end - offset), self.lexical_formats["preprocessor"])

        directive = text[offset + 1:end].strip()
        if directive != "include":
            return
        header_start = text.find("<", end)
        if header_start < 0:
            return
        header_end = text.find(">", header_start + 1)
        if header_end > header_start:
            self.setFormat(header_start, header_end - header_start + 1, self.lexical_formats["string"])

    def _apply_keyword_and_type_words(self, text):
        keyword_fmt = self.lexical_formats.get("keyword")
        type_fmt = self.lexical_formats.get("type")
        if keyword_fmt is None and type_fmt is None:
            return

        text_len = len(text)
        index = 0
        while index < text_len:
            char = text[index]
            if not (char.isalpha() or char == "_"):
                index += 1
                continue
            start = index
            index += 1
            while index < text_len and (text[index].isalnum() or text[index] == "_"):
                index += 1
            word = text[start:index]
            if word in CPP_KEYWORD_WORDS and keyword_fmt is not None:
                self.setFormat(start, len(word), keyword_fmt)
            elif word in CPP_TYPE_WORDS and type_fmt is not None:
                self.setFormat(start, len(word), type_fmt)
            elif word in CPP_ATTRIBUTE_WORDS and self.lexical_formats.get("attribute") is not None:
                self.setFormat(start, len(word), self.lexical_formats["attribute"])
                self._apply_attribute_argument_words(text, index)

    def _matching_paren_span(self, text, open_index):
        text_len = len(text)
        if open_index < 0 or open_index >= text_len or text[open_index] != "(":
            return None
        depth = 0
        index = open_index
        while index < text_len:
            char = text[index]
            if char in {'"', "'"}:
                quote = char
                index += 1
                escaped = False
                while index < text_len:
                    current = text[index]
                    if escaped:
                        escaped = False
                    elif current == "\\":
                        escaped = True
                    elif current == quote:
                        index += 1
                        break
                    index += 1
                continue
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    return open_index, index + 1
            index += 1
        return open_index, text_len

    def _apply_attribute_argument_words(self, text, index):
        attr_fmt = self.lexical_formats.get("attribute")
        if attr_fmt is None:
            return
        text_len = len(text)
        while index < text_len and text[index].isspace():
            index += 1
        if index >= text_len or text[index] != "(":
            return
        outer_span = self._matching_paren_span(text, index)
        if not outer_span:
            return
        _outer_start, outer_end = outer_span
        scan = index + 1
        while scan < outer_end - 1:
            char = text[scan]
            if not (char.isalpha() or char == "_"):
                scan += 1
                continue
            start = scan
            scan += 1
            while scan < outer_end - 1 and (text[scan].isalnum() or text[scan] == "_"):
                scan += 1
            word = text[start:scan]
            if word in CPP_ATTRIBUTE_ARGUMENT_WORDS:
                self.setFormat(start, len(word), attr_fmt)

    def _consume_number_literal(self, text, start):
        text_len = len(text)
        if start >= text_len:
            return None

        index = start
        first = text[index]
        if first == ".":
            if index + 1 >= text_len or not text[index + 1].isdigit():
                return None
        elif not first.isdigit():
            return None

        def _is_hex_digit(char):
            return char.isdigit() or "a" <= char.lower() <= "f" or char == "'"

        def _is_dec_digit(char):
            return char.isdigit() or char == "'"

        if text[index] == "0" and index + 1 < text_len and text[index + 1] in "xX":
            index += 2
            digits_start = index
            while index < text_len and _is_hex_digit(text[index]):
                index += 1
            if index < text_len and text[index] == ".":
                index += 1
                while index < text_len and _is_hex_digit(text[index]):
                    index += 1
            if index < text_len and text[index] in "pP":
                index += 1
                if index < text_len and text[index] in "+-":
                    index += 1
                exp_start = index
                while index < text_len and _is_dec_digit(text[index]):
                    index += 1
                if index == exp_start:
                    return None
            elif index == digits_start:
                return None
        elif text[index] == "0" and index + 1 < text_len and text[index + 1] in "bB":
            index += 2
            digits_start = index
            while index < text_len and text[index] in "01'":
                index += 1
            if index == digits_start:
                return None
        else:
            has_digits = False
            while index < text_len and _is_dec_digit(text[index]):
                has_digits = True
                index += 1
            if index < text_len and text[index] == ".":
                index += 1
                while index < text_len and _is_dec_digit(text[index]):
                    has_digits = True
                    index += 1
            if index < text_len and text[index] in "eE":
                index += 1
                if index < text_len and text[index] in "+-":
                    index += 1
                exp_start = index
                while index < text_len and _is_dec_digit(text[index]):
                    index += 1
                if index == exp_start:
                    return None
            if not has_digits and first != ".":
                return None

        while index < text_len and text[index] in "uUlLfF":
            index += 1
        return index

    def _apply_lexical_gaps(self, text):
        self.setCurrentBlockState(0)
        self._apply_preprocessor_line(text)

        i = 0
        if self.previousBlockState() == 1:
            end = text.find("*/")
            if end < 0:
                self.setFormat(0, len(text), self.lexical_formats["comment"])
                self.setCurrentBlockState(1)
                return
            self.setFormat(0, end + 2, self.lexical_formats["comment"])
            i = end + 2

        text_len = len(text)
        while i < text_len:
            if text.startswith("//", i):
                self.setFormat(i, text_len - i, self.lexical_formats["comment"])
                break
            if text.startswith("/*", i):
                end = text.find("*/", i + 2)
                if end < 0:
                    self.setFormat(i, text_len - i, self.lexical_formats["comment"])
                    self.setCurrentBlockState(1)
                    break
                self.setFormat(i, end + 2 - i, self.lexical_formats["comment"])
                i = end + 2
                continue
            char = text[i]
            if char in {'"', "'"}:
                quote = char
                end = i + 1
                escaped = False
                while end < text_len:
                    current = text[end]
                    if escaped:
                        escaped = False
                    elif current == "\\":
                        escaped = True
                    elif current == quote:
                        end += 1
                        break
                    end += 1
                self.setFormat(i, end - i, self.lexical_formats["string"])
                i = end
                continue
            previous_is_identifier = i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_")
            if (
                not previous_is_identifier
                and (char.isdigit() or (char == "." and i + 1 < text_len and text[i + 1].isdigit()))
            ):
                end = self._consume_number_literal(text, i)
                if end is not None and end > i:
                    self.setFormat(i, end - i, self.lexical_formats["number"])
                    i = end
                    continue
            i += 1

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
        self.formats = {}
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
                "variable": "#e06c75",
                "number": "#d19a66",
                "string": "#98c379",
                "comment": "#5c6370",
            }
        return {
            "command": "#4078f2",
            "keyword": "#a626a4",
            "variable": "#e45649",
            "number": "#986801",
            "string": "#50a14f",
            "comment": "#a0a1a7",
        }

    def refresh_theme(self):
        colors = self._syntax_colors()
        self.formats = {
            "command": self._make_format(colors["command"]),
            "keyword": self._make_format(colors["keyword"], bold=True),
            "variable": self._make_format(colors["variable"]),
            "number": self._make_format(colors["number"]),
            "string": self._make_format(colors["string"]),
            "comment": self._make_format(colors["comment"], italic=True),
        }
        self.rehighlight()

    def _consume_bracket_open(self, text, index):
        match = re.match(r"#?\[(=*)\[", text[index:])
        if not match:
            return None
        equals = match.group(1)
        return len(match.group(0)), len(equals), f"]{equals}]"

    def _apply_multiline_state(self, text):
        state = self.previousBlockState()
        if state < 100:
            return 0, False
        is_comment = 100 <= state < 200
        equals_count = state - (100 if is_comment else 200)
        close = "]" + ("=" * equals_count) + "]"
        fmt = self.formats["comment" if is_comment else "string"]
        end = text.find(close)
        if end < 0:
            self.setFormat(0, len(text), fmt)
            self.setCurrentBlockState(state)
            return len(text), True
        self.setFormat(0, end + len(close), fmt)
        return end + len(close), False

    def _consume_quoted_string(self, text, index):
        text_len = len(text)
        end = index + 1
        escaped = False
        while end < text_len:
            char = text[end]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                end += 1
                return end, False
            end += 1
        return text_len, True

    def _consume_variable(self, text, index):
        for opener, closer in (("$ENV{", "}"), ("$CACHE{", "}"), ("${", "}"), ("$<", ">")):
            if text.startswith(opener, index):
                end = text.find(closer, index + len(opener))
                return len(text) if end < 0 else end + 1
        return None

    def _consume_number(self, text, index):
        match = re.match(r"(?<![A-Za-z_])(?:0[xX][0-9A-Fa-f]+|\d+(?:\.\d+)?)(?![A-Za-z_])", text[index:])
        return index + len(match.group(0)) if match else None

    def highlightBlock(self, text):
        self.setCurrentBlockState(0)
        index, done = self._apply_multiline_state(text)
        if done:
            return

        text_len = len(text)
        while index < text_len:
            char = text[index]

            if char == "#":
                bracket = self._consume_bracket_open(text, index)
                if bracket:
                    open_len, equals_count, close = bracket
                    end = text.find(close, index + open_len)
                    if end < 0:
                        self.setFormat(index, text_len - index, self.formats["comment"])
                        self.setCurrentBlockState(100 + equals_count)
                        return
                    self.setFormat(index, end + len(close) - index, self.formats["comment"])
                    index = end + len(close)
                    continue
                self.setFormat(index, text_len - index, self.formats["comment"])
                return

            if char == "[":
                bracket = self._consume_bracket_open(text, index)
                if bracket:
                    open_len, equals_count, close = bracket
                    end = text.find(close, index + open_len)
                    if end < 0:
                        self.setFormat(index, text_len - index, self.formats["string"])
                        self.setCurrentBlockState(200 + equals_count)
                        return
                    self.setFormat(index, end + len(close) - index, self.formats["string"])
                    index = end + len(close)
                    continue

            if char == '"':
                end, continued = self._consume_quoted_string(text, index)
                self.setFormat(index, end - index, self.formats["string"])
                if continued:
                    self.setCurrentBlockState(200)
                    return
                index = end
                continue

            variable_end = self._consume_variable(text, index)
            if variable_end is not None:
                self.setFormat(index, variable_end - index, self.formats["variable"])
                index = variable_end
                continue

            if char.isdigit():
                number_end = self._consume_number(text, index)
                if number_end is not None:
                    self.setFormat(index, number_end - index, self.formats["number"])
                    index = number_end
                    continue

            if char.isalpha() or char == "_":
                start = index
                index += 1
                while index < text_len and (text[index].isalnum() or text[index] in "_-"):
                    index += 1
                word = text[start:index]
                lower_word = word.lower()
                lookahead = index
                while lookahead < text_len and text[lookahead].isspace():
                    lookahead += 1
                if lookahead < text_len and text[lookahead] == "(":
                    fmt = self.formats["keyword"] if lower_word in CMAKE_FLOW_COMMANDS else self.formats["command"]
                    self.setFormat(start, len(word), fmt)
                elif word.upper() in CMAKE_ARGUMENT_KEYWORDS:
                    self.setFormat(start, len(word), self.formats["keyword"])
                continue

            index += 1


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


class CompletionItemDelegate(QStyledItemDelegate):
    def __init__(self, owner=None):
        super().__init__(owner)
        self.owner = owner

    def _is_dark_mode(self):
        app = QApplication.instance()
        if app is None:
            return True
        value = app.property("is_dark_mode")
        return True if value is None else bool(value)

    def _colors(self):
        if self._is_dark_mode():
            return {
                "selected": QColor("#303846"),
                "hover": QColor("#282f3a"),
                "text": QColor("#d7dde8"),
                "muted": QColor("#9099a8"),
                "border": QColor("#4b5566"),
            }
        return {
            "selected": QColor("#dbeafe"),
            "hover": QColor("#edf4ff"),
            "text": QColor("#1f2937"),
            "muted": QColor("#6b7280"),
            "border": QColor("#c7d2e5"),
        }

    def _kind_badge(self, kind_text):
        kind = str(kind_text or "").lower()
        if kind in {"function", "method", "ctor", "operator"}:
            return "f", QColor("#ff6b6b")
        if kind in {"field", "property"}:
            return "m", QColor("#ff6b6b")
        if kind in {"variable", "const", "enum"}:
            return "v", QColor("#c792ea")
        if kind in {"class", "struct", "interface", "type"}:
            return "T", QColor("#c792ea")
        if kind in {"module", "file"}:
            return "F", QColor("#56b6c2")
        if kind == "keyword":
            return "k", QColor("#d19a66")
        if kind == "snippet":
            return "S", QColor("#61afef")
        return "s", QColor("#61afef")

    def sizeHint(self, option, index):
        return QSize(max(320, option.rect.width()), 28)

    def paint(self, painter, option, index):
        painter.save()
        try:
            colors = self._colors()
            rect = option.rect.adjusted(4, 1, -4, -1)
            selected = bool(option.state & QStyle.StateFlag.State_Selected)
            hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
            if selected or hovered:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(colors["selected"] if selected else colors["hover"])
                painter.drawRoundedRect(rect, 4, 4)

            item = index.data(Qt.ItemDataRole.UserRole) or {}
            label = str(item.get("label", "") or index.data(Qt.ItemDataRole.EditRole) or "")
            detail = str(item.get("detail", "") or "")
            kind = str(item.get("kind_text", "") or "")
            badge_text, badge_color = self._kind_badge(kind)

            row = rect.adjusted(7, 0, -8, 0)
            badge_size = 15
            badge_rect = QRect(
                row.left(),
                row.top() + max(0, (row.height() - badge_size) // 2),
                badge_size,
                badge_size,
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(badge_color)
            painter.drawRoundedRect(badge_rect, 3, 3)
            badge_font = QFont(option.font)
            badge_font.setPointSize(max(7, badge_font.pointSize() - 2))
            badge_font.setBold(True)
            painter.setFont(badge_font)
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)

            text_font = QFont(option.font)
            text_font.setBold(True)
            painter.setFont(text_font)
            metrics = QFontMetrics(text_font)
            detail_font = QFont(option.font)
            detail_font.setPointSize(max(8, detail_font.pointSize() - 1))
            detail_metrics = QFontMetrics(detail_font)

            text_left = badge_rect.right() + 10
            text_right = row.right()
            detail_width = 0
            if detail:
                detail_width = min(max(110, detail_metrics.horizontalAdvance(detail) + 10), max(120, row.width() // 2))
                text_right -= detail_width + 8

            label_rect = QRect(text_left, row.top(), max(24, text_right - text_left), row.height())
            painter.setPen(colors["text"])
            painter.drawText(
                label_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                metrics.elidedText(label, Qt.TextElideMode.ElideRight, label_rect.width()),
            )

            if detail:
                detail_rect = QRect(text_right + 8, row.top(), detail_width, row.height())
                painter.setFont(detail_font)
                painter.setPen(colors["muted"])
                painter.drawText(
                    detail_rect,
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                    detail_metrics.elidedText(detail, Qt.TextElideMode.ElideLeft, detail_rect.width()),
                )
        finally:
            painter.restore()


class CodeEditor(QPlainTextEdit):
    sig_breakpoint_toggled = pyqtSignal(object, int)
    sig_jump_requested = pyqtSignal(object, str)
    sig_add_watch_requested = pyqtSignal(object, str)
    sig_navigation_requested = pyqtSignal(str)
    sig_zoom_requested = pyqtSignal(int)
    sig_completion_requested = pyqtSignal(object, str, bool)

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
        self._completion_completer = None
        self._completion_model = None
        self._completion_view = None
        self._completion_delegate = None
        self._completion_items = []
        self._completion_request_position = 0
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
            fg = "#d7dde8"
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
        self.hide_completion_popup()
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
        if self._handle_completion_key(event):
            return
        if self._is_manual_completion_shortcut(event):
            self.sig_completion_requested.emit(self, "", True)
            event.accept()
            return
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
            if self.completion_popup_visible():
                self.hide_completion_popup()
                event.accept()
                return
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
        self._maybe_request_completion_after_key(event)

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

    def _is_manual_completion_shortcut(self, event):
        modifiers = event.modifiers()
        return (
            event.key() == Qt.Key.Key_Space
            and bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            and not bool(modifiers & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier))
        )

    def _ensure_completion_popup(self):
        if self._completion_completer is not None:
            return self._completion_completer
        self._completion_model = QStandardItemModel(self)
        self._completion_completer = QCompleter(self._completion_model, self)
        self._completion_completer.setWidget(self)
        self._completion_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completion_completer.setCompletionRole(Qt.ItemDataRole.EditRole)
        self._completion_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completion_completer.setWrapAround(False)
        self._completion_completer.setMaxVisibleItems(14)
        self._completion_view = QListView()
        self._completion_view.setObjectName("CodeCompletionPopup")
        self._completion_view.setMouseTracking(True)
        self._completion_view.setAlternatingRowColors(False)
        self._completion_view.setUniformItemSizes(False)
        self._completion_view.setSpacing(0)
        self._completion_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._completion_view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._completion_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._completion_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        popup_font = create_code_font(max(9, int(self.font().pointSize() or 10)))
        self._completion_view.setFont(popup_font)
        self._completion_view.clicked.connect(self._insert_completion_from_index)
        self._completion_view.activated.connect(self._insert_completion_from_index)
        self._completion_completer.setPopup(self._completion_view)
        self._completion_delegate = CompletionItemDelegate(self._completion_view)
        self._completion_view.setItemDelegate(self._completion_delegate)
        return self._completion_completer

    def completion_popup_visible(self):
        return bool(
            self._completion_completer is not None
            and self._completion_completer.popup() is not None
            and self._completion_completer.popup().isVisible()
        )

    def hide_completion_popup(self):
        if self._completion_completer is not None:
            self._completion_completer.popup().hide()

    def completion_prefix(self):
        cursor = self.textCursor()
        block = cursor.block()
        if not block.isValid():
            return ""
        offset = max(0, cursor.position() - block.position())
        prefix_text = block.text()[:offset]
        match = re.search(r"[A-Za-z_][A-Za-z0-9_]*$", prefix_text)
        return match.group(0) if match else ""

    def _completion_display_text(self, item):
        label = str(item.get("label", "") or "")
        kind = str(item.get("kind_text", "") or "")
        detail = str(item.get("detail", "") or "")
        return "  ".join(part for part in (label, kind, detail) if part)

    def show_completion_items(self, items, request_position=None, manual=False):
        completer = self._ensure_completion_popup()
        self._completion_items = list(items or [])[:300]
        self._completion_request_position = int(request_position or self.textCursor().position())
        self._completion_model.clear()
        if not self._completion_items:
            self.hide_completion_popup()
            return False

        for item in self._completion_items:
            label = str(item.get("label", "") or "")
            if not label:
                continue
            model_item = QStandardItem(self._completion_display_text(item))
            model_item.setEditable(False)
            model_item.setData(label, Qt.ItemDataRole.EditRole)
            model_item.setData(item, Qt.ItemDataRole.UserRole)
            tooltip = "\n".join(
                part for part in (
                    str(item.get("detail", "") or ""),
                    str(item.get("documentation", "") or ""),
                )
                if part
            )
            if tooltip:
                model_item.setToolTip(tooltip[:1200])
            self._completion_model.appendRow(model_item)

        if self._completion_model.rowCount() <= 0:
            self.hide_completion_popup()
            return False

        prefix = self.completion_prefix()
        completer.setCompletionPrefix(prefix)
        popup_model = completer.completionModel()
        if popup_model.rowCount() <= 0:
            completer.setCompletionPrefix("")
            popup_model = completer.completionModel()
        first = popup_model.index(0, 0)
        if first.isValid():
            completer.popup().setCurrentIndex(first)

        rect = self.cursorRect()
        metrics = self.fontMetrics()
        max_label = max((metrics.horizontalAdvance(str(item.get("label", "") or "")) for item in self._completion_items[:80]), default=180)
        max_detail = max(
            (metrics.horizontalAdvance(str(item.get("detail", "") or "")) for item in self._completion_items[:80]),
            default=0,
        )
        rect.setWidth(max(420, min(760, max_label + min(280, max_detail) + 92)))
        completer.complete(rect)
        return True

    def _handle_completion_key(self, event):
        if not self.completion_popup_visible():
            return False
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
            self._accept_current_completion()
            event.accept()
            return True
        if key == Qt.Key.Key_Escape:
            self.hide_completion_popup()
            event.accept()
            return True
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            step = 1
            if key in (Qt.Key.Key_Up, Qt.Key.Key_PageUp):
                step = -1
            if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
                step *= 6
            self._move_completion_selection(step)
            event.accept()
            return True
        return False

    def _move_completion_selection(self, step):
        completer = self._completion_completer
        if completer is None:
            return
        model = completer.completionModel()
        count = model.rowCount()
        if count <= 0:
            return
        current = completer.popup().currentIndex()
        row = current.row() if current.isValid() else 0
        row = max(0, min(count - 1, row + int(step or 0)))
        index = model.index(row, 0)
        completer.popup().setCurrentIndex(index)
        completer.popup().scrollTo(index)

    def _accept_current_completion(self):
        completer = self._completion_completer
        if completer is None:
            return False
        index = completer.popup().currentIndex()
        if not index.isValid():
            index = completer.completionModel().index(0, 0)
        return self._insert_completion_from_index(index)

    def _insert_completion_from_index(self, index):
        item = index.data(Qt.ItemDataRole.UserRole) if index is not None and index.isValid() else None
        if not isinstance(item, dict):
            return False
        self.apply_completion_item(item)
        self.hide_completion_popup()
        return True

    def _plain_completion_text(self, text):
        value = str(text or "")
        previous = None
        while previous != value:
            previous = value
            value = re.sub(r"\$\{\d+:([^{}]*)\}", r"\1", value)
        value = re.sub(r"\$\{\d+\}", "", value)
        value = re.sub(r"\$\d+", "", value)
        value = value.replace("\\$", "$")
        return value

    def _completion_default_range(self):
        cursor = self.textCursor()
        end = cursor.position()
        prefix = self.completion_prefix()
        return max(0, end - len(prefix)), end

    def _completion_edit_from_item(self, item):
        text_source = item.get("new_text")
        if text_source is None:
            text_source = item.get("insert_text")
        if text_source is None:
            text_source = str(item.get("label", "") or "").strip()
        text = self._plain_completion_text(text_source)
        start = item.get("replace_start")
        end = item.get("replace_end")
        if start is None or end is None:
            start, end = self._completion_default_range()
        return {
            "start": max(0, int(start)),
            "end": max(0, int(end)),
            "text": text,
            "main": True,
        }

    def apply_completion_item(self, item):
        document_limit = max(0, self.document().characterCount() - 1)
        main_edit = self._completion_edit_from_item(item)
        edits = []
        for edit in item.get("additional_text_edits", []) or []:
            try:
                start = max(0, min(int(edit.get("start", 0)), document_limit))
                end = max(start, min(int(edit.get("end", start)), document_limit))
            except (TypeError, ValueError):
                continue
            edits.append({
                "start": start,
                "end": end,
                "text": self._plain_completion_text(edit.get("text", "")),
                "main": False,
            })
        main_edit["start"] = max(0, min(main_edit["start"], document_limit))
        main_edit["end"] = max(main_edit["start"], min(main_edit["end"], document_limit))
        edits.append(main_edit)

        cursor = self.textCursor()
        cursor_position = main_edit["start"] + len(main_edit["text"])
        for edit in edits:
            if edit.get("main"):
                continue
            if edit["end"] <= main_edit["start"]:
                cursor_position += len(edit["text"]) - (edit["end"] - edit["start"])
        cursor.beginEditBlock()
        try:
            for edit in sorted(edits, key=lambda entry: (entry["start"], entry["end"]), reverse=True):
                cursor.setPosition(edit["start"])
                cursor.setPosition(edit["end"], QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText(edit["text"])
        finally:
            cursor.endEditBlock()
        cursor.setPosition(max(0, cursor_position))
        self.setTextCursor(cursor)
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def _maybe_request_completion_after_key(self, event):
        modifiers = event.modifiers()
        if modifiers & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        ):
            return
        key = event.key()
        text = event.text() or ""
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            if len(self.completion_prefix()) >= 1:
                self.sig_completion_requested.emit(self, "", False)
            else:
                self.hide_completion_popup()
            return
        if not text:
            return
        if text[-1].isalnum() or text[-1] == "_":
            if len(self.completion_prefix()) >= 2:
                self.sig_completion_requested.emit(self, "", False)
            return
        if text[-1] == ".":
            self.sig_completion_requested.emit(self, ".", False)
            return
        if text[-1] == ">":
            cursor = self.textCursor()
            block = cursor.block()
            offset = cursor.position() - block.position()
            if block.text()[:offset].endswith("->"):
                self.sig_completion_requested.emit(self, ">", False)
            return
        if text[-1] == ":":
            cursor = self.textCursor()
            block = cursor.block()
            offset = cursor.position() - block.position()
            if block.text()[:offset].endswith("::"):
                self.sig_completion_requested.emit(self, ":", False)
            return
        if text[-1] not in {"'", '"'}:
            self.hide_completion_popup()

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
            lsp_start = max(0, min(int(diagnostic.get("lsp_start", start)), document_limit))
            lsp_length = max(0, int(diagnostic.get("lsp_length", length)))
            lsp_end = min(lsp_start + lsp_length, document_limit)
            in_visible_range = any(start <= candidate < max(start + 1, end) for candidate in candidates)
            in_lsp_range = any(lsp_start <= candidate < max(lsp_start + 1, lsp_end) for candidate in candidates)
            near_zero_width_lsp = lsp_length == 0 and any(abs(candidate - lsp_start) <= 1 for candidate in candidates)
            if in_visible_range or in_lsp_range or near_zero_width_lsp:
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
