import multiprocessing
from queue import Empty
from PyQt6.QtWidgets import (
    QMessageBox, QDialog
)
from PyQt6.QtCore import QSettings



class SourceBootstrapMixin:
    def _target_button_text(self):
        return f"Target: {self.target_type}" if self.target_type else "Target: Auto"

    def _set_target_type(self, target_type, save=True, announce=True):
        self.target_type = str(target_type or "").strip()
        if hasattr(self, "btn_target"):
            self.btn_target.setText(self._target_button_text())
        if save:
            QSettings("MyDebugger", "Config").setValue("target_type", self.target_type)
            self.save_project_settings()
        if announce and self.cb_backend.currentText() == "PyOCD" and self.engine and self.engine.isRunning():
            self.statusBar().showMessage(
                "PyOCD target updated. Restart Monitor to apply it to the active session.",
                4000
            )

    def _select_pyocd_target(self):
        from ui.pyocd_targets import PyOCDTargetDialog

        dialog = PyOCDTargetDialog(current_target=self.target_type, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._set_target_type(dialog.selected_target())
            return True
        return False

    def _ensure_pyocd_debug_target(self, action_name):
        if self.cb_backend.currentText() != "PyOCD":
            return True
        if self.target_type:
            return True

        reply = QMessageBox.question(
            self,
            "PyOCD Target Required",
            f"PyOCD usually needs an explicit target for {action_name}.\nSelect one now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            if self._select_pyocd_target() and self.target_type:
                return True
            QMessageBox.warning(
                self,
                "PyOCD Target Required",
                "Please choose a specific PyOCD target before using debug controls."
            )
            return False
        return False

    def _drain_queue(self, q, max_items=5000):
        if q is None:
            return
        for _ in range(max_items):
            try:
                q.get_nowait()
            except Empty:
                break
            except Exception:
                break

    def _reset_scope_ipc(self):
        if self.scope_process and self.scope_process.is_alive():
            return
        self._drain_queue(self.scope_data_queue)
        self._drain_queue(self.scope_cmd_queue)
        self.scope_data_queue = multiprocessing.Queue()
        self.scope_cmd_queue = multiprocessing.Queue()

    def _next_scope_session_id(self):
        self.scope_session_id += 1
        return self.scope_session_id

    def _scope_message_parts(self, message):
        if not isinstance(message, tuple) or not message:
            return None, None, None
        cmd = message[0]
        if len(message) == 2:
            return cmd, None, message[1]
        if len(message) >= 3:
            return cmd, message[1], message[2]
        return cmd, None, None

    def _scope_session_matches(self, session_id):
        if session_id is None:
            return True
        try:
            return int(session_id) == int(self.scope_session_id)
        except (TypeError, ValueError):
            return False

    def _sync_scope_window(self, session_id=None):
        if session_id is None:
            session_id = self.scope_session_id
        if session_id != self.scope_session_id:
            return
        if not self.scope_process or not self.scope_process.is_alive():
            return
        self._push_scope_symbols(session_id)
        if self.scope_data_queue is not None:
            self.scope_data_queue.put(('THEME', int(session_id), self.is_dark_mode))

    def _invalidate_scope_session(self):
        self.scope_session_id = self._next_scope_session_id()
