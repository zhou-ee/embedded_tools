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

    from PyQt6.QtCore import QCoreApplication, QEvent, Qt
    from PyQt6.QtGui import QTextCursor
    from PyQt6.QtWidgets import QApplication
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
    terminal_dialog.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    assert len(window.debug_floating_dialogs) == 0
    assert window.activate_debug_widget(window.terminal_panel)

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
        window.move_editor_tab_to_zone(source_pane, editor, "floating")
        app.processEvents()
        assert len(window.editor_floating_dialogs) == 1
        editor_dialog = window.editor_floating_dialogs[-1]
        assert getattr(editor_dialog, "editor", None) is editor
        editor.setFocus()
        app.processEvents()
        assert window.active_code_editor() is editor
        editor.appendPlainText("int floating_smoke = 1;")
        assert editor.document().isModified()
        window.save_current_file()
        with open(source_path, "r", encoding="utf-8") as handle:
            assert "floating_smoke" in handle.read()
        editor_dialog.close()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        assert len(window.editor_floating_dialogs) == 0
        assert window.find_editor_pane(editor) is not None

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
