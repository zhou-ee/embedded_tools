from PyQt6.QtCore import QRect, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QKeySequence, QPainter, QPen, QShortcut
from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget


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
        self._add_shortcut("F5", self.owner.toggle_continue_halt)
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
        self._add_shortcut("Ctrl+Alt+L", self.owner.format_current_file)
        self._add_shortcut("Ctrl+Alt+S", self.owner.open_preferences_dialog)
        self._add_shortcut("F5", self.owner.toggle_continue_halt)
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
        self._add_shortcut("F5", self.owner.toggle_continue_halt)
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


