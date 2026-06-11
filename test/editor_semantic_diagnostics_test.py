import os
import sys
import unittest


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from ui.clangd_mixins import ClangdIntegrationMixin
from ui.code_editor import CCppHighlighter, CodeEditor


class _ClangdDecoder(ClangdIntegrationMixin):
    pass


class _DiagnosticsReceiver(ClangdIntegrationMixin):
    def __init__(self, editor, path):
        self.editor = editor
        self.path = os.path.normpath(path)

    def find_open_editor_exact(self, path):
        return self.editor if os.path.normpath(path) == self.path else None


class EditorSemanticDiagnosticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_cpp_highlighter_is_semantic_only(self):
        editor = CodeEditor()
        editor.setPlainText("int main(void) { return 0; }\n")
        highlighter = CCppHighlighter(editor.document())
        highlighter.rehighlight()
        self.app.processEvents()

        block = editor.document().firstBlock()
        self.assertEqual(block.layout().formats(), [])

        highlighter.set_semantic_tokens([
            {"line": 0, "start": 4, "length": 4, "type": "function"}
        ])
        self.app.processEvents()
        formats = block.layout().formats()
        self.assertTrue(any(item.start == 4 and item.length == 4 for item in formats))

    def test_zero_width_diagnostic_expands_to_visible_token(self):
        editor = CodeEditor()
        editor.setPlainText("int main(void)\n{\n    return 0\n}\n")
        decoder = _ClangdDecoder()

        diagnostics = decoder._decode_lsp_diagnostics(editor, [{
            "range": {
                "start": {"line": 2, "character": 12},
                "end": {"line": 2, "character": 12},
            },
            "severity": 1,
            "message": "expected ';' after return statement",
            "source": "clang",
        }])

        self.assertEqual(len(diagnostics), 1)
        diagnostic = diagnostics[0]
        highlighted = editor.toPlainText()[diagnostic["start"]:diagnostic["start"] + diagnostic["length"]]
        self.assertEqual(highlighted, "0")
        self.assertEqual(diagnostic["lsp_length"], 0)

    def test_stale_versioned_diagnostics_are_ignored(self):
        editor = CodeEditor()
        editor.setPlainText("int main(void) { return 0; }\n")
        editor._clangd_version = 4
        receiver = _DiagnosticsReceiver(editor, r"C:\project\main.c")

        receiver.on_clangd_diagnostics_result({
            "path": r"C:\project\main.c",
            "version": 3,
            "diagnostics": [{
                "range": {
                    "start": {"line": 0, "character": 0},
                    "end": {"line": 0, "character": 3},
                },
                "severity": 1,
                "message": "stale",
            }],
        })
        self.assertEqual(editor.diagnostic_ranges, [])

        receiver.on_clangd_diagnostics_result({
            "path": r"C:\project\main.c",
            "version": 4,
            "diagnostics": [{
                "range": {
                    "start": {"line": 0, "character": 0},
                    "end": {"line": 0, "character": 3},
                },
                "severity": 1,
                "message": "current",
            }],
        })
        self.assertEqual(len(editor.diagnostic_ranges), 1)
        self.assertEqual(editor.diagnostic_ranges[0]["message"], "current")


if __name__ == "__main__":
    unittest.main()
