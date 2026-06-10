import html
import os
import sys
import glob
import json
import re
import shutil
import multiprocessing
import time
from datetime import datetime
from queue import Empty
from PyQt6.QtWidgets import (
    QMainWindow, QVBoxLayout, QHBoxLayout, QWidget, QPushButton,
    QFileDialog, QTableWidgetItem, QMessageBox, QSplitter, QLineEdit,
    QAbstractItemView, QInputDialog, QDialog, QApplication,
    QComboBox, QLabel, QFrame, QTabWidget, QTabBar, QSizePolicy,
    QPlainTextEdit, QTreeView, QMenu, QCheckBox
)
from PyQt6.QtCore import Qt, QSettings, QTimer, QRect, QPoint, QEvent
from PyQt6.QtGui import QKeySequence, QShortcut, QFileSystemModel, QTextCursor

from core.bandwidth import check_bandwidth_feasibility
from core.elf import ElfParser
from core.svd import SvdParser
from core.types import DebugBreakpoint, SymbolInfo
from workers.monitor import MonitorEngine
from workers.flasher import FlashWorker
from workers.builder import BuildWorker, TOOLS_DIR
from ui.watch_tree import WatchTreeWidget
from ui.svd_registers import SvdRegisterPanel
from ui.theme_manager import ThemeManager
from ui.components import AutoTableWidget
from ui.project_tree import ProjectFileIconProvider
from ui.terminal_panel import TerminalPanel
from ui.icon_factory import IconFactoryMixin
from ui.docking import DebugDropOverlay
from ui.pyocd_targets import PyOCDTargetDialog
from ui.search_dialog import GlobalSearchDialog
from ui.code_editor import CCppHighlighter, CMakeHighlighter, CodeEditor, create_code_font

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

            self._zombie_engines.append(self.engine)
            zombie_ref = self.engine
            zombie_ref.finished.connect(lambda: self._cleanup_zombie(zombie_ref))
            self.engine = None

            self._set_monitor_button_running(False)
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
            self.engine = MonitorEngine(self.scope_data_queue, config)
            self.engine.sig_status.connect(self.on_monitor_status)
            self.engine.sig_data.connect(self.tree_watch.update_data)
            self.engine.sig_error.connect(self.on_monitor_error)
            self.engine.sig_engine_stopped.connect(self.on_monitor_engine_stopped)
            self.engine.sig_regs_and_stack.connect(self.on_regs_and_stack_received)
            self.engine.sig_svd_registers.connect(self.on_svd_registers_received)
            self.engine.sig_breakpoint_hit.connect(self.on_breakpoint_hit)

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
            self.set_debug_controls_enabled(True)
            self.apply_theme()

    def _cleanup_zombie(self, ref):
        if ref in self._zombie_engines: self._zombie_engines.remove(ref)
        ref.deleteLater()

    def on_monitor_error(self, error_msg):
        self._log_monitor_event("ERROR", error_msg, activate=True)
        if self.engine and self.engine.isRunning(): self.toggle_monitor()
        QMessageBox.critical(self, "Connection Error", error_msg)
        self.set_debug_controls_enabled(False)

    def on_monitor_engine_stopped(self):
        self._log_monitor_event("INFO", "Monitor process stopped.")

    def on_monitor_status(self, message):
        text = str(message or "")
        self._log_monitor_event(self._monitor_log_level_for_status(text), text)
        self.statusBar().showMessage(text)
        if self._status_indicates_target_running(text):
            self.mark_target_running()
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

    def continue_run(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Continue"):
            return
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
        self.statusBar().showMessage("Sent Halt Command")

    def step_into(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Step Into"):
            return
        self.mark_target_running()
        self._log_monitor_event("INFO", "Step into requested.")
        self.engine.step_into()
        self.statusBar().showMessage("Sent Step Into Command")

    def step_over(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Step Over"):
            return
        self.mark_target_running()
        self._log_monitor_event("INFO", "Step over requested.")
        self.engine.step_over()
        self.statusBar().showMessage("Sent Step Over Command")

    def step_out(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Step Out"):
            return
        self.mark_target_running()
        self._log_monitor_event("INFO", "Step out requested.")
        self.engine.step_out()
        self.statusBar().showMessage("Sent Step Out Command")

    def toggle_halt(self):
        if not self.ensure_debug_engine():
            return
        if not self._ensure_pyocd_debug_target("Toggle Halt"):
            return
        self.mark_target_running()
        self._log_monitor_event("INFO", "Toggle halt/resume requested.")
        self.engine.toggle_halt()
        QTimer.singleShot(200, self.request_regs_and_stack)

    def on_reset_click(self):
        if self.engine and self.engine.isRunning():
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
            parser = SvdParser()
            device = parser.parse_file(path)
        except Exception as e:
            if not quiet:
                QMessageBox.warning(self, "SVD Load Error", f"Failed to parse SVD:\n{e}")
            return False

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
        return True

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

