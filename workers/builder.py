import os
import sys
import subprocess
import shutil
import shlex
import html
from PyQt6.QtCore import QThread, pyqtSignal


def get_base_path():
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


BASE_DIR = get_base_path()


def find_tools_dir():
    # 1. 本地 embedded_tool/tools
    local_tools = os.path.join(BASE_DIR, "tools")
    if os.path.exists(local_tools):
        return local_tools
    # 2. 兄弟目录 arm_build/tools
    sibling_tools = os.path.join(os.path.dirname(BASE_DIR), "arm_build", "tools")
    if os.path.exists(sibling_tools):
        return sibling_tools
    # 3. 父目录 tools
    parent_tools = os.path.join(os.path.dirname(BASE_DIR), "tools")
    if os.path.exists(parent_tools):
        return parent_tools
    return local_tools


TOOLS_DIR = find_tools_dir()
CMAKE_BIN = os.path.join(TOOLS_DIR, "cmake", "bin")
NINJA_BIN = os.path.join(TOOLS_DIR, "ninja")
ARM_GCC_BIN = os.path.join(TOOLS_DIR, "gcc-arm-none-eabi", "bin")


class BuildWorker(QThread):
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool)

    def __init__(self, project_dir, build_type, cmake_options, do_clean):
        super().__init__()
        self.project_dir = os.path.normpath(project_dir)
        self.build_type = build_type
        self.cmake_options = cmake_options
        self.do_clean = do_clean
        self.build_dir = os.path.join(self.project_dir, "build")

    def _display_cmd(self, cmd):
        return " ".join(str(part) for part in cmd)

    def run_cmd(self, cmd, cwd, env):
        self.log_signal.emit(
            f"<span style='color: #61afef;'>&gt; {html.escape(self._display_cmd(cmd))}</span><br>"
        )

        exe_name = cmd[0]
        exe_path = shutil.which(exe_name, path=env.get("PATH", ""))
        if not exe_path:
            self.log_signal.emit(
                f"<span style='color: #e06c75;'>[Error] Executable not found: "
                f"{html.escape(exe_name)}. Check the bundled tools directory.</span><br>"
            )
            return False

        cmd[0] = exe_path

        process = subprocess.Popen(
            cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace',
            creationflags=0x08000000 if os.name == 'nt' else 0
        )
        for line in process.stdout:
            line_html = html.escape(line.rstrip("\n")).replace(' ', '&nbsp;') + '<br>'
            if 'error' in line.lower():
                line_html = f"<span style='color: #e06c75;'>{line_html}</span>"
            elif 'warning' in line.lower():
                line_html = f"<span style='color: #d19a66;'>{line_html}</span>"
            self.log_signal.emit(line_html)
        process.wait()
        return process.returncode == 0

    def cached_toolchain_file(self):
        cache_path = os.path.join(self.build_dir, "CMakeCache.txt")
        if not os.path.exists(cache_path):
            return ""
        try:
            with open(cache_path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if not line.startswith("CMAKE_TOOLCHAIN_FILE:"):
                        continue
                    _, value = line.split("=", 1)
                    value = value.strip()
                    if not value:
                        continue
                    path = value if os.path.isabs(value) else os.path.join(self.project_dir, value)
                    if os.path.exists(path):
                        return os.path.normpath(path)
        except OSError:
            return ""
        return ""

    def project_toolchain_file(self):
        candidates = [
            os.path.join(self.project_dir, "cmake", "gcc-arm-none-eabi.cmake"),
            os.path.join(self.project_dir, "arm-gcc-toolchain.cmake"),
        ]
        for path in candidates:
            if os.path.exists(path):
                return os.path.normpath(path)
        return ""

    def generate_toolchain(self):
        toolchain_path = os.path.join(self.build_dir, "embedded-toolchain.cmake")
        content = """
set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR arm)
set(CMAKE_C_COMPILER arm-none-eabi-gcc)
set(CMAKE_CXX_COMPILER arm-none-eabi-g++)
set(CMAKE_ASM_COMPILER arm-none-eabi-gcc)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
set(CMAKE_OBJCOPY arm-none-eabi-objcopy)
set(CMAKE_SIZE arm-none-eabi-size)
"""
        with open(toolchain_path, "w", encoding='utf-8') as f:
            f.write(content.strip())
        return toolchain_path

    def resolve_toolchain_file(self):
        cached = self.cached_toolchain_file()
        if cached:
            return cached
        project_toolchain = self.project_toolchain_file()
        if project_toolchain:
            return project_toolchain
        return self.generate_toolchain()

    def run(self):
        try:
            env = os.environ.copy()
            env["PATH"] = os.pathsep.join(
                [CMAKE_BIN, NINJA_BIN, ARM_GCC_BIN, env.get("PATH", "")])

            if self.do_clean and os.path.exists(self.build_dir):
                self.log_signal.emit("<span style='color: #98c379;'>Cleaning build directory...</span><br>")
                shutil.rmtree(self.build_dir)
            if not os.path.exists(self.build_dir):
                os.makedirs(self.build_dir)

            toolchain_file = self.resolve_toolchain_file()

            cmake_cmd = [
                "cmake", "-S", self.project_dir, "-B", self.build_dir, "-G", "Ninja",
                f"-DCMAKE_TOOLCHAIN_FILE={toolchain_file}",
                f"-DCMAKE_BUILD_TYPE={self.build_type}"
            ]

            if self.cmake_options.strip():
                try:
                    extra_opts = shlex.split(self.cmake_options)
                    cmake_cmd.extend(extra_opts)
                except Exception as e:
                    self.log_signal.emit(
                        f"<span style='color: #e06c75;'>[Error] Failed to parse CMake options: "
                        f"{html.escape(str(e))}</span><br>"
                    )
                    self.finished_signal.emit(False)
                    return

            self.log_signal.emit("<br><span style='color: #c678dd; font-weight: bold;'>[1/2] Configuring CMake</span><br>")
            if not self.run_cmd(cmake_cmd, self.project_dir, env):
                self.finished_signal.emit(False)
                return

            build_cmd = ["cmake", "--build", self.build_dir]
            self.log_signal.emit("<br><span style='color: #c678dd; font-weight: bold;'>[2/2] Building Ninja</span><br>")
            if not self.run_cmd(build_cmd, self.project_dir, env):
                self.finished_signal.emit(False)
                return

            self.finished_signal.emit(True)
        except Exception as e:
            self.log_signal.emit(
                f"<br><span style='color: #e06c75;'>[Exception] {html.escape(str(e))}</span><br>"
            )
            self.finished_signal.emit(False)
