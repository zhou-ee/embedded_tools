import os
import sys
import subprocess
import shutil
from PyQt6.QtCore import QThread, pyqtSignal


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
        pyocd_exe = shutil.which("pyocd")
        use_module_call = False
        if not pyocd_exe:
            pyocd_exe = sys.executable
            use_module_call = True

        target_type = self.backend_config.get("target_type")
        
        # 准备指令：擦除模式使用 pyocd erase，烧录模式使用 pyocd flash。
        subcmd = "erase" if "Erase" in self.flash_mode else "flash"
        cmd = [pyocd_exe, "-m", "pyocd", subcmd] if use_module_call else [pyocd_exe, subcmd]
        if target_type and target_type.strip():
            cmd.extend(["-t", target_type])
        
        if "Erase" in self.flash_mode:
            cmd.append("--chip")
        else:
            cmd.extend([self.elf_file, "--erase", "sector", "--frequency", "4000000"])
            
        self.log_signal.emit(f"<br><span style='color: #e5c07b; font-weight: bold;'>--- PyOCD Flashing ({self.flash_mode}) ---</span><br>")
        self.log_signal.emit(f"<span style='color: #61afef;'>&gt; {' '.join(cmd)}</span><br>")

        try:
            exe_path = shutil.which(cmd[0])
            if exe_path:
                cmd[0] = exe_path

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
