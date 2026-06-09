from PyQt6.QtCore import QEvent, QPoint, QRect, Qt
from PyQt6.QtWidgets import QApplication, QMenu, QPushButton

from ui.docking import FloatingToolDialog, ToolWindowFrame
from ui.code_editor import create_code_font


class ToolWindowMixin:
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
