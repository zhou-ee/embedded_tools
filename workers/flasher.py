import os
import sys
import subprocess
import shutil
import json
import base64
import html
from PyQt6.QtCore import QThread, pyqtSignal

ConnectHelper = None
FileProgrammer = None
PYOCD_AVAILABLE = None


def ensure_pyocd_flash_api_loaded():
    global ConnectHelper, FileProgrammer, PYOCD_AVAILABLE

    if PYOCD_AVAILABLE is not None:
        return PYOCD_AVAILABLE

    try:
        from pyocd.core.helpers import ConnectHelper as _ConnectHelper
        from pyocd.flash.file_programmer import FileProgrammer as _FileProgrammer
        ConnectHelper = _ConnectHelper
        FileProgrammer = _FileProgrammer
        PYOCD_AVAILABLE = True
    except Exception:
        ConnectHelper = None
        FileProgrammer = None
        PYOCD_AVAILABLE = False

    return PYOCD_AVAILABLE


def encode_flash_helper_payload(backend_config, elf_file, flash_mode):
    payload = {
        "backend_config": backend_config or {},
        "elf_file": os.path.normpath(str(elf_file or "")),
        "flash_mode": str(flash_mode or "Run"),
    }
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_flash_helper_payload(encoded):
    raw = base64.urlsafe_b64decode(str(encoded or "").encode("ascii"))
    payload = json.loads(raw.decode("utf-8"))
    return payload if isinstance(payload, dict) else {}


def run_pyocd_flash_job(backend_config, elf_file, flash_mode, emit_log):
    if not ensure_pyocd_flash_api_loaded():
        emit_log("<span style='color: #e06c75;'>[Error] pyocd module/API not available.</span><br>")
        return False

    target_type = (backend_config or {}).get("target_type")
    session = None
    try:
        emit_log(f"<br><span style='color: #e5c07b; font-weight: bold;'>--- PyOCD Flashing ({flash_mode}) ---</span><br>")
        session = ConnectHelper.session_with_chosen_probe(
            blocking=False,
            return_first=True,
            target_override=target_type if (target_type and target_type.strip()) else None,
            options={
                "connect_mode": "attach",
                "resume_on_disconnect": False,
                "frequency": 4000000,
            },
        )
        if session is None:
            emit_log("<span style='color: #e06c75;'>[Error] No debug probe available for pyocd.</span><br>")
            return False
        if not getattr(session, "is_open", False):
            session.open()

        target = getattr(session, "target", None)
        if target is None:
            emit_log("<span style='color: #e06c75;'>[Error] PyOCD session has no target.</span><br>")
            return False

        mode = str(flash_mode or "").lower()
        if "erase" in mode:
            emit_log("<span style='color: #61afef;'>&gt; target.mass_erase()</span><br>")
            target.mass_erase()
            return True

        no_reset = "program" in mode
        chip_erase = "auto"
        emit_log(
            f"<span style='color: #61afef;'>&gt; FileProgrammer(chip_erase={chip_erase!r}, no_reset={no_reset!r}).program(...)</span><br>"
        )
        programmer = FileProgrammer(
            session,
            chip_erase=chip_erase,
            no_reset=no_reset,
        )
        programmer.program(os.path.normpath(str(elf_file or "")))
        if "run" in mode:
            try:
                if hasattr(target, "reset"):
                    target.reset()
            except Exception:
                pass
        return True
    except Exception as e:
        emit_log(f"<br><span style='color: #e06c75;'>[Exception] {html.escape(str(e))}</span><br>")
        return False
    finally:
        if session is not None:
            try:
                session.close()
            except Exception:
                pass


def emit_helper_stdout(message):
    try:
        stream = getattr(sys, "stdout", None)
        if stream is not None:
            stream.write(str(message) + "\n")
            stream.flush()
    except Exception:
        pass


def run_pyocd_flash_helper(encoded_payload):
    try:
        payload = decode_flash_helper_payload(encoded_payload)
        ok = run_pyocd_flash_job(
            payload.get("backend_config") or {},
            payload.get("elf_file") or "",
            payload.get("flash_mode") or "Run",
            emit_helper_stdout,
        )
        return 0 if ok else 1
    except Exception as e:
        emit_helper_stdout(f"<br><span style='color: #e06c75;'>[Exception] {html.escape(str(e))}</span><br>")
        return 1


class FlashWorker(QThread):
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool)

    def __init__(self, backend_config, elf_file, flash_mode="Run"):
        super().__init__()
        self.backend_config = backend_config
        self.elf_file = os.path.normpath(elf_file)
        self.flash_mode = flash_mode

    def run(self):
        backend_type = self.backend_config.get("backend", "pyocd").lower()
        
        if backend_type == "openocd":
            self._run_openocd_flash()
        else:
            self._run_pyocd_flash()

    def _run_openocd_flash(self):
        openocd_exe = self.backend_config.get("openocd_path") or shutil.which("openocd") or "openocd"
        cfg_file = self.backend_config.get("cfg_file")

        if not cfg_file or not os.path.exists(cfg_file):
            self.log_signal.emit("<span style='color: #e06c75;'>[Error] Please select a valid OpenOCD .cfg file!</span><br>")
            self.finished_signal.emit(False)
            return

        cmd_base = [openocd_exe, "-f", cfg_file]
        # 添加 scripts 目录
        exe_dir = os.path.dirname(openocd_exe) if os.path.isabs(openocd_exe) else ""
        if exe_dir:
            script_dir_1 = os.path.abspath(os.path.join(exe_dir, "..", "share", "openocd", "scripts"))
            script_dir_2 = os.path.abspath(os.path.join(exe_dir, "scripts"))
            if os.path.exists(script_dir_1):
                cmd_base += ["-s", script_dir_1]
            elif os.path.exists(script_dir_2):
                cmd_base += ["-s", script_dir_2]

        # 构造烧录指令
        elf_slashes = self.elf_file.replace("\\", "/")
        if "Program" in self.flash_mode:
            openocd_cmd = f'program "{elf_slashes}" verify exit'
        elif "Run" in self.flash_mode:
            openocd_cmd = f'program "{elf_slashes}" verify reset exit'
        elif "Erase" in self.flash_mode:
            openocd_cmd = "init; reset halt; flash erase_sector 0 0 last; exit"
        else:
            openocd_cmd = "exit"

        full_cmd = cmd_base + ["-c", openocd_cmd]
        self.log_signal.emit(f"<br><span style='color: #e5c07b; font-weight: bold;'>--- OpenOCD Flashing ({self.flash_mode}) ---</span><br>")
        self.log_signal.emit(f"<span style='color: #61afef;'>&gt; {' '.join(full_cmd)}</span><br>")

        try:
            # 解决 Windows 环境下环境变量和路径的寻址 bug
            exe_path = shutil.which(full_cmd[0])
            if exe_path:
                full_cmd[0] = exe_path

            process = subprocess.Popen(
                full_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding='utf-8', errors='replace',
                creationflags=0x08000000 if sys.platform == 'win32' else 0
            )

            for line in process.stdout:
                line_html = line.replace('\n', '<br>').replace(' ', '&nbsp;')
                if 'error' in line.lower() or 'fail' in line.lower():
                    line_html = f"<span style='color: #e06c75;'>{line_html}</span>"
                self.log_signal.emit(line_html)

            process.wait()
            self.finished_signal.emit(process.returncode == 0)
        except Exception as e:
            self.log_signal.emit(f"<br><span style='color: #e06c75;'>[Exception] {str(e)}</span><br>")
            self.finished_signal.emit(False)

    def _run_pyocd_flash(self):
        self._run_pyocd_flash_helper()

    def _run_pyocd_flash_helper(self):
        encoded = encode_flash_helper_payload(self.backend_config, self.elf_file, self.flash_mode)
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--flash-helper", encoded]
        else:
            cmd = [sys.executable, os.path.join(root, "main.py"), "--flash-helper", encoded]

        self.log_signal.emit(f"<br><span style='color: #e5c07b; font-weight: bold;'>--- PyOCD Flash Helper ({self.flash_mode}) ---</span><br>")
        try:
            process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding='utf-8', errors='replace', bufsize=1,
                creationflags=0x08000000 if sys.platform == 'win32' else 0
            )
            for line in process.stdout:
                self.log_signal.emit(line.rstrip("\n"))
            process.wait()
            if process.returncode != 0:
                self.log_signal.emit(
                    f"<br><span style='color: #e06c75;'>[Error] PyOCD flash helper exited with code {process.returncode}.</span><br>"
                )
            self.finished_signal.emit(process.returncode == 0)
        except Exception as e:
            self.log_signal.emit(f"<br><span style='color: #e06c75;'>[Exception] {html.escape(str(e))}</span><br>")
            self.finished_signal.emit(False)

    def _run_pyocd_flash_library(self):
        target_type = self.backend_config.get("target_type")
        session = None
        try:
            self.log_signal.emit(f"<br><span style='color: #e5c07b; font-weight: bold;'>--- PyOCD Flashing ({self.flash_mode}) ---</span><br>")
            session = ConnectHelper.session_with_chosen_probe(
                blocking=False,
                return_first=True,
                target_override=target_type if (target_type and target_type.strip()) else None,
                options={
                    "connect_mode": "attach",
                    "resume_on_disconnect": False,
                    "frequency": 4000000,
                },
            )
            if session is None:
                self.log_signal.emit("<span style='color: #e06c75;'>[Error] No debug probe available for pyocd.</span><br>")
                self.finished_signal.emit(False)
                return
            if not getattr(session, "is_open", False):
                session.open()

            target = getattr(session, "target", None)
            if target is None:
                self.log_signal.emit("<span style='color: #e06c75;'>[Error] PyOCD session has no target.</span><br>")
                self.finished_signal.emit(False)
                return

            mode = self.flash_mode.lower()
            if "erase" in mode:
                self.log_signal.emit("<span style='color: #61afef;'>&gt; target.mass_erase()</span><br>")
                target.mass_erase()
                self.finished_signal.emit(True)
                return

            no_reset = "program" in mode
            chip_erase = "auto"
            self.log_signal.emit(
                f"<span style='color: #61afef;'>&gt; FileProgrammer(chip_erase={chip_erase!r}, no_reset={no_reset!r}).program(...)</span><br>"
            )
            programmer = FileProgrammer(
                session,
                chip_erase=chip_erase,
                no_reset=no_reset,
            )
            programmer.program(self.elf_file)
            if "run" in mode:
                try:
                    if hasattr(target, "reset"):
                        target.reset()
                except Exception:
                    pass
            self.finished_signal.emit(True)
        except Exception as e:
            self.log_signal.emit(f"<br><span style='color: #e06c75;'>[Exception] {str(e)}</span><br>")
            self.finished_signal.emit(False)
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception:
                    pass

    def _run_pyocd_flash_cli(self):
        pyocd_exe = shutil.which("pyocd")
        if not pyocd_exe:
            self.log_signal.emit("<span style='color: #e06c75;'>[Error] pyocd module/CLI not available.</span><br>")
            self.finished_signal.emit(False)
            return

        target_type = self.backend_config.get("target_type")

        subcmd = "erase" if "Erase" in self.flash_mode else "flash"
        cmd = [pyocd_exe, subcmd]
        if target_type and target_type.strip():
            cmd.extend(["-t", target_type])

        if "Erase" in self.flash_mode:
            cmd.append("--chip")
        else:
            cmd.extend([self.elf_file, "--erase", "sector", "--frequency", "4000000"])

        self.log_signal.emit(f"<br><span style='color: #e5c07b; font-weight: bold;'>--- PyOCD Flashing ({self.flash_mode}) ---</span><br>")
        self.log_signal.emit(f"<span style='color: #61afef;'>&gt; {' '.join(cmd)}</span><br>")

        try:
            process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding='utf-8', errors='replace',
                creationflags=0x08000000 if sys.platform == 'win32' else 0
            )

            for line in process.stdout:
                line_html = line.replace('\n', '<br>').replace(' ', '&nbsp;')
                if 'error' in line.lower() or 'fail' in line.lower():
                    line_html = f"<span style='color: #e06c75;'>{line_html}</span>"
                self.log_signal.emit(line_html)

            process.wait()
            self.finished_signal.emit(process.returncode == 0)
        except Exception as e:
            self.log_signal.emit(f"<br><span style='color: #e06c75;'>[Exception] {str(e)}</span><br>")
            self.finished_signal.emit(False)
