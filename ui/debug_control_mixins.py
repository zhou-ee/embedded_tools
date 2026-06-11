import html
import os
import time
from datetime import datetime
from PyQt6.QtWidgets import (
    QFileDialog, QMessageBox, QInputDialog
)
from PyQt6.QtCore import QTimer

from core.watch_expressions import (
    build_watch_address_index,
    is_scoped_symbol_name,
    normalize_watch_expression,
    parse_watch_address_expression,
    resolve_watch_member_expression,
    validate_watch_expression,
)


class DebugControlMixin:
    # ----------------- 调试控制命令 -----------------
    def select_target(self):
        if self.cb_backend.currentText() == "PyOCD":
            if self._select_pyocd_target():
                return
        text, ok = QInputDialog.getText(
            self, "Target Chip Selection",
            "Enter Chip Type (e.g. stm32g431):\nLeave empty for auto/default.",
            text=self.target_type
        )
        if ok:
            self._set_target_type(text)

    def _monitor_log_level_for_status(self, message):
        text = str(message or "").strip().lower()
        if any(token in text for token in ("failed", "error", "crash", "not connected")):
            return "ERROR"
        if any(token in text for token in ("lost connection", "waiting", "cannot", "skipped")):
            return "WARN"
        if any(token in text for token in ("connected", "complete", "halted", "running", "resumed")):
            return "OK"
        return "INFO"

    def _log_monitor_event(self, level, message, activate=False):
        text = str(message or "").strip()
        if not text:
            return

        now = time.monotonic()
        key = (str(level or "INFO").upper(), text)
        lower_text = text.lower()
        throttle = 5.0 if lower_text.startswith(("lost connection", "waiting for backend")) else 0.5
        cache = getattr(self, "_monitor_log_times", None)
        if cache is None:
            cache = {}
            self._monitor_log_times = cache
        if now - cache.get(key, 0.0) < throttle:
            return
        cache[key] = now

        if activate and hasattr(self, "txt_log"):
            self.show_debug_tool_window()
            self.activate_debug_widget(self.txt_log)

        colors = {
            "INFO": "#61afef",
            "OK": "#98c379",
            "WARN": "#e5c07b",
            "ERROR": "#e06c75",
        }
        level = str(level or "INFO").upper()
        color = colors.get(level, colors["INFO"])
        timestamp = datetime.now().strftime("%H:%M:%S")
        safe_text = html.escape(text).replace("\n", "<br>&nbsp;&nbsp;&nbsp;&nbsp;")
        self.append_log(
            f"<span style='color:#5c6370;'>[{timestamp}]</span> "
            f"<span style='color:{color}; font-weight:bold;'>[{level}]</span> "
            f"<span style='color:#abb2bf;'>[Monitor]</span> {safe_text}<br>"
        )

    def _log_monitor_config(self, config):
        backend = str(config.get("backend", "") or "unknown").upper()
        target = str(config.get("target_type", "") or "Auto")
        self._log_monitor_event("INFO", f"Backend: {backend}")
        self._log_monitor_event("INFO", f"Target: {target}")

        if backend == "OPENOCD":
            cfg_file = str(config.get("cfg_file", "") or "")
            openocd_path = str(config.get("openocd_path", "") or "")
            self._log_monitor_event("INFO", f"OpenOCD cfg: {cfg_file or '(not selected)'}")
            self._log_monitor_event("INFO", f"OpenOCD exe: {openocd_path or '(not found)'}")

        elf_path = str(config.get("elf_path", "") or "")
        self._log_monitor_event("INFO", f"ELF: {elf_path or '(not loaded)'}")

        try:
            watch_count = len(self.tree_watch.get_watch_symbols())
        except Exception:
            watch_count = 0
        try:
            bp_count = sum(1 for _ in self.iter_breakpoints())
        except Exception:
            bp_count = 0
        self._log_monitor_event("INFO", f"Watch items: {watch_count}, breakpoints: {bp_count}")

    def toggle_monitor(self):
        self.btn_monitor.setEnabled(False)
        QTimer.singleShot(100, lambda: self.btn_monitor.setEnabled(True) if hasattr(self, 'btn_monitor') else None)

        if self.engine and self.engine.isRunning():
            self._log_monitor_event("INFO", "Stopping monitor/debug session...", activate=True)
            self.engine.stop_engine()

            if self.scope_process:
                if self.scope_process.is_alive():
                    self.scope_process.terminate()
                    self.scope_process.join(0.5)
                self.scope_process = None
                self._invalidate_scope_session()
                self._drain_queue(self.scope_data_queue)
                self._drain_queue(self.scope_cmd_queue)
                self._log_monitor_event("INFO", "Scope data process stopped.")

            try: self.engine.sig_data.disconnect()
            except: pass
            try: self.engine.sig_status.disconnect()
            except: pass
            try: self.engine.sig_error.disconnect()
            except: pass
            try: self.engine.sig_regs_and_stack.disconnect()
            except: pass
            try: self.engine.sig_svd_registers.disconnect()
            except: pass
            try: self.engine.sig_breakpoint_hit.disconnect()
            except: pass
            try: self.engine.sig_target_state.disconnect()
            except: pass

            self._zombie_engines.append(self.engine)
            zombie_ref = self.engine
            zombie_ref.finished.connect(lambda: self._cleanup_zombie(zombie_ref))
            self.engine = None

            self._set_monitor_button_running(False)
            self._set_target_running_state(False)
            self.set_debug_controls_enabled(False)
            self.apply_theme()
            self.tree_watch.update_status("Stopped")
            self.clear_execution_location()

            # 清空寄存器表和栈
            self.tbl_regs.setRowCount(0)
            self.tbl_stack.setRowCount(0)
            if hasattr(self, "svd_panel"):
                self.svd_panel.clear_values()
                self.svd_panel.set_running_state(True)
        else:
            config = self.get_backend_config()
            self.show_debug_tool_window()
            self.activate_debug_widget(self.txt_log)
            self._log_monitor_event("INFO", "Starting monitor/debug session...", activate=True)
            self._log_monitor_config(config)
            
            # 检测 OpenOCD 的配置文件是否已选
            if config["backend"] == "openocd" and (not config["cfg_file"] or not os.path.exists(config["cfg_file"])):
                self._log_monitor_event(
                    "ERROR",
                    f"OpenOCD cfg is not valid: {config.get('cfg_file') or '(not selected)'}",
                    activate=True,
                )
                QMessageBox.warning(self, "Warning", "Please select a valid OpenOCD .cfg file first!")
                return

            self._reset_scope_ipc()
            from workers.monitor import MonitorEngine

            self.engine = MonitorEngine(self.scope_data_queue, config)
            self.engine.sig_status.connect(self.on_monitor_status)
            self.engine.sig_data.connect(self.tree_watch.update_data)
            self.engine.sig_error.connect(self.on_monitor_error)
            self.engine.sig_engine_stopped.connect(self.on_monitor_engine_stopped)
            self.engine.sig_regs_and_stack.connect(self.on_regs_and_stack_received)
            self.engine.sig_svd_registers.connect(self.on_svd_registers_received)
            self.engine.sig_breakpoint_hit.connect(self.on_breakpoint_hit)
            self.engine.sig_target_state.connect(self.on_target_state_changed)

            self.engine.start()
            self._log_monitor_event("INFO", "Monitor worker started. Waiting for target connection...")
            self.sync_svd_plan()
            self.sync_engine_targets()
            if hasattr(self, "svd_panel"):
                self.svd_panel.set_running_state(True)

            # 同步 breakpoints
            for bp in self.iter_breakpoints():
                self.engine.set_breakpoint(bp)

            self._set_monitor_button_running(True)
            self._set_target_running_state(False)
            self.set_debug_controls_enabled(True)
            self.apply_theme()

    def _cleanup_zombie(self, ref):
        if ref in self._zombie_engines: self._zombie_engines.remove(ref)
        ref.deleteLater()

    def on_monitor_error(self, error_msg):
        self._log_monitor_event("ERROR", error_msg, activate=True)
        if self.engine and self.engine.isRunning(): self.toggle_monitor()
        QMessageBox.critical(self, "Connection Error", error_msg)
        self._set_target_running_state(False)
        self.set_debug_controls_enabled(False)

    def on_monitor_engine_stopped(self):
        self._set_target_running_state(False)
        self._log_monitor_event("INFO", "Monitor process stopped.")

    def on_target_state_changed(self, running):
        running = bool(running)
        self._set_target_running_state(running)
        if running:
            self.mark_target_running()
        elif hasattr(self, "svd_panel"):
            self.svd_panel.set_running_state(False)

    def on_monitor_status(self, message):
        text = str(message or "")
        self._log_monitor_event(self._monitor_log_level_for_status(text), text)
        self.statusBar().showMessage(text)
        if self._status_indicates_target_running(text):
            self._set_target_running_state(True)
            self.mark_target_running()
        elif self._status_indicates_target_halted(text):
            self._set_target_running_state(False)
        if self.cb_backend.currentText() != "PyOCD":
            return
        if "target=" not in text:
            return
        target_name = text.split("target=", 1)[1].strip()
        if not target_name or target_name == self.target_type:
            return
        if target_name.lower() == "cortex_m" and self.target_type:
            return
        self._set_target_type(target_name, save=True, announce=False)

    def _status_indicates_target_running(self, text):
        normalized = str(text or "").strip().lower()
        if not normalized:
            return False
        return (
            normalized == "running"
            or normalized == "resumed"
            or normalized == "reset target"
            or " running to " in normalized
            or normalized.startswith("breakpoint skipped:")
            or normalized.endswith("target is running")
        )

    def _status_indicates_target_halted(self, text):
        normalized = str(text or "").strip().lower()
        if not normalized:
            return False
        return (
            normalized == "halted"
            or normalized.startswith("breakpoint hit:")
            or normalized.endswith(" complete")
            or normalized.startswith("step into complete")
            or normalized.startswith("step over complete")
            or normalized.startswith("step out complete")
        )

    def _set_target_running_state(self, running):
        self._target_running = bool(running)
        self._refresh_continue_halt_button()

    def _refresh_continue_halt_button(self):
        btn = getattr(self, "btn_continue", None)
        if btn is None:
            return
        running = bool(getattr(self, "_target_running", False))
        if running:
            btn.setToolTip("Halt Target (F5)")
            btn.setObjectName("IconToolButtonWarn")
            btn.setProperty("iconKind", "halt")
            btn.setProperty("iconAccent", False)
            btn.setProperty("iconWarn", True)
        else:
            btn.setToolTip("Continue (F5)")
            btn.setObjectName("IconToolButton")
            btn.setProperty("iconKind", "continue")
            btn.setProperty("iconAccent", True)
            btn.setProperty("iconWarn", False)
        if hasattr(self, "_apply_button_icon"):
            self._apply_button_icon(btn)
        style = btn.style()
        if style:
            style.unpolish(btn)
            style.polish(btn)
        btn.update()

    def ensure_debug_engine(self):
        if self.engine and self.engine.isRunning():
            return True
        QMessageBox.warning(self, "Warning", "Monitor must be running to control CPU state!")
        return False

    def set_debug_controls_enabled(self, enabled):
        for btn in (
            getattr(self, "btn_continue", None),
            getattr(self, "btn_halt", None),
            getattr(self, "btn_step_over", None),
            getattr(self, "btn_step_into", None),
            getattr(self, "btn_step_out", None),
            getattr(self, "btn_reset", None),
        ):
            if btn is not None:
                btn.setEnabled(bool(enabled))
        self._refresh_continue_halt_button()

    def toggle_continue_halt(self):
        if bool(getattr(self, "_target_running", False)):
            self.halt_target()
        else:
            self.continue_run()

    def continue_run(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Continue"):
            return
        self._set_target_running_state(True)
        self.mark_target_running()
        self._log_monitor_event("INFO", "Continue requested.")
        self.engine.continue_run()
        self.statusBar().showMessage("Sent Continue Command")

    def halt_target(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Halt"):
            return
        if hasattr(self, "svd_panel"):
            self.svd_panel.set_running_state(True)
        self._log_monitor_event("INFO", "Halt requested.")
        self.engine.halt_target()
        self._set_target_running_state(False)
        self.statusBar().showMessage("Sent Halt Command")

    def step_into(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Step Into"):
            return
        self._set_target_running_state(True)
        self.mark_target_running()
        self._log_monitor_event("INFO", "Step into requested.")
        self.engine.step_into()
        self.statusBar().showMessage("Sent Step Into Command")

    def step_over(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Step Over"):
            return
        self._set_target_running_state(True)
        self.mark_target_running()
        self._log_monitor_event("INFO", "Step over requested.")
        self.engine.step_over()
        self.statusBar().showMessage("Sent Step Over Command")

    def step_out(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Step Out"):
            return
        self._set_target_running_state(True)
        self.mark_target_running()
        self._log_monitor_event("INFO", "Step out requested.")
        self.engine.step_out()
        self.statusBar().showMessage("Sent Step Out Command")

    def toggle_halt(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Toggle Halt"):
            return
        self._set_target_running_state(not bool(getattr(self, "_target_running", False)))
        if bool(getattr(self, "_target_running", False)):
            self.mark_target_running()
        self._log_monitor_event("INFO", "Toggle halt/resume requested.")
        self.engine.toggle_halt()
        QTimer.singleShot(200, self.request_regs_and_stack)

    def on_reset_click(self):
        if self.engine and self.engine.isRunning():
            self._set_target_running_state(True)
            self.mark_target_running()
            self._log_monitor_event("INFO", "Reset requested.")
            self.engine.trigger_reset()
            self.statusBar().showMessage("Sent Reset Command")
            QTimer.singleShot(200, self.request_regs_and_stack)
            # 延时更新寄存器
            QTimer.singleShot(200, self.request_regs_and_stack)
        else:
            QMessageBox.warning(self, "Warning", "Monitor must be running to reset target CPU!")

    def sync_engine_targets(self):
        if self.engine and self.engine.isRunning():
            self.engine.update_targets(self.tree_watch.get_watch_symbols())

    def _watch_address_index(self):
        lookup = getattr(self, "symbol_lookup", None) or {}
        signature = (id(lookup), len(lookup))
        if getattr(self, "_watch_address_index_signature", None) != signature:
            self._watch_address_index_cache = build_watch_address_index(lookup)
            self._watch_address_index_signature = signature
        return getattr(self, "_watch_address_index_cache", None)

    def add_watch_expression_from_input(self):
        editor = getattr(self, "le_watch_expr", None)
        expr = editor.text().strip() if editor is not None else ""
        if self.add_watch_expression(expr) and editor is not None:
            editor.clear()

    def add_watch_expression(self, expression):
        expr = normalize_watch_expression(expression)
        if not expr:
            return False

        symbol, resolve_error = self._resolve_watch_expression_symbol(expr)
        if resolve_error:
            QMessageBox.warning(self, "Invalid Watch Expression", resolve_error)
            self.statusBar().showMessage(f"Invalid Watch expression: {resolve_error}", 3500)
            return False
        if symbol is not None:
            added = self.tree_watch.add_symbol(symbol)
            self.sync_engine_targets()
            if hasattr(self, "show_watch_tool_window"):
                self.show_watch_tool_window()
            if added:
                self.statusBar().showMessage(f"Added variable '{expr}' to Watch.", 2500)
            else:
                self.statusBar().showMessage(f"'{expr}' is already in Watch.", 2500)
            return bool(added)

        address_symbol, address_error = parse_watch_address_expression(
            expr,
            self._watch_address_index(),
        )
        if address_error:
            QMessageBox.warning(self, "Invalid Watch Address", address_error)
            self.statusBar().showMessage(f"Invalid Watch address: {address_error}", 3500)
            return False
        if address_symbol is not None:
            added = self.tree_watch.add_symbol(address_symbol)
            self.sync_engine_targets()
            if hasattr(self, "show_watch_tool_window"):
                self.show_watch_tool_window()
            if added:
                self.statusBar().showMessage(f"Added address '{expr}' to Watch.", 2500)
            else:
                self.statusBar().showMessage(f"'{expr}' is already in Watch.", 2500)
            return bool(added)

        valid, reason = validate_watch_expression(expr)
        if not valid:
            QMessageBox.warning(self, "Invalid Watch Expression", reason)
            self.statusBar().showMessage(f"Invalid Watch expression: {reason}", 3500)
            return False

        added = self.tree_watch.add_expression(expr)
        self.sync_engine_targets()
        if hasattr(self, "show_watch_tool_window"):
            self.show_watch_tool_window()
        if added:
            self.statusBar().showMessage(
                f"Added GDB expression '{expr}' to Watch.",
                3000,
            )
        else:
            self.statusBar().showMessage(f"'{expr}' is already in Watch.", 2500)
        return bool(added)

    def _resolve_watch_expression_symbol(self, expression):
        expr = normalize_watch_expression(expression)
        lookup = getattr(self, "symbol_lookup", None) or {}
        member_symbol, member_error = resolve_watch_member_expression(expr, lookup)
        if member_symbol is not None or member_error:
            return member_symbol, member_error
        if not is_scoped_symbol_name(expr):
            return None, ""
        symbol = lookup.get(expr)
        if symbol is not None:
            return symbol, ""
        if expr.startswith("::"):
            return lookup.get(expr[2:]), ""
        return None, ""

    def sync_svd_plan(self):
        if self.engine and self.engine.isRunning() and hasattr(self, "svd_panel"):
            self.engine.update_svd_plan(self.svd_panel.build_refresh_plan())

    def select_svd_file(self):
        start_dir = self.project_dir or os.path.dirname(self.svd_file_path) or self.global_cfg_dir
        f, _ = QFileDialog.getOpenFileName(
            self,
            "Select SVD File",
            start_dir,
            "SVD Files (*.svd);;XML Files (*.xml);;All Files (*)"
        )
        if f:
            self.load_svd_file(f, save=True, announce=True)

    def reload_svd_file(self):
        if self.svd_file_path:
            self.load_svd_file(self.svd_file_path, save=False, announce=False)
        else:
            self.select_svd_file()

    def load_svd_file(self, path, save=True, announce=True, quiet=False):
        path = os.path.normpath(str(path or "").strip())
        if not path:
            return False
        if not os.path.exists(path):
            if not quiet:
                QMessageBox.warning(self, "SVD Load Error", f"SVD file not found:\n{path}")
            if hasattr(self, "svd_panel"):
                self.svd_panel.set_empty_state("Select an SVD file to populate the register tree.")
            return False

        try:
            from core.svd import SvdParser

            parser = SvdParser()
            device = parser.parse_file(path)
        except Exception as e:
            if not quiet:
                QMessageBox.warning(self, "SVD Load Error", f"Failed to parse SVD:\n{e}")
            return False

        self.apply_svd_device(path, parser, device, save=save, announce=announce)
        return True

    def apply_svd_device(self, path, parser, device, save=False, announce=False):
        self.svd_parser = parser
        self.svd_file_path = path
        if hasattr(self, "svd_panel"):
            self.svd_panel.set_device(device, path)
            if self.engine and self.engine.isRunning():
                self.svd_panel.set_running_state(True)
        self.sync_svd_plan()
        if save:
            self.save_project_settings()
        if announce:
            self.statusBar().showMessage(f"Loaded SVD: {os.path.basename(path)}", 4000)

    def request_svd_registers(self):
        if self.engine and self.engine.isRunning():
            self.sync_svd_plan()
            self.engine.read_svd_registers()
        elif hasattr(self, "svd_panel"):
            self.svd_panel.clear_values()

    def on_svd_registers_received(self, payload):
        if not hasattr(self, "svd_panel"):
            return
        values, halted, message = {}, False, ""
        if isinstance(payload, tuple):
            if len(payload) >= 3:
                values, halted, message = payload[0], payload[1], payload[2]
            elif len(payload) == 2:
                values, halted = payload
            elif len(payload) == 1:
                values = payload[0]
                halted = True
        elif isinstance(payload, dict):
            values = payload
            halted = True
        self.svd_panel.apply_refresh_result(values or {}, bool(halted), str(message or ""))

