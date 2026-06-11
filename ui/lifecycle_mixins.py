import os
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QSettings

from ui.theme_manager import ThemeManager

class LifecycleMixin:
    # ----------------- 配置与主题 -----------------
    def load_settings(self):
        s = QSettings("MyDebugger", "Config")
        t = s.value("target_type")
        self._set_target_type(t, save=False)
        try:
            self.set_editor_font_size(int(s.value("editor_font_size", self.editor_font_size)), save=False)
        except (TypeError, ValueError):
            self.set_editor_font_size(10, save=False)
        preset = self.load_app_preset_settings() if hasattr(self, "load_app_preset_settings") else {}
        last_project = str(preset.get("last_project_dir", "") or "").strip() if isinstance(preset, dict) else ""
        if last_project and os.path.isdir(last_project) and hasattr(self, "open_project_folder"):
            self.open_project_folder(last_project, load_symbols=True, load_svd=True)
            return
        if hasattr(self, "scan_cfg_files"):
            self.scan_cfg_files(load_svd=True)
        if preset and hasattr(self, "apply_preset_settings"):
            self._settings_loading = True
            try:
                self.apply_preset_settings(preset)
            finally:
                self._settings_loading = False

    def showEvent(self, event):
        super().showEvent(event)
        ThemeManager.update_title_bar(self, self.is_dark_mode)

    def toggle_theme(self):
        self.is_dark_mode = not self.is_dark_mode
        self.apply_theme()

    def apply_theme(self):
        ThemeManager.apply_theme(self, self.is_dark_mode)
        self.refresh_window_icons()
        self.tree_watch.viewport().update()
        for editor in self.iter_open_editors():
            if hasattr(editor, "refresh_theme"):
                editor.refresh_theme()
        if self.scope_process and self.scope_process.is_alive() and self.scope_data_queue is not None:
            self.scope_data_queue.put(('THEME', int(self.scope_session_id), self.is_dark_mode))

    def closeEvent(self, e):
        self._closing = True
        app = QApplication.instance()
        if app:
            app.removeEventFilter(self)
        if self.engine:
            self.engine.stop_engine()
            self.engine.wait(1000)
        for z_eng in self._zombie_engines: z_eng.wait(1000)
        
        if self.flash_worker and self.flash_worker.isRunning():
            if hasattr(self.flash_worker, "stop"):
                self.flash_worker.stop()
            self.flash_worker.wait(1000)
            if self.flash_worker.isRunning():
                self.flash_worker.terminate()
                self.flash_worker.wait(1000)
            
        if self.build_worker and self.build_worker.isRunning():
            self.build_worker.terminate()
            self.build_worker.wait(1000)

        if hasattr(self, "terminal_panel"):
            self.terminal_panel.stop_shell()

        if hasattr(self, "stop_clangd"):
            self.stop_clangd()

        if hasattr(self, "cleanup_project_undo_history"):
            self.cleanup_project_undo_history()

        if self.scope_process and self.scope_process.is_alive():
            self.scope_process.terminate()
            self.scope_process.join(0.5)

        for dialog in list(getattr(self, "debug_floating_dialogs", [])):
            try:
                dialog._restoring = True
                dialog.close()
            except Exception:
                pass
        for dialog in list(getattr(self, "editor_floating_dialogs", [])):
            try:
                dialog._restoring = True
                dialog.close()
            except Exception:
                pass
        for dialog in list(getattr(self, "tool_floating_dialogs", [])):
            try:
                dialog._restoring = True
                dialog.close()
            except Exception:
                pass

        e.accept()

