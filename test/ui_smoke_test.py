import argparse
import os
import queue
import sys
import tempfile
import time


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def main():
    parser = argparse.ArgumentParser(description="Run a headless UI smoke test.")
    parser.add_argument("--project", default="", help="Optional project directory to attach to the UI.")
    args = parser.parse_args()

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PyQt6.QtCore import QCoreApplication, QEvent, QItemSelectionModel, Qt
    from PyQt6.QtGui import QKeyEvent, QTextCursor
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication
    import ui.editor_management_mixins as editor_management_mixins
    from ui.code_editor import CompletionItemDelegate
    from ui.project_tree import ProjectFileIconProvider
    from ui.scope_window import ScopeWindow
    from ui.terminal_panel import TerminalPanel
    from ui.window import DebuggerWindow

    app = QApplication.instance() or QApplication(sys.argv)
    window = DebuggerWindow()
    window.show()
    app.processEvents()

    assert isinstance(window.file_model.iconProvider(), ProjectFileIconProvider)
    assert isinstance(window.terminal_panel, TerminalPanel)
    assert any(pane.indexOf(window.terminal_panel) >= 0 for pane in window.debug_panes)

    def wait_for(predicate, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if predicate():
                return True
            time.sleep(0.05)
        app.processEvents()
        return bool(predicate())

    if args.project:
        project = os.path.normpath(args.project)
        window.project_dir = project
        window.file_model.setRootPath(project)
        window.tree_files.setRootIndex(window.file_model.index(project))
        window.terminal_panel.set_working_directory(project)
        app.processEvents()
        assert window.terminal_panel.cwd == project

    def assert_columns_fill(view):
        count = view.columnCount()
        viewport_width = view.viewport().width()
        total_width = sum(view.columnWidth(index) for index in range(count))
        min_total = 44 * count
        if viewport_width > min_total:
            assert abs(total_width - viewport_width) <= count + 2, (total_width, viewport_width)
        else:
            assert total_width >= min_total

    def send_key(widget, key, modifiers=Qt.KeyboardModifier.NoModifier):
        event = QKeyEvent(QEvent.Type.KeyPress, key, modifiers)
        QApplication.sendEvent(widget, event)
        app.processEvents()
        assert event.isAccepted()

    def key_click(widget, key, modifiers=Qt.KeyboardModifier.NoModifier):
        widget.setFocus()
        app.processEvents()
        QTest.keyClick(widget, key, modifiers)
        app.processEvents()

    assert window.activate_debug_widget(window.tbl_breakpoints.parentWidget())
    app.processEvents()
    window.tbl_breakpoints._column_controller.resize_to_viewport()
    assert_columns_fill(window.tbl_breakpoints)
    window.tbl_breakpoints.setColumnWidth(1, 260)
    assert wait_for(lambda: window.tbl_breakpoints.columnWidth(1) >= 220, 1.0)
    assert_columns_fill(window.tbl_breakpoints)

    window.tree_watch.resize(520, 220)
    app.processEvents()
    assert_columns_fill(window.tree_watch)
    window.tree_watch.setColumnWidth(0, 240)
    assert wait_for(lambda: window.tree_watch.columnWidth(0) >= 200, 1.0)
    assert_columns_fill(window.tree_watch)

    window.terminal_panel.clear_terminal()
    app.processEvents()
    window.terminal_panel._insert_text("abc")
    assert wait_for(
        lambda: window.terminal_panel.output.textCursor().position()
        == len(window.terminal_panel._transcript_text) + 3,
        1.0,
    )
    window.terminal_panel._input_cursor = 1
    window.terminal_panel._schedule_render()
    assert wait_for(
        lambda: window.terminal_panel.output.textCursor().position()
        == len(window.terminal_panel._transcript_text) + 1,
        1.0,
    )
    QApplication.clipboard().setText("XYZ")
    window.terminal_panel._paste_clipboard()
    assert wait_for(lambda: window.terminal_panel._input_buffer == "aXYZbc", 1.0)
    cursor = window.terminal_panel.output.textCursor()
    start = len(window.terminal_panel._transcript_text) + 1
    cursor.setPosition(start)
    cursor.setPosition(start + 3, QTextCursor.MoveMode.KeepAnchor)
    window.terminal_panel.output.setTextCursor(cursor)
    window.terminal_panel.copy_selection()
    assert QApplication.clipboard().text() == "XYZ"

    window.debug_tabs.setCurrentWidget(window.terminal_panel)
    app.processEvents()
    window.split_debug_tab_right()
    app.processEvents()
    terminal_pane = window.current_debug_pane()
    assert terminal_pane is not None
    terminal_index = terminal_pane.indexOf(window.terminal_panel)
    assert terminal_index >= 0
    window.close_debug_tab(terminal_pane, terminal_index)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    assert any(tab.get("widget") is window.terminal_panel for tab in window.closed_debug_tabs)
    window.restore_debug_tab()
    app.processEvents()
    assert window.activate_debug_widget(window.terminal_panel)

    window.activate_debug_widget(window.terminal_panel)
    app.processEvents()
    window.float_current_debug_tab()
    app.processEvents()
    assert len(window.debug_floating_dialogs) == 1
    terminal_dialog = window.debug_floating_dialogs[-1]
    assert getattr(terminal_dialog, "widget", None) is window.terminal_panel
    window.terminal_panel.clear_terminal()
    window.terminal_panel.focus_terminal()
    window.terminal_panel._insert_text("float")
    app.processEvents()
    assert window.terminal_panel._input_buffer == "float"
    terminal_dialog.dock_back()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    assert len(window.debug_floating_dialogs) == 0
    assert window.activate_debug_widget(window.terminal_panel)

    window.activate_debug_widget(window.terminal_panel)
    app.processEvents()
    window.float_current_debug_tab()
    app.processEvents()
    terminal_dialog = window.debug_floating_dialogs[-1]
    terminal_dialog.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    assert len(window.debug_floating_dialogs) == 0
    assert any(tab.get("widget") is window.terminal_panel for tab in window.closed_debug_tabs)
    window.restore_debug_tab()
    app.processEvents()
    assert window.activate_debug_widget(window.terminal_panel)

    for pane in window.debug_panes:
        for index in range(pane.count()):
            if pane.tabText(index) == "Breakpoints":
                pane.setCurrentIndex(index)
                window._set_active_debug_pane(pane)
                break
    app.processEvents()
    window.float_current_debug_tab()
    app.processEvents()
    breakpoint_dialog = window.debug_floating_dialogs[-1]
    header = breakpoint_dialog.layout().itemAt(0).widget()
    content = breakpoint_dialog.layout().itemAt(1).widget()
    assert header.objectName() == "FloatingWindowHeader"
    assert header.geometry().y() == 0 and 24 <= header.height() <= 40
    assert content.isVisible() and content.height() > 100
    breakpoint_dialog.dock_back()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    assert len(window.debug_floating_dialogs) == 0
    assert window.activate_debug_widget(window.tbl_breakpoints.parentWidget())

    window._dock_tool_window_to_area("watch", "bottom")
    app.processEvents()
    assert window.tool_windows["watch"]["area"] == "bottom"
    assert window.activate_debug_widget(window.watch_tool_frame)
    window.float_current_debug_tab()
    app.processEvents()
    watch_record = window.tool_windows["watch"]
    assert watch_record["area"] == "floating"
    assert watch_record["dialog"] is not None and watch_record["dialog"].isVisible()
    assert watch_record["frame"].parentWidget() is watch_record["dialog"]
    watch_record["dialog"].close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    assert window.tool_windows["watch"]["area"] == "hidden"
    window.show_tool_window("watch")
    app.processEvents()
    assert window.tool_windows["watch"]["area"] == "bottom"
    assert window.activate_debug_widget(window.watch_tool_frame)
    window._dock_tool_window_to_area("watch", "right")
    app.processEvents()

    def attach_project(project_dir):
        project_dir = os.path.normpath(project_dir)
        window.project_dir = project_dir
        window.file_model.setRootPath(project_dir)
        window.tree_files.setRootIndex(window.file_model.index(project_dir))
        app.processEvents()

    def select_project_path(path):
        index = window.file_model.index(path)
        assert wait_for(lambda: window.file_model.index(path).isValid(), 2.0), path
        index = window.file_model.index(path)
        selection = window.tree_files.selectionModel()
        selection.select(
            index,
            QItemSelectionModel.SelectionFlag.ClearAndSelect
            | QItemSelectionModel.SelectionFlag.Rows,
        )
        selection.setCurrentIndex(
            index,
            QItemSelectionModel.SelectionFlag.Current
            | QItemSelectionModel.SelectionFlag.Rows,
        )
        window.tree_files.setCurrentIndex(index)
        window.tree_files.setFocus()
        app.processEvents()

    with tempfile.TemporaryDirectory() as project_tmp:
        attach_project(project_tmp)
        src_path = os.path.join(project_tmp, "seed.txt")
        with open(src_path, "w", encoding="utf-8") as handle:
            handle.write("seed\n")
        assert wait_for(lambda: window.file_model.index(src_path).isValid(), 2.0)

        select_project_path(src_path)
        assert window.copy_project_selection()
        assert window.paste_project_clipboard(project_tmp)
        pasted_path = os.path.join(project_tmp, "seed copy.txt")
        assert os.path.exists(pasted_path)
        key_click(window.tree_files, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert not os.path.exists(pasted_path)

        rename_path = os.path.join(project_tmp, "rename_me.txt")
        with open(rename_path, "w", encoding="utf-8") as handle:
            handle.write("rename\n")
        assert wait_for(lambda: window.file_model.index(rename_path).isValid(), 2.0)

        real_input_dialog = editor_management_mixins.QInputDialog
        real_message_box = editor_management_mixins.QMessageBox

        class FakeInputDialog:
            @staticmethod
            def getText(*_args, **_kwargs):
                return "renamed.txt", True

        class FakeMessageBox:
            StandardButton = real_message_box.StandardButton

            @staticmethod
            def question(*_args, **_kwargs):
                return real_message_box.StandardButton.Yes

            @staticmethod
            def warning(*_args, **_kwargs):
                return None

            @staticmethod
            def critical(*_args, **_kwargs):
                return None

        try:
            editor_management_mixins.QInputDialog = FakeInputDialog
            editor_management_mixins.QMessageBox = FakeMessageBox

            select_project_path(rename_path)
            assert window.rename_project_selection()
            renamed_path = os.path.join(project_tmp, "renamed.txt")
            assert os.path.exists(renamed_path)
            assert not os.path.exists(rename_path)
            key_click(window.tree_files, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
            assert os.path.exists(rename_path)
            assert not os.path.exists(renamed_path)

            delete_path = os.path.join(project_tmp, "delete_me.txt")
            with open(delete_path, "w", encoding="utf-8") as handle:
                handle.write("delete\n")
            assert wait_for(lambda: window.file_model.index(delete_path).isValid(), 2.0)
            select_project_path(delete_path)
            assert window.delete_project_selection()
            assert not os.path.exists(delete_path)
            key_click(window.tree_files, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
            assert os.path.exists(delete_path)
            with open(delete_path, "r", encoding="utf-8") as handle:
                assert handle.read() == "delete\n"
        finally:
            editor_management_mixins.QInputDialog = real_input_dialog
            editor_management_mixins.QMessageBox = real_message_box
            window.cleanup_project_undo_history()

    with tempfile.TemporaryDirectory() as tmp_dir:
        source_path = os.path.join(tmp_dir, "floating_editor.c")
        with open(source_path, "w", encoding="utf-8") as handle:
            handle.write("int main(void) { return 0; }\n")
        window.open_file_in_tab(source_path)
        app.processEvents()
        editor = window.active_code_editor()
        assert editor is not None and window.tab_files.get(editor) == source_path
        source_pane = window.find_editor_pane(editor)
        assert source_pane is not None
        editor.setFocus()
        app.processEvents()
        shortcut_before = editor.toPlainText()
        cursor = editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        editor.setTextCursor(cursor)
        cursor.insertText("\nint shortcut_value = 7;")
        shortcut_after = editor.toPlainText()
        assert shortcut_after != shortcut_before
        send_key(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert editor.toPlainText() == shortcut_before
        send_key(editor, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        assert editor.toPlainText() == shortcut_after
        send_key(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert editor.toPlainText() == shortcut_before
        send_key(
            editor,
            Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )
        assert editor.toPlainText() == shortcut_after
        send_key(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        assert editor.textCursor().hasSelection()
        assert len(editor.textCursor().selectedText()) >= len(shortcut_after)
        completion_requests = []
        editor.sig_completion_requested.connect(
            lambda _editor, trigger, manual: completion_requests.append((trigger, manual))
        )
        send_key(editor, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
        assert completion_requests and completion_requests[-1] == ("", True)
        cursor = editor.textCursor()
        cursor.clearSelection()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        editor.setTextCursor(cursor)
        cursor.insertText("\nsho")
        editor.setTextCursor(cursor)
        completion_end = editor.textCursor().position()
        assert editor.show_completion_items([
            {
                "label": "shortcut_value",
                "kind_text": "variable",
                "detail": "int",
                "insert_text": "shortcut_value",
                "replace_start": completion_end - 3,
                "replace_end": completion_end,
            }
        ], manual=True)
        assert editor.completion_popup_visible()
        assert isinstance(editor._completion_view.itemDelegate(), CompletionItemDelegate)
        assert editor._completion_model.item(0).data(Qt.ItemDataRole.EditRole) == "shortcut_value"
        assert editor._completion_model.item(0).data(Qt.ItemDataRole.UserRole)["detail"] == "int"
        send_key(editor, Qt.Key.Key_Return)
        assert "shortcut_value" in editor.toPlainText()

        window.move_editor_tab_to_zone(source_pane, editor, "floating")
        app.processEvents()
        assert len(window.editor_floating_dialogs) == 1
        editor_dialog = window.editor_floating_dialogs[-1]
        assert getattr(editor_dialog, "editor", None) is editor
        editor.setFocus()
        app.processEvents()
        assert window.active_code_editor() is editor
        found = editor.document().find("main")
        assert not found.isNull()
        editor.setTextCursor(found)
        editor.centerCursor()
        app.processEvents()
        inside_word = found
        inside_word.setPosition(found.selectionStart() + 1)
        hover_pos = editor.cursorRect(inside_word).center()
        editor.update_jump_hover(hover_pos, Qt.KeyboardModifier.ControlModifier)
        app.processEvents()
        assert editor._jump_hover_range is not None
        assert editor.viewport().cursor().shape() == Qt.CursorShape.PointingHandCursor
        editor.clear_jump_hover()
        app.processEvents()
        assert editor._jump_hover_range is None
        editor.appendPlainText("int floating_smoke = 1;")
        assert editor.document().isModified()
        window.save_current_file()
        with open(source_path, "r", encoding="utf-8") as handle:
            assert "floating_smoke" in handle.read()
        assert wait_for(
            lambda: window._editor_watch_key(source_path) not in window._editor_internal_save_paths,
            2.0,
        )
        external_text = "int main(void) { return 1; }\n// external update\n"
        with open(source_path, "w", encoding="utf-8") as handle:
            handle.write(external_text)
        assert wait_for(lambda: editor.toPlainText() == external_text, 3.0)
        assert wait_for(lambda: not editor.document().isModified(), 1.0)
        editor_dialog.dock_back()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        assert len(window.editor_floating_dialogs) == 0
        assert window.find_editor_pane(editor) is not None
        source_pane = window.find_editor_pane(editor)
        window.move_editor_tab_to_zone(source_pane, editor, "floating")
        app.processEvents()
        editor_dialog = window.editor_floating_dialogs[-1]
        editor_dialog.close()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        assert len(window.editor_floating_dialogs) == 0
        assert editor not in window.tab_files

    if os.name == "nt":
        window.terminal_panel.clear_terminal()
        cn = chr(0x4e2d) + chr(0x6587)
        window.terminal_panel._insert_text(f"echo {cn}")
        window.terminal_panel._submit_input()
        assert wait_for(
            lambda: window.terminal_panel.output.toPlainText().count(cn) >= 2,
            12.0,
        ), window.terminal_panel.output.toPlainText()

    scope_window = ScopeWindow(queue.Queue(), queue.Queue(), window.is_dark_mode, session_id=1)
    scope_window.show()
    app.processEvents()
    scope_window.on_symbols_updated({
        0x20000000: {"name": "scope_a", "size": 4, "type_name": "float"},
        0x20000004: {"name": "scope_b", "size": 4, "type_name": "float"},
    })
    app.processEvents()
    assert scope_window.tbl_symbols.columnCount() == 7
    assert scope_window.tbl_symbols.rowCount() == 2
    show_item = scope_window.tbl_symbols.item(0, 0)
    assert show_item is not None
    show_addr = show_item.data(Qt.ItemDataRole.UserRole)
    show_item.setCheckState(Qt.CheckState.Unchecked)
    app.processEvents()
    assert not scope_window.scope.is_curve_visible(show_addr)
    scope_window.scope.add_data_batch([
        (1.0, {0x20000000: 1.0, 0x20000004: 2.0}),
        (1.001, {0x20000000: 3.0, 0x20000004: 4.0}),
    ])
    hidden_view = scope_window.scope._build_view_state()
    assert show_addr in scope_window.scope.curves
    assert len(scope_window.scope.curves[show_addr]) == 2
    assert hidden_view is not None and show_addr not in hidden_view["visible_data"]
    show_item.setCheckState(Qt.CheckState.Checked)
    app.processEvents()
    assert scope_window.scope.is_curve_visible(show_addr)
    shown_view = scope_window.scope._build_view_state()
    assert shown_view is not None and show_addr in shown_view["visible_data"]
    assert shown_view["visible_data"][show_addr][-1] == 3.0
    scope_window.close()
    app.processEvents()

    window.close()
    app.processEvents()
    print("ui smoke ok")


if __name__ == "__main__":
    main()
