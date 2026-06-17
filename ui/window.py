import os
import sys
import multiprocessing
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QApplication, QTabBar
)
from PyQt6.QtCore import Qt, QSettings, QTimer, QRect, QPoint, QEvent, QFileSystemWatcher
from PyQt6.QtGui import QKeySequence, QShortcut

from ui.icon_factory import IconFactoryMixin
from ui.workspace_mixins import DebugPaneMixin, EditorPaneMixin, ToolWindowMixin, SourceWorkflowMixin, RuntimeWorkflowMixin


from ui.code_editor import CodeEditor
from ui.docking import DebugDropOverlay
from core.runtime_paths import ensure_user_config_dir
from core.editor_preferences import load_editor_preferences


class DebuggerWindow(IconFactoryMixin, SourceWorkflowMixin, RuntimeWorkflowMixin, EditorPaneMixin, DebugPaneMixin, ToolWindowMixin, QMainWindow):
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
        self._target_running = False
        self.execution_follow_threshold = 25
        self.editor_font_size = 10
        self._find_matches = []
        self._find_current_index = -1
        self.search_result_limit = 5000
        self._nav_back_stack = []
        self._nav_forward_stack = []
        self._nav_restoring = False
        self._source_resolve_cache = {}
        self._symbol_filter_cache = []
        self._watch_address_index_cache = None
        self._watch_address_index_signature = None
        self.project_dir = ""
        self.tab_files = {}  # 跟踪编辑器打开的文件：editor_widget -> file_path
        self.editor_file_watcher = QFileSystemWatcher(self)
        self.editor_file_watcher.fileChanged.connect(self.on_watched_editor_file_changed)
        self._editor_reload_timers = {}
        self._editor_internal_save_paths = set()
        self._editor_external_change_prompted = set()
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

        self.scope_data_queue = None
        self.scope_cmd_queue = None
        self.scope_process = None
        self.scope_symbols = []
        self.current_scope_freq = 50
        self.scope_session_id = 0

        self.global_cfg_dir = str(ensure_user_config_dir())
        self.editor_preferences = load_editor_preferences()
        self.setup_clangd_integration()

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
        shortcut_continue.activated.connect(self.toggle_continue_halt)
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
        shortcut_format = QShortcut(QKeySequence("Ctrl+Alt+L"), self)
        shortcut_format.activated.connect(self.format_current_file)
        shortcut_settings = QShortcut(QKeySequence("Ctrl+Alt+S"), self)
        shortcut_settings.activated.connect(self.open_preferences_dialog)
        self.refresh_code_quality_actions()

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

    def _event_belongs_to_project_tree(self, obj):
        tree = getattr(self, "tree_files", None)
        if tree is None:
            return False
        widget = self._widget_from_event_object(obj)
        while widget:
            if widget is tree:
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

        if event.type() == QEvent.Type.MouseButtonPress:
            if hasattr(self, "handle_project_tree_mouse_press") and self.handle_project_tree_mouse_press(obj, event):
                return True

        if event.type() == QEvent.Type.KeyPress and self._event_belongs_to_project_tree(obj):
            if event.matches(QKeySequence.StandardKey.Undo):
                if hasattr(self, "undo_project_file_operation"):
                    self.undo_project_file_operation()
                    event.accept()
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

