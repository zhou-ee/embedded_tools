import os
import shutil

from PyQt6.QtCore import QProcess
from PyQt6.QtGui import QFont, QFontDatabase, QTextCursor
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget


def create_terminal_font(point_size=10):
    preferred_families = ["JetBrains Mono", "Cascadia Mono", "Consolas", "Courier New"]
    available_families = set(QFontDatabase.families())
    family = next((name for name in preferred_families if name in available_families), "monospace")
    font = QFont(family, point_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    return font


class TerminalPanel(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.process = None
        self.cwd = owner.project_dir or os.path.expanduser("~")
        self.setObjectName("TerminalPanel")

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
        self.btn_stop = owner._make_icon_button(
            "", "Stop terminal", self.stop_shell,
            "IconToolButtonWarn", size=24, icon_kind="stop", warn=True,
        )
        toolbar.addWidget(self.btn_stop)
        layout.addLayout(toolbar)

        self.output = QPlainTextEdit()
        self.output.setObjectName("TerminalOutput")
        self.output.setReadOnly(True)
        self.output.setFont(create_terminal_font(10))
        self.output.setMaximumBlockCount(6000)
        layout.addWidget(self.output, 1)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(6, 4, 6, 6)
        input_row.setSpacing(6)
        prompt = QLabel(">")
        prompt.setObjectName("TerminalPrompt")
        input_row.addWidget(prompt)
        self.input = QLineEdit()
        self.input.setObjectName("TerminalInput")
        self.input.returnPressed.connect(self.send_current_line)
        input_row.addWidget(self.input, 1)
        layout.addLayout(input_row)

        self.restart_shell()

    def set_working_directory(self, path):
        if path:
            self.cwd = os.path.normpath(path)
            self.lbl_cwd.setText(self.cwd)
            self.restart_shell()

    def shell_program(self):
        if os.name == "nt":
            powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
            if powershell:
                return powershell, ["-NoLogo", "-NoExit", "-ExecutionPolicy", "Bypass"]
            return os.environ.get("COMSPEC", "cmd.exe"), ["/K"]
        shell = os.environ.get("SHELL", "/bin/sh")
        return shell, ["-i"]

    def restart_shell(self):
        self.stop_shell()
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_process_output)
        self.process.finished.connect(self.on_process_finished)
        self.process.setWorkingDirectory(self.cwd if os.path.isdir(self.cwd) else os.path.expanduser("~"))
        program, args = self.shell_program()
        self.append_text(f"\n--- Terminal started: {program} ---\n")
        self.process.start(program, args)

    def stop_shell(self):
        if self.process is None:
            return
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.terminate()
            if not self.process.waitForFinished(1000):
                self.process.kill()
                self.process.waitForFinished(1000)
        self.process.deleteLater()
        self.process = None

    def clear_terminal(self):
        self.output.clear()

    def append_text(self, text):
        self.output.moveCursor(QTextCursor.MoveOperation.End)
        self.output.insertPlainText(str(text))
        self.output.moveCursor(QTextCursor.MoveOperation.End)

    def read_process_output(self):
        if self.process is None:
            return
        data = bytes(self.process.readAllStandardOutput())
        if data:
            self.append_text(data.decode("utf-8", errors="replace"))

    def send_current_line(self):
        text = self.input.text()
        self.input.clear()
        if self.process is None or self.process.state() == QProcess.ProcessState.NotRunning:
            self.restart_shell()
        if self.process is not None:
            line_end = "\r\n" if os.name == "nt" else "\n"
            self.process.write((text + line_end).encode("utf-8", errors="replace"))

    def on_process_finished(self, *args):
        self.append_text("\n--- Terminal exited ---\n")
