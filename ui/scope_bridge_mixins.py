import os
import sys
import glob
import json
import re
import shutil
import multiprocessing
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

class ScopeBridgeMixin:
    # ----------------- 示波器桥接 -----------------
    def open_scope(self):
        if not self.engine or not self.engine.isRunning():
            QMessageBox.warning(self, "Warning", "Please start Monitor first!")
            return

        if self.scope_process:
            if self.scope_process.is_alive():
                return
            self.scope_process.join(0.2)
            self.scope_process = None

        session_id = self._next_scope_session_id()
        self._drain_queue(self.scope_data_queue)
        self._drain_queue(self.scope_cmd_queue)

        from ui.scope_window import run_scope_app
        self.scope_process = multiprocessing.Process(
            target=run_scope_app,
            args=(self.scope_data_queue, self.scope_cmd_queue, self.is_dark_mode, session_id)
        )
        self.scope_process.start()
        self.scope_data_queue.put(('RESET', int(session_id), None))
        self._push_scope_symbols(session_id)
        self.engine.update_scope_targets(self.scope_symbols)
        self.engine.set_scope_freq(self.current_scope_freq)
        QTimer.singleShot(150, lambda sid=session_id: self._sync_scope_window(sid))

    def poll_scope_cmds(self):
        if self.scope_cmd_queue is None:
            return
        while True:
            try:
                msg = self.scope_cmd_queue.get_nowait()
                cmd, session_id, payload = self._scope_message_parts(msg)
                if cmd is None:
                    continue
                if not self._scope_session_matches(session_id):
                    continue
                if cmd == 'SET_FREQ':
                    self.current_scope_freq = payload
                    if self.engine:
                        self.engine.set_scope_freq(payload)
                elif cmd == 'REMOVE_SYMBOL':
                    self.remove_scope_symbol(payload)
                elif cmd == 'CLEAR_SYMBOLS':
                    self.clear_scope_symbols()
                elif cmd == 'CLOSED':
                    self.on_scope_closed(session_id)
            except Empty:
                break
            except:
                break

    def on_scope_closed(self, session_id=None):
        if session_id is not None and not self._scope_session_matches(session_id):
            return
        self._invalidate_scope_session()
        if self.engine and self.engine.isRunning():
            self.engine.update_scope_targets([])
        if self.scope_process:
            self.scope_process.join(0.5)
            if self.scope_process.is_alive():
                self.scope_process.terminate()
                self.scope_process.join(0.5)
            self.scope_process = None
        self._drain_queue(self.scope_data_queue)

    def add_to_scope_from_tree(self, payload):
        abs_addr, node_info = payload
        sym = SymbolInfo(name=node_info.name, addr=abs_addr, size=node_info.size, type_name=node_info.type_name)

        test_list = [(s.addr, s.size) for s in self.scope_symbols] + [(sym.addr, sym.size)]

        if not check_bandwidth_feasibility(test_list, self.current_scope_freq):
            QMessageBox.warning(
                self, "Bandwidth Limit Exceeded",
                "Adding this variable exceeds the 6Mbps USB physical bandwidth limit at the current frequency.\n\n"
                "Tip: Try reducing the sampling rate or removing other variables."
            )
            return

        if not self.scope_process or not self.scope_process.is_alive():
            self.open_scope()

        if any(s.addr == sym.addr for s in self.scope_symbols):
            return

        self.scope_symbols.append(sym)
        self._push_scope_symbols()

        if self.engine and self.engine.isRunning():
            self.engine.update_scope_targets(self.scope_symbols)

        self.statusBar().showMessage(f"Added '{sym.name}' to Scope", 3000)

    def remove_scope_symbol(self, addr):
        try:
            clean_addr = int(addr)
        except (TypeError, ValueError):
            return

        before = len(self.scope_symbols)
        self.scope_symbols = [s for s in self.scope_symbols if s.addr != clean_addr]
        if len(self.scope_symbols) == before:
            return

        self._push_scope_symbols()
        if self.engine and self.engine.isRunning():
            active = self.scope_symbols if self.scope_process and self.scope_process.is_alive() else []
            self.engine.update_scope_targets(active)
        self.statusBar().showMessage(f"Removed scope variable at 0x{clean_addr:X}", 3000)

    def clear_scope_symbols(self):
        if not self.scope_symbols:
            return
        self.scope_symbols.clear()
        self._push_scope_symbols()
        if self.engine and self.engine.isRunning():
            self.engine.update_scope_targets([])
        self.statusBar().showMessage("Cleared scope variables", 3000)

    def _push_scope_symbols(self, session_id=None):
        if self.scope_data_queue is None:
            return
        if session_id is None:
            session_id = self.scope_session_id
        sym_dict = {
            s.addr: {
                'name': s.name,
                'size': s.size,
                'type_name': getattr(s, 'type_name', '')
            }
            for s in self.scope_symbols
        }
        self.scope_data_queue.put(('SYMBOLS', int(session_id), sym_dict))

    def on_memory_write(self, addr, data):
        if self.engine and self.engine.isRunning():
            self.engine.enqueue_write(addr, data)
        else:
            QMessageBox.warning(self, "Warning", "Monitor must be running to modify memory!")

