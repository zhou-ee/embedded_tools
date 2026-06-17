import os
import sys
import unittest


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from ui.clangd_mixins import ClangdIntegrationMixin
from ui.code_editor import CCppHighlighter, CMakeHighlighter, CodeEditor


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

    def test_cpp_highlighter_is_immediate_and_semantic_overlay_works(self):
        editor = CodeEditor()
        editor.setPlainText(
            'int main(void) { return 0; }\n'
            '#include "main.h"\n'
            'while (1) {}\n'
            'if (1) {}\n'
            '__attribute__((weak)) void Default_Handler(void) {}\n'
            'int weak = 0;\n'
        )
        highlighter = CCppHighlighter(editor.document())
        highlighter.rehighlight()
        self.app.processEvents()

        block = editor.document().firstBlock()
        block_text = block.text()
        line0_formats = block.layout().formats()
        self.assertTrue(any(block_text[item.start:item.start + item.length] == "int" for item in line0_formats))
        self.assertTrue(any(block_text[item.start:item.start + item.length] == "void" for item in line0_formats))
        self.assertTrue(any(block_text[item.start:item.start + item.length] == "return" for item in line0_formats))
        self.assertTrue(any(block_text[item.start:item.start + item.length] == "0" for item in line0_formats))

        include_block = editor.document().findBlockByLineNumber(1)
        include_text = include_block.text()
        include_formats = include_block.layout().formats()
        self.assertTrue(any(include_text[item.start:item.start + item.length] == "#include" for item in include_formats))
        self.assertTrue(any(include_text[item.start:item.start + item.length] == '"main.h"' for item in include_formats))

        while_block = editor.document().findBlockByLineNumber(2)
        while_text = while_block.text()
        while_formats = while_block.layout().formats()
        self.assertTrue(any(while_text[item.start:item.start + item.length] == "while" for item in while_formats))
        self.assertTrue(any(while_text[item.start:item.start + item.length] == "1" for item in while_formats))

        if_block = editor.document().findBlockByLineNumber(3)
        if_text = if_block.text()
        if_formats = if_block.layout().formats()
        self.assertTrue(any(if_text[item.start:item.start + item.length] == "if" for item in if_formats))
        self.assertTrue(any(if_text[item.start:item.start + item.length] == "1" for item in if_formats))

        attribute_block = editor.document().findBlockByLineNumber(4)
        attribute_text = attribute_block.text()
        attribute_formats = attribute_block.layout().formats()
        self.assertTrue(any(
            attribute_text[item.start:item.start + item.length] == "__attribute__"
            for item in attribute_formats
        ))
        self.assertTrue(any(
            attribute_text[item.start:item.start + item.length] == "weak"
            for item in attribute_formats
        ))

        weak_variable_block = editor.document().findBlockByLineNumber(5)
        weak_variable_text = weak_variable_block.text()
        weak_variable_formats = weak_variable_block.layout().formats()
        self.assertFalse(any(
            weak_variable_text[item.start:item.start + item.length] == "weak"
            for item in weak_variable_formats
        ))

        highlighter.set_semantic_tokens([
            {"line": 0, "start": 4, "length": 4, "type": "function"}
        ])
        self.app.processEvents()
        line0_formats = block.layout().formats()
        self.assertTrue(any(item.start == 4 and item.length == 4 for item in line0_formats))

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

    def test_completion_additional_text_edits_keep_include_newline(self):
        editor = CodeEditor()
        editor.setPlainText("int main(void) {\n    Vec\n}\n")
        decoder = _ClangdDecoder()

        items = decoder._decode_completion_items(editor, [{
            "label": "Vector3",
            "textEdit": {
                "range": {
                    "start": {"line": 1, "character": 4},
                    "end": {"line": 1, "character": 7},
                },
                "newText": "Vector3",
            },
            "additionalTextEdits": [{
                "range": {
                    "start": {"line": 0, "character": 0},
                    "end": {"line": 0, "character": 0},
                },
                "newText": "#include <vector3.h>\n",
            }],
        }])

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["additional_text_edits"][0]["text"], "#include <vector3.h>\n")
        editor.apply_completion_item(items[0])
        self.assertTrue(editor.toPlainText().startswith("#include <vector3.h>\nint main"))
        self.assertIn("    Vector3\n", editor.toPlainText())
        cursor = editor.textCursor()
        self.assertEqual(cursor.block().text()[cursor.position() - cursor.block().position() - len("Vector3"):cursor.position() - cursor.block().position()], "Vector3")

    def test_cmake_highlighter_formats_common_syntax(self):
        editor = CodeEditor()
        editor.setPlainText(
            'cmake_minimum_required(VERSION 3.22)\n'
            'project(${PROJECT_NAME} LANGUAGES C CXX ASM)\n'
            'set(SOURCES "main.c" ${EXTRA_SRC}) # comment\n'
            'if(TARGET my_app)\n'
            'endif()\n'
        )
        highlighter = CMakeHighlighter(editor.document())
        highlighter.rehighlight()
        self.app.processEvents()

        def formatted_tokens(line):
            block = editor.document().findBlockByLineNumber(line)
            return [
                block.text()[item.start:item.start + item.length]
                for item in block.layout().formats()
            ]

        self.assertIn("cmake_minimum_required", formatted_tokens(0))
        self.assertIn("VERSION", formatted_tokens(0))
        self.assertIn("3.22", formatted_tokens(0))
        self.assertIn("project", formatted_tokens(1))
        self.assertIn("${PROJECT_NAME}", formatted_tokens(1))
        self.assertIn("LANGUAGES", formatted_tokens(1))
        self.assertIn("set", formatted_tokens(2))
        self.assertIn('"main.c"', formatted_tokens(2))
        self.assertIn("${EXTRA_SRC}", formatted_tokens(2))
        self.assertIn("# comment", formatted_tokens(2))
        self.assertIn("if", formatted_tokens(3))
        self.assertIn("TARGET", formatted_tokens(3))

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
