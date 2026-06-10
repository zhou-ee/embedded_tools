from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from core.clang_tools import find_clang_format, find_clang_tidy
from core.editor_preferences import (
    DEFAULT_FORMAT_STYLE,
    DEFAULT_TIDY_CHECKS,
    EditorPreferences,
)


FORMAT_STYLES = ["LLVM", "Google", "Chromium", "Microsoft", "Mozilla", "WebKit", "GNU"]


class PreferencesDialog(QDialog):
    def __init__(self, preferences, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(520)
        self.preferences = preferences

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        diagnostics_group = QGroupBox("Code Analysis")
        diagnostics_layout = QFormLayout(diagnostics_group)
        self.chk_diagnostics = QCheckBox("Enable clangd diagnostics")
        self.chk_diagnostics.setChecked(bool(preferences.diagnostics_enabled))
        diagnostics_layout.addRow(self.chk_diagnostics)

        self.chk_tidy = QCheckBox("Enable clang-tidy")
        self.chk_tidy.setChecked(bool(preferences.clang_tidy_enabled))
        diagnostics_layout.addRow(self.chk_tidy)

        self.le_tidy_checks = QLineEdit()
        self.le_tidy_checks.setText(preferences.clang_tidy_checks or DEFAULT_TIDY_CHECKS)
        self.le_tidy_checks.setPlaceholderText(DEFAULT_TIDY_CHECKS)
        diagnostics_layout.addRow("clang-tidy checks:", self.le_tidy_checks)

        tidy_path = find_clang_tidy() or "Not found"
        self.lbl_tidy_path = QLabel(tidy_path)
        self.lbl_tidy_path.setTextInteractionFlags(self.lbl_tidy_path.textInteractionFlags())
        diagnostics_layout.addRow("clang-tidy:", self.lbl_tidy_path)
        layout.addWidget(diagnostics_group)

        format_group = QGroupBox("Formatting")
        format_layout = QFormLayout(format_group)
        self.chk_format = QCheckBox("Enable clang-format")
        self.chk_format.setChecked(bool(preferences.clang_format_enabled))
        format_layout.addRow(self.chk_format)

        self.chk_format_on_save = QCheckBox("Format on save")
        self.chk_format_on_save.setChecked(bool(preferences.format_on_save))
        format_layout.addRow(self.chk_format_on_save)

        self.cb_style = QComboBox()
        self.cb_style.addItems(FORMAT_STYLES)
        current_style = preferences.clang_format_fallback_style or DEFAULT_FORMAT_STYLE
        if current_style not in FORMAT_STYLES:
            self.cb_style.addItem(current_style)
        self.cb_style.setCurrentText(current_style)
        format_layout.addRow("Fallback style:", self.cb_style)

        format_path = find_clang_format() or "Not found"
        self.lbl_format_path = QLabel(format_path)
        self.lbl_format_path.setTextInteractionFlags(self.lbl_format_path.textInteractionFlags())
        format_layout.addRow("clang-format:", self.lbl_format_path)

        note = QLabel("Project .clang-format files are used automatically; fallback style applies when none is found.")
        note.setWordWrap(True)
        format_layout.addRow(note)
        layout.addWidget(format_group)

        button_row = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.btn_defaults = QPushButton("Restore Defaults")
        button_row.addButton(self.btn_defaults, QDialogButtonBox.ButtonRole.ResetRole)
        self.btn_defaults.clicked.connect(self.restore_defaults)
        button_row.accepted.connect(self.accept)
        button_row.rejected.connect(self.reject)
        layout.addWidget(button_row)

    def restore_defaults(self):
        self.chk_diagnostics.setChecked(True)
        self.chk_tidy.setChecked(True)
        self.le_tidy_checks.setText(DEFAULT_TIDY_CHECKS)
        self.chk_format.setChecked(True)
        self.chk_format_on_save.setChecked(False)
        self.cb_style.setCurrentText(DEFAULT_FORMAT_STYLE)

    def result_preferences(self):
        return EditorPreferences(
            diagnostics_enabled=self.chk_diagnostics.isChecked(),
            clang_tidy_enabled=self.chk_tidy.isChecked(),
            clang_tidy_checks=self.le_tidy_checks.text().strip() or DEFAULT_TIDY_CHECKS,
            clang_format_enabled=self.chk_format.isChecked(),
            format_on_save=self.chk_format_on_save.isChecked(),
            clang_format_fallback_style=self.cb_style.currentText().strip() or DEFAULT_FORMAT_STYLE,
        )
