import html
import os

from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QDialog, QMessageBox

from core.clang_tools import find_clang_format, find_clang_tidy, format_source_text
from core.clangd_client import is_cpp_source
from core.editor_preferences import save_editor_preferences
from ui.preferences_dialog import PreferencesDialog


class CodeQualityMixin:
    def open_preferences_dialog(self):
        dialog = PreferencesDialog(self.editor_preferences, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.editor_preferences = dialog.result_preferences()
        save_editor_preferences(self.editor_preferences)
        self.apply_editor_preferences()
        self.statusBar().showMessage("Settings saved.", 1800)

    def apply_editor_preferences(self):
        if hasattr(self, "on_clangd_preferences_changed"):
            self.on_clangd_preferences_changed()
        self.refresh_code_quality_actions()

    def refresh_code_quality_actions(self):
        fmt_available = bool(find_clang_format())
        tidy_available = bool(find_clang_tidy())
        if hasattr(self, "btn_format"):
            self.btn_format.setEnabled(bool(getattr(self.editor_preferences, "clang_format_enabled", True)) and fmt_available)
        tooltip = []
        tooltip.append("clang-format: ready" if fmt_available else "clang-format: not found")
        tooltip.append("clang-tidy: ready" if tidy_available else "clang-tidy: not found")
        if hasattr(self, "btn_settings"):
            self.btn_settings.setToolTip("Settings\n" + "\n".join(tooltip))

    def should_format_editor_on_save(self, editor):
        preferences = getattr(self, "editor_preferences", None)
        if not preferences:
            return False
        path = self.tab_files.get(editor, "")
        return (
            bool(preferences.clang_format_enabled)
            and bool(preferences.format_on_save)
            and is_cpp_source(path)
        )

    def format_editor_before_save(self, editor):
        if self.should_format_editor_on_save(editor):
            return self.format_editor(editor, show_status=False, quiet=True)
        return True

    def format_current_file(self):
        editor = self.active_code_editor()
        if not editor:
            self.statusBar().showMessage("Open a C/C++ file before formatting.", 1800)
            return False
        return self.format_editor(editor, show_status=True, quiet=False)

    def format_editor(self, editor, show_status=True, quiet=False):
        path = self.tab_files.get(editor, "")
        preferences = getattr(self, "editor_preferences", None)
        if not path or not is_cpp_source(path):
            if show_status:
                self.statusBar().showMessage("clang-format supports C/C++ source files.", 1800)
            return False
        if preferences is not None and not bool(getattr(preferences, "clang_format_enabled", True)):
            if show_status:
                self.statusBar().showMessage("clang-format is disabled in Settings.", 1800)
            return False

        fallback_style = getattr(preferences, "clang_format_fallback_style", "LLVM") if preferences else "LLVM"
        original = editor.toPlainText()
        ok, formatted, message = format_source_text(path, original, fallback_style=fallback_style)
        if not ok:
            if not quiet:
                QMessageBox.warning(self, "clang-format", message)
            self.append_log(
                f"<span style='color:#e06c75'>[clang-format] {html.escape(os.path.basename(path))}: "
                f"{html.escape(message)}</span><br>"
            )
            return False

        if formatted != original:
            cursor = editor.textCursor()
            position = cursor.position()
            anchor = cursor.anchor()
            cursor.beginEditBlock()
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.insertText(formatted)
            cursor.endEditBlock()
            limit = max(0, len(formatted))
            cursor.setPosition(min(anchor, limit))
            cursor.setPosition(min(position, limit), QTextCursor.MoveMode.KeepAnchor)
            editor.setTextCursor(cursor)
            if show_status:
                self.statusBar().showMessage("Formatted with clang-format.", 1800)
        elif show_status:
            self.statusBar().showMessage("File already matches clang-format.", 1800)
        return True
