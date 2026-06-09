import os
import shutil
import subprocess
import threading

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPainter, QTextCursor
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QVBoxLayout, QWidget


def create_terminal_font(point_size=10):
    preferred_families = ["JetBrains Mono", "Cascadia Mono", "Consolas", "Courier New"]
    available_families = set(QFontDatabase.families())
    family = next((name for name in preferred_families if name in available_families), "monospace")
    font = QFont(family, point_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    font.setPointSize(int(point_size))
    return font


class TerminalView(QPlainTextEdit):
    def __init__(self, panel):
        super().__init__()
        self._panel = panel
        self.setReadOnly(True)
        self.setUndoRedoEnabled(False)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabChangesFocus(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setCursorWidth(2)
        self._cursor_visible = True
        self._cursor_blink = QTimer(self)
        self._cursor_blink.timeout.connect(self._toggle_cursor)
        self._cursor_blink.start(530)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def _toggle_cursor(self):
        self._cursor_visible = not self._cursor_visible
        if self.hasFocus():
            self.viewport().update()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and not self.textCursor().hasSelection():
            self._panel._sync_cursor_to_input()

    def keyPressEvent(self, event):
        if self._panel.handle_key_event(event):
            return
        event.ignore()

    def _show_context_menu(self, pos):
        menu = QMenu(self)
        copy_action = menu.addAction("Copy")
        copy_action.setEnabled(self.textCursor().hasSelection())
        copy_action.triggered.connect(self._panel.copy_selection)

        paste_action = menu.addAction("Paste")
        clipboard = QApplication.clipboard()
        paste_action.setEnabled(bool(clipboard and clipboard.text()))
        paste_action.triggered.connect(self._panel._paste_clipboard)

        menu.addSeparator()
        select_all_action = menu.addAction("Select All")
        select_all_action.triggered.connect(self.selectAll)

        clear_action = menu.addAction("Clear")
        clear_action.triggered.connect(self._panel.clear_terminal)
        menu.exec(self.mapToGlobal(pos))

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.hasFocus() or not self._cursor_visible:
            return
        cursor_rect = self.cursorRect(self.textCursor())
        if not cursor_rect.isValid():
            return
        painter = QPainter(self.viewport())
        painter.fillRect(
            cursor_rect.x(),
            cursor_rect.y() + 2,
            max(2, self.cursorWidth()),
            max(2, cursor_rect.height() - 4),
            QColor("#d7e0ea"),
        )

    def focusInEvent(self, event):
        self._cursor_visible = True
        super().focusInEvent(event)
        self.viewport().update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.viewport().update()


class _PipeShellSession:
    def __init__(self, on_output, on_exit, on_error, encoding):
        self.on_output = on_output
        self.on_exit = on_exit
        self.on_error = on_error
        self.encoding = encoding
        self._program = None
        self._base_args = []
        self._cwd = None
        self._current_process = None
        self._reader_thread = None
        self._pending_text = ""
        self._command_queue = []
        self._lock = threading.Lock()
        self._stop_event = threading.Event()

    @property
    def running(self):
        proc = self._current_process
        return proc is not None and proc.poll() is None

    def start(self, program, args, cwd):
        self.stop()
        self._program = program
        self._base_args = list(args or [])
        self._cwd = cwd
        self._stop_event.clear()
        self._pending_text = ""
        self._command_queue = []

    def set_cwd(self, cwd):
        with self._lock:
            self._cwd = cwd

    def write(self, text):
        if not text:
            return
        if isinstance(text, str):
            text = str(text)
        else:
            text = bytes(text).decode(self.encoding, errors="replace")

        if "\x03" in text:
            self.interrupt()
            text = text.replace("\x03", "")
        if not text:
            return

        with self._lock:
            self._pending_text += text
            self._drain_pending_commands_locked()
            self._maybe_start_next_locked()

    def _drain_pending_commands_locked(self):
        while True:
            positions = [pos for pos in (self._pending_text.find("\n"), self._pending_text.find("\r")) if pos >= 0]
            if not positions:
                return
            split_at = min(positions)
            raw_line = self._pending_text[:split_at]
            self._pending_text = self._pending_text[split_at + 1 :]
            raw_line = raw_line.rstrip("\r")
            command = raw_line.strip()
            if command:
                self._command_queue.append(command)

    def _maybe_start_next_locked(self):
        if self._stop_event.is_set():
            return
        if self.running or self._current_process is not None:
            return
        if not self._command_queue:
            return
        command = self._command_queue.pop(0)
        self._start_command(command)

    def _decode_chunk(self, chunk):
        if not chunk:
            return ""
        if b"\x00" in chunk:
            try:
                return chunk.decode("utf-16-le")
            except Exception:
                pass
        for encoding in ("utf-8", self.encoding, "cp936", "latin1"):
            try:
                return chunk.decode(encoding)
            except Exception:
                continue
        return chunk.decode("utf-8", errors="replace")

    def _start_command(self, command):
        program = self._program
        base_args = list(self._base_args)
        cwd = self._cwd or os.path.expanduser("~")
        if program is None:
            return

        if os.name == "nt":
            creationflags = subprocess.CREATE_NO_WINDOW
        else:
            creationflags = 0

        if os.name == "nt":
            args = [program, *base_args, command]
        else:
            args = [program, *base_args, command]

        try:
            proc = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=cwd,
                bufsize=0,
                creationflags=creationflags,
            )
        except Exception as exc:
            self.on_error(str(exc))
            self.on_exit(None)
            return

        self._current_process = proc
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass

        def reader():
            code = None
            try:
                assert proc.stdout is not None
                while not self._stop_event.is_set():
                    chunk = proc.stdout.read(4096)
                    if not chunk:
                        break
                    text = self._decode_chunk(chunk)
                    if text:
                        self.on_output(text)
                try:
                    code = proc.wait(timeout=0.2)
                except Exception:
                    code = proc.poll()
            except Exception as exc:
                if not self._stop_event.is_set():
                    self.on_error(str(exc))
            finally:
                try:
                    if proc.stdout:
                        proc.stdout.close()
                except Exception:
                    pass
                with self._lock:
                    if self._current_process is proc:
                        self._current_process = None
                self.on_exit(code)
                with self._lock:
                    self._maybe_start_next_locked()

        self._reader_thread = threading.Thread(target=reader, daemon=True)
        self._reader_thread.start()

    def interrupt(self):
        proc = self._current_process
        if proc is None:
            return
        try:
            proc.terminate()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def stop(self):
        self._stop_event.set()
        self._pending_text = ""
        self._command_queue = []
        proc = self._current_process
        self._current_process = None
        if proc is None:
            return
        try:
            proc.terminate()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass


class TerminalPanel(QWidget):
    output_received = pyqtSignal(int, str)
    shell_exited = pyqtSignal(int, object)
    shell_error = pyqtSignal(int, str)

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.cwd = owner.project_dir or os.path.expanduser("~")
        self._shell = None
        self._terminal_generation = 0
        self._transcript_text = ""
        self._input_buffer = ""
        self._input_cursor = 0
        self._history = []
        self._history_index = -1
        self._pending_render = False
        self.setObjectName("TerminalPanel")

        self.output_received.connect(self._append_output_text)
        self.shell_exited.connect(self._on_shell_exited)
        self.shell_error.connect(self._on_shell_error)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(6, 4, 6, 4)
        toolbar.setSpacing(5)
        title = QLabel("Terminal")
        title.setObjectName("DebugToolTitle")
        toolbar.addWidget(title)
        self.lbl_cwd = QLabel(self.cwd)
        self.lbl_cwd.setObjectName("TerminalCwdLabel")
        toolbar.addWidget(self.lbl_cwd, 1)
        self.btn_restart = owner._make_icon_button("", "Restart terminal", self.restart_shell, size=24, icon_kind="reset")
        toolbar.addWidget(self.btn_restart)
        self.btn_clear = owner._make_icon_button("", "Clear terminal", self.clear_terminal, size=24, icon_kind="clear")
        toolbar.addWidget(self.btn_clear)
        self.btn_stop = owner._make_icon_button("", "Stop terminal", self.stop_shell, "IconToolButtonWarn", size=24, icon_kind="stop", warn=True)
        toolbar.addWidget(self.btn_stop)
        layout.addLayout(toolbar)

        self.output = TerminalView(self)
        self.output.setObjectName("TerminalOutput")
        self.output.setFont(create_terminal_font(10))
        self.output.setMaximumBlockCount(12000)
        layout.addWidget(self.output, 1)

        self.restart_shell()

    def _shell_encoding(self):
        return "utf-16-le" if os.name == "nt" else "utf-8"

    def _terminal_shell_program(self):
        if os.name == "nt":
            cmd = shutil.which("cmd.exe") or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe")
            return cmd, ["/Q", "/U", "/C"]
        shell = os.environ.get("SHELL", "/bin/sh")
        return shell, ["-i"]

    def _prompt_text(self):
        return f"{self.cwd}> "

    def _normalize_output(self, text):
        if not text:
            return ""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        return text

    def _input_document_position(self):
        return len(self._transcript_text) + max(0, min(self._input_cursor, len(self._input_buffer)))

    def _sync_cursor_to_input(self):
        cursor = self.output.textCursor()
        cursor.setPosition(min(self._input_document_position(), len(self.output.toPlainText())))
        self.output.setTextCursor(cursor)
        self.output.ensureCursorVisible()
        self.output.viewport().update()

    def _sync_cursor_to_end(self):
        self._input_cursor = len(self._input_buffer)
        self._sync_cursor_to_input()

    def _schedule_render(self):
        if self._pending_render:
            return
        self._pending_render = True

        def flush():
            self._pending_render = False
            self.output.setPlainText(self._transcript_text + self._input_buffer)
            self._sync_cursor_to_input()

        QTimer.singleShot(0, flush)

    def _append_output_text(self, generation, text):
        if generation != self._terminal_generation or not text:
            return
        self._transcript_text += self._normalize_output(str(text))
        self._schedule_render()

    def _on_shell_exited(self, generation, code):
        if generation != self._terminal_generation:
            return
        if code not in (None, 0):
            if self._transcript_text and not self._transcript_text.endswith("\n"):
                self._transcript_text += "\n"
            self._transcript_text += f"[Terminal] command exited with code {code}\n"
        if not self._transcript_text.endswith(self._prompt_text()):
            if self._transcript_text and not self._transcript_text.endswith("\n"):
                self._transcript_text += "\n"
            self._transcript_text += self._prompt_text()
        self._input_buffer = ""
        self._input_cursor = 0
        self._schedule_render()

    def _on_shell_error(self, generation, message):
        if generation != self._terminal_generation:
            return
        self._transcript_text += f"\n[Terminal] {message}\n"
        self._schedule_render()

    def focus_terminal(self):
        self.output.setFocus()
        self._sync_cursor_to_end()

    def handle_key_event(self, event):
        key = event.key()
        mods = event.modifiers()
        has_ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        has_shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)

        if key == Qt.Key.Key_Insert:
            if has_ctrl:
                self.copy_selection()
                return True
            if has_shift:
                self._paste_clipboard()
                return True

        if has_ctrl and has_shift:
            if key == Qt.Key.Key_C:
                self.copy_selection()
                return True
            if key == Qt.Key.Key_V:
                self._paste_clipboard()
                return True

        if has_ctrl:
            if key == Qt.Key.Key_C:
                if self.output.textCursor().hasSelection():
                    self.copy_selection()
                elif self._shell is not None:
                    self._shell.interrupt()
                return True
            if key == Qt.Key.Key_V:
                self._paste_clipboard()
                return True
            if key == Qt.Key.Key_L:
                self.clear_terminal()
                return True

        if self._shell is None:
            if event.text() or key in (
                Qt.Key.Key_Return,
                Qt.Key.Key_Enter,
                Qt.Key.Key_Backspace,
                Qt.Key.Key_Delete,
                Qt.Key.Key_Left,
                Qt.Key.Key_Right,
                Qt.Key.Key_Up,
                Qt.Key.Key_Down,
                Qt.Key.Key_Home,
                Qt.Key.Key_End,
                Qt.Key.Key_Tab,
            ):
                self.restart_shell()
            else:
                return False

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._submit_input()
            return True

        if key == Qt.Key.Key_Backspace:
            if self._input_cursor > 0:
                self._input_buffer = self._input_buffer[: self._input_cursor - 1] + self._input_buffer[self._input_cursor :]
                self._input_cursor -= 1
                self._schedule_render()
            return True

        if key == Qt.Key.Key_Delete:
            if self._input_cursor < len(self._input_buffer):
                self._input_buffer = self._input_buffer[: self._input_cursor] + self._input_buffer[self._input_cursor + 1 :]
                self._schedule_render()
            return True

        if key == Qt.Key.Key_Left:
            if self._input_cursor > 0:
                self._input_cursor -= 1
                self._schedule_render()
            return True

        if key == Qt.Key.Key_Right:
            if self._input_cursor < len(self._input_buffer):
                self._input_cursor += 1
                self._schedule_render()
            return True

        if key == Qt.Key.Key_Home:
            self._input_cursor = 0
            self._schedule_render()
            return True

        if key == Qt.Key.Key_End:
            self._input_cursor = len(self._input_buffer)
            self._schedule_render()
            return True

        if key == Qt.Key.Key_Up:
            self._history_up()
            return True

        if key == Qt.Key.Key_Down:
            self._history_down()
            return True

        if key == Qt.Key.Key_Tab:
            self._insert_text("\t")
            return True

        if event.text():
            self._insert_text(event.text())
            return True

        return False

    def _insert_text(self, text):
        if not text:
            return
        self._input_buffer = self._input_buffer[: self._input_cursor] + text + self._input_buffer[self._input_cursor :]
        self._input_cursor += len(text)
        self._schedule_render()

    def _history_up(self):
        if not self._history:
            return
        if self._history_index < 0:
            self._history_index = len(self._history) - 1
        elif self._history_index > 0:
            self._history_index -= 1
        self._input_buffer = self._history[self._history_index]
        self._input_cursor = len(self._input_buffer)
        self._schedule_render()

    def _history_down(self):
        if not self._history:
            return
        if self._history_index < 0:
            return
        if self._history_index < len(self._history) - 1:
            self._history_index += 1
            self._input_buffer = self._history[self._history_index]
        else:
            self._history_index = -1
            self._input_buffer = ""
        self._input_cursor = len(self._input_buffer)
        self._schedule_render()

    def _paste_clipboard(self):
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return
        text = clipboard.text()
        if not text:
            return
        self._insert_text(text.replace("\r\n", "\n").replace("\r", "\n"))

    def copy_selection(self):
        cursor = self.output.textCursor()
        if not cursor.hasSelection():
            return
        text = cursor.selectedText().replace("\u2029", "\n").replace("\u2028", "\n")
        QApplication.clipboard().setText(text)

    def _send_raw(self, text):
        if self._shell is not None:
            self._shell.write(text)

    def _submit_input(self):
        line = self._input_buffer
        self._history_index = -1
        if line and (not self._history or self._history[-1] != line):
            self._history.append(line)
        if self._apply_builtin_command(line):
            self._input_buffer = ""
            self._input_cursor = 0
            self._schedule_render()
            return
        self._transcript_text += line + "\n"
        self._input_buffer = ""
        self._input_cursor = 0
        self._schedule_render()
        if self._shell is not None:
            self._shell.write(line + ("\r\n" if os.name == "nt" else "\n"))

    def _apply_builtin_command(self, line):
        command = (line or "").strip()
        if not command:
            self._transcript_text += "\n" + self._prompt_text()
            return True

        lowered = command.lower()
        if lowered in {"cls", "clear"}:
            self.clear_terminal()
            return True

        if lowered.startswith("cd ") or lowered == "cd" or lowered.startswith("chdir "):
            parts = command.split()
            target = ""
            if len(parts) >= 2:
                if parts[0].lower() in {"cd", "chdir"} and parts[1].lower() == "/d" and len(parts) >= 3:
                    target = " ".join(parts[2:])
                else:
                    target = " ".join(parts[1:])
            target = target.strip().strip('"\'')
            if not target or target in {"~", "%USERPROFILE%"}:
                target_path = os.path.expanduser("~")
            else:
                target_path = os.path.expandvars(os.path.expanduser(target))
                if not os.path.isabs(target_path):
                    target_path = os.path.normpath(os.path.join(self.cwd, target_path))
            if os.path.isdir(target_path):
                self.cwd = os.path.normpath(target_path)
                self.lbl_cwd.setText(self.cwd)
                if self._shell is not None:
                    self._shell.set_cwd(self.cwd)
                self._transcript_text += line + "\n" + self._prompt_text()
            else:
                self._transcript_text += line + "\n"
                self._transcript_text += f"The system cannot find the path specified: {target_path}\n{self._prompt_text()}"
            return True

        return False

    def set_working_directory(self, path):
        if path:
            self.cwd = os.path.normpath(path)
            self.lbl_cwd.setText(self.cwd)
            self.restart_shell()

    def restart_shell(self):
        self.stop_shell()
        self.output.clear()
        self._transcript_text = self._prompt_text()
        self._input_buffer = ""
        self._input_cursor = 0
        self._history_index = -1
        self._schedule_render()

        if os.name != "nt":
            self.output.setPlainText("[Terminal] Windows is required for the embedded terminal.\n")
            return

        program, args = self._terminal_shell_program()
        cwd = self.cwd if os.path.isdir(self.cwd) else os.path.expanduser("~")
        generation = self._terminal_generation

        try:
            self._shell = _PipeShellSession(
                on_output=lambda text, gen=generation: self.output_received.emit(gen, text),
                on_exit=lambda code=None, gen=generation: self.shell_exited.emit(gen, code),
                on_error=lambda message, gen=generation: self.shell_error.emit(gen, message),
                encoding=self._shell_encoding(),
            )
            self._shell.start(program, args, cwd)
        except Exception as exc:
            self._shell = None
            self.output.setPlainText(f"[Terminal] Failed to start shell: {exc}\n")

    def stop_shell(self):
        self._terminal_generation += 1
        if self._shell is not None:
            try:
                self._shell.stop()
            finally:
                self._shell = None

    def clear_terminal(self):
        self.output.clear()
        self._transcript_text = self._prompt_text()
        self._input_buffer = ""
        self._input_cursor = 0
        self._schedule_render()
