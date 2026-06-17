from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox, QSizePolicy, QSplitter, QTabBar, QTabWidget

from ui.docking import FloatingEditorDialog


class EditorPaneMixin:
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
        if hasattr(self, "refresh_all_editor_tab_titles"):
            self.refresh_all_editor_tab_titles()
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
        if hasattr(self, "unregister_clangd_editor"):
            self.unregister_clangd_editor(editor)
        if editor in self.tab_files:
            path = self.tab_files.pop(editor)
            if hasattr(self, "_unwatch_editor_file"):
                self._unwatch_editor_file(path)
        if self.last_active_editor is editor:
            self.last_active_editor = None
        editor.setParent(None)
        editor.deleteLater()
        if hasattr(self, "refresh_all_editor_tab_titles"):
            self.refresh_all_editor_tab_titles()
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
