from dataclasses import dataclass

from PyQt6.QtCore import QSettings


DEFAULT_TIDY_CHECKS = "clang-analyzer-*,bugprone-*,performance-*"
DEFAULT_FORMAT_STYLE = "LLVM"


@dataclass
class EditorPreferences:
    diagnostics_enabled: bool = True
    clang_tidy_enabled: bool = True
    clang_tidy_checks: str = DEFAULT_TIDY_CHECKS
    clang_format_enabled: bool = True
    format_on_save: bool = False
    clang_format_fallback_style: str = DEFAULT_FORMAT_STYLE

    def as_dict(self):
        return {
            "diagnostics_enabled": self.diagnostics_enabled,
            "clang_tidy_enabled": self.clang_tidy_enabled,
            "clang_tidy_checks": self.clang_tidy_checks,
            "clang_format_enabled": self.clang_format_enabled,
            "format_on_save": self.format_on_save,
            "clang_format_fallback_style": self.clang_format_fallback_style,
        }


def _bool_value(value, default=False):
    if value is None:
        return bool(default)
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return bool(default)


def load_editor_preferences():
    settings = QSettings("MyDebugger", "Config")
    settings.beginGroup("editor_preferences")
    try:
        return EditorPreferences(
            diagnostics_enabled=_bool_value(settings.value("diagnostics_enabled"), True),
            clang_tidy_enabled=_bool_value(settings.value("clang_tidy_enabled"), True),
            clang_tidy_checks=str(settings.value("clang_tidy_checks", DEFAULT_TIDY_CHECKS) or DEFAULT_TIDY_CHECKS),
            clang_format_enabled=_bool_value(settings.value("clang_format_enabled"), True),
            format_on_save=_bool_value(settings.value("format_on_save"), False),
            clang_format_fallback_style=str(
                settings.value("clang_format_fallback_style", DEFAULT_FORMAT_STYLE) or DEFAULT_FORMAT_STYLE
            ),
        )
    finally:
        settings.endGroup()


def save_editor_preferences(preferences):
    settings = QSettings("MyDebugger", "Config")
    settings.beginGroup("editor_preferences")
    try:
        for key, value in preferences.as_dict().items():
            settings.setValue(key, value)
    finally:
        settings.endGroup()
