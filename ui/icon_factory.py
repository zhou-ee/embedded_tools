import os

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QFontDatabase, QIcon
from PyQt6.QtWidgets import QFrame, QPushButton


class IconFactoryMixin:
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
            "format": "msc.wand",
            "settings": "msc.settings-gear",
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
            "format": "\uE8D4",
            "settings": "\uE713",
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
            "format": "F",
            "settings": "⚙",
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
        color_value = color or self._icon_color_name(accent=accent, warn=warn)
        cache = getattr(self, "_library_icon_cache", None)
        if cache is None:
            cache = {}
            self._library_icon_cache = cache
        cache_key = (str(name), str(color_value))
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            icon = provider.icon(name, color=color_value)
            cache[cache_key] = icon
            return icon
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


