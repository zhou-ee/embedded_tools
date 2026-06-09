from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QSizePolicy, QSplitter, QTabBar, QTabWidget

from ui.docking import FloatingDebugDialog


class DebugPaneMixin:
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
