import argparse
import os
import sys


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def main():
    parser = argparse.ArgumentParser(description="Run a headless UI smoke test.")
    parser.add_argument("--project", default="", help="Optional project directory to attach to the UI.")
    args = parser.parse_args()

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PyQt6.QtWidgets import QApplication
    from ui.project_tree import ProjectFileIconProvider
    from ui.terminal_panel import TerminalPanel
    from ui.window import DebuggerWindow

    app = QApplication.instance() or QApplication(sys.argv)
    window = DebuggerWindow()
    window.show()
    app.processEvents()

    assert isinstance(window.file_model.iconProvider(), ProjectFileIconProvider)
    assert isinstance(window.terminal_panel, TerminalPanel)
    assert any(pane.indexOf(window.terminal_panel) >= 0 for pane in window.debug_panes)

    if args.project:
        project = os.path.normpath(args.project)
        window.project_dir = project
        window.file_model.setRootPath(project)
        window.tree_files.setRootIndex(window.file_model.index(project))
        window.terminal_panel.set_working_directory(project)
        app.processEvents()
        assert window.terminal_panel.cwd == project

    window.close()
    app.processEvents()
    print("ui smoke ok")


if __name__ == "__main__":
    main()
