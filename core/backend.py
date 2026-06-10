import logging
import os
import sys
import subprocess
import shutil
import time
import socket
import re

# pyOCD loads on first use so startup stays light and missing pyOCD cannot crash the app.
ConnectHelper = None
TransferError = Exception
TransferTimeoutError = Exception
PYOCD_AVAILABLE = None
PYOCD_IMPORT_ERROR = ""


def ensure_pyocd_loaded():
    global ConnectHelper, TransferError, TransferTimeoutError
    global PYOCD_AVAILABLE, PYOCD_IMPORT_ERROR

    if PYOCD_AVAILABLE is not None:
        return PYOCD_AVAILABLE

    try:
        from pyocd.core.helpers import ConnectHelper as _ConnectHelper
        from pyocd.core.exceptions import (
            TransferError as _TransferError,
            TransferTimeoutError as _TransferTimeoutError,
        )
        ConnectHelper = _ConnectHelper
        TransferError = _TransferError
        TransferTimeoutError = _TransferTimeoutError
        PYOCD_AVAILABLE = True
        PYOCD_IMPORT_ERROR = ""
    except Exception as exc:
        ConnectHelper = None
        TransferError = Exception
        TransferTimeoutError = Exception
        PYOCD_AVAILABLE = False
        PYOCD_IMPORT_ERROR = str(exc)

    return PYOCD_AVAILABLE

logging.getLogger("pyocd").setLevel(logging.WARNING)


# ==========================================
# OpenOCD TCP Tcl RPC 客户端
# ==========================================
class OpenOCDClient:
    def __init__(self, host="127.0.0.1", port=6666):
        self.host = host
        self.port = port
        self.sock = None

    def connect(self):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(2.0)
            self.sock.connect((self.host, self.port))
            return True
        except Exception:
            self.sock = None
            return False

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except:
                pass
            self.sock = None

    def send_command(self, cmd):
        if not self.sock:
            raise ConnectionError("Not connected to OpenOCD")
        try:
            # 发送以 0x1a (Ctrl+Z) 结尾的命令
            self.sock.sendall(cmd.encode('utf-8') + b'\x1a')
            
            # 接收以 0x1a 结尾的返回值
            response = bytearray()
            while True:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                response.extend(chunk)
                if response and response[-1] == 0x1a:
                    break
            if response and response[-1] == 0x1a:
                response.pop()  # 移去结尾的 0x1a
            return response.decode('utf-8', 'replace')
        except Exception as e:
            self.close()
            raise ConnectionError(f"OpenOCD Tcl RPC communication error: {e}")


# ==========================================
# PyOCD 底层接口实现
# ==========================================
class PyOCDBackend:
    def __init__(self, target_type=None):
        self.target_type = target_type if (target_type and target_type.strip()) else None
        self.resolved_target_type = ""
        self.last_error = ""
        self.session = None
        self.target = None

        self.objcopy = shutil.which("arm-none-eabi-objcopy") or shutil.which("objcopy")

    def probe_check(self):
        self.last_error = ""
        if not ensure_pyocd_loaded():
            self.last_error = "pyocd is not available in the current environment."
            if PYOCD_IMPORT_ERROR:
                self.last_error += f" ({PYOCD_IMPORT_ERROR})"
            return False
        try:
            probes = ConnectHelper.get_all_connected_probes(blocking=False)
            if not probes:
                self.last_error = "No debug probe detected by pyocd."
            return bool(probes)
        except Exception as e:
            self.last_error = str(e)
            return False

    def connect(self, mode="attach"):
        if not ensure_pyocd_loaded():
            message = "pyocd is not available in the current environment."
            if PYOCD_IMPORT_ERROR:
                message += f" ({PYOCD_IMPORT_ERROR})"
            raise ImportError(message)
        if self.session and self.session.is_open:
            return True
        try:
            self.last_error = ""
            self.session = ConnectHelper.session_with_chosen_probe(
                target_override=self.target_type,
                options={"connect_mode": mode, "resume_on_disconnect": False, "frequency": 4000000}
            )
            self.session.open()
            self.target = self.session.target
            self.resolved_target_type = self.get_target_name()
            if mode == "attach" and self.target.is_halted():
                self.target.resume()
            return True
        except Exception as e:
            self.last_error = str(e)
            self.close()
            return False

    def close(self):
        if self.session:
            try: self.session.close()
            except: pass
        self.session = None
        self.target = None
        self.resolved_target_type = ""

    def get_target_name(self):
        if self.session is not None:
            board = getattr(self.session, "board", None)
            if board is not None:
                board_target = getattr(board, "target_type", "") or ""
                if str(board_target).strip():
                    return str(board_target).strip()

        if self.target is not None:
            target_type = getattr(self.target, "target_type", "") or ""
            if str(target_type).strip():
                return str(target_type).strip()

            part_number = getattr(self.target, "part_number", "") or ""
            if str(part_number).strip():
                return str(part_number).strip()

            name = getattr(self.target, "name", "") or ""
            if str(name).strip():
                return str(name).strip()

        return self.target_type or "cortex_m"

    def is_connected(self):
        return self.session is not None and self.session.is_open

    def is_halted(self):
        if not self.target: return False
        try:
            return self.target.is_halted()
        except (TransferError, TransferTimeoutError):
            return False
        except Exception as e:
            self.close()
            raise ConnectionError(f"USB Fatal Error: {e}")

    def halt(self):
        if not self.target: return False
        try:
            if not self.target.is_halted(): self.target.halt()
            return True
        except Exception as e:
            self.close()
            raise ConnectionError(f"USB Fatal Error: {e}")

    def resume(self):
        if not self.target: return False
        try:
            if self.target.is_halted(): self.target.resume()
            return True
        except Exception as e:
            self.close()
            raise ConnectionError(f"USB Fatal Error: {e}")

    def step(self):
        if not self.target:
            return False
        try:
            if self.target.is_halted():
                self.target.step()
            return True
        except Exception as e:
            self.close()
            raise ConnectionError(f"USB Fatal Error: {e}")

    def reset(self):
        if not self.target: return
        try: self.target.reset()
        except Exception as e:
            self.close()
            raise ConnectionError(f"USB Fatal Error: {e}")

    def read_bytes(self, addr, size):
        if not self.target:
            raise ConnectionError("Target not connected")
        try:
            data_list = self.target.read_memory_block8(addr, size)
            return bytes(data_list)
        except (TransferError, TransferTimeoutError):
            return None
        except Exception as e:
            self.close()
            raise ConnectionError(f"USB Fatal Error: {e}")

    def write_bytes(self, addr, data: bytes):
        if not self.target:
            raise ConnectionError("Target not connected")
        try:
            self.target.write_memory_block8(addr, list(data))
            return True
        except (TransferError, TransferTimeoutError):
            return False
        except Exception as e:
            self.close()
            raise ConnectionError(f"USB Fatal Error: {e}")

    def set_breakpoint(self, addr):
        if not self.target: return
        try:
            self.target.set_breakpoint(addr & ~1)
            self._flush_pyocd_breakpoints()
        except Exception as e:
            print(f"PyOCD set_breakpoint failed: {e}")

    def remove_breakpoint(self, addr):
        if not self.target: return
        try:
            self.target.remove_breakpoint(addr & ~1)
            self._flush_pyocd_breakpoints()
        except Exception as e:
            print(f"PyOCD remove_breakpoint failed: {e}")

    def read_core_register(self, name):
        if not self.target: return 0
        try:
            # pyocd target read_core_register accepts register string name (lowercase)
            return self.target.read_core_register(name.lower())
        except Exception:
            return 0

    def _flush_pyocd_breakpoints(self):
        if not self.target:
            return

        core = None
        try:
            core = self.target.selected_core_or_raise
        except Exception:
            core = getattr(self.target, "selected_core", None)

        try:
            bp_manager = getattr(core, "bp_manager", None) if core is not None else None
            if bp_manager is not None:
                bp_manager.flush()
        except Exception as e:
            print(f"PyOCD breakpoint flush failed: {e}")

        try:
            self.target.flush()
        except Exception as e:
            print(f"PyOCD target flush failed: {e}")


# ==========================================
# OpenOCD 底层接口实现
# ==========================================
class OpenOCDBackend:
    def __init__(self, target_type=None, cfg_file=None, openocd_exe=None):
        self.target_type = target_type
        self.cfg_file = cfg_file
        self.openocd_exe = openocd_exe or shutil.which("openocd") or "openocd"
        self.client = OpenOCDClient()
        self.proc = None
        self.is_connected_flag = False
        self.last_error = ""

    def probe_check(self):
        # 只要能找到 OpenOCD 可执行文件，即判定可用
        # 如果提供了 cfg 路径则检测其是否存在
        self.last_error = ""
        if not shutil.which(self.openocd_exe) and not os.path.exists(self.openocd_exe):
            self.last_error = f"OpenOCD executable not found: {self.openocd_exe}"
            return False
        if self.cfg_file and not os.path.exists(self.cfg_file):
            self.last_error = f"OpenOCD config file not found: {self.cfg_file}"
            return False
        return True

    def connect(self, mode="attach"):
        self.last_error = ""
        # 1. 尝试直接连接已有的 OpenOCD 守护进程 (避免多实例冲突)
        if self.client.connect():
            try:
                self.client.send_command("init")
                self.client.send_command("poll")
                self.is_connected_flag = True
                return True
            except Exception as e:
                self.last_error = f"Existing OpenOCD Tcl init failed: {e}"
                self.client.close()

        # 2. 本地不存在运行实例，生成子进程打开 OpenOCD
        if not self.cfg_file or not os.path.exists(self.cfg_file):
            self.last_error = f"OpenOCD config file not found: {self.cfg_file or '(not selected)'}"
            return False

        cmd = [self.openocd_exe, "-f", self.cfg_file]
        # 添加内置的 scripts 查询路径
        exe_dir = os.path.dirname(self.openocd_exe)
        script_dir_1 = os.path.abspath(os.path.join(exe_dir, "..", "share", "openocd", "scripts"))
        script_dir_2 = os.path.abspath(os.path.join(exe_dir, "scripts"))
        if os.path.exists(script_dir_1):
            cmd += ["-s", script_dir_1]
        elif os.path.exists(script_dir_2):
            cmd += ["-s", script_dir_2]

        try:
            startupinfo = subprocess.STARTUPINFO() if os.name == 'nt' else None
            if startupinfo: startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            self.proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )
            
            # 等待 1.5 秒确保 OpenOCD 启动及占用 USB 设备完毕
            time.sleep(1.5)
            
            if self.client.connect():
                try:
                    self.client.send_command("init")
                    self.client.send_command("poll")
                    self.is_connected_flag = True
                    return True
                except Exception as e:
                    self.last_error = f"OpenOCD Tcl init failed: {e}"
                    print(f"OpenOCD Tcl init failed: {e}")
            
            if not self.last_error:
                self.last_error = "OpenOCD Tcl RPC did not become reachable on 127.0.0.1:6666. Check cfg, probe, target power, and USB connection."
            self.close()
            return False
        except Exception as e:
            self.last_error = f"OpenOCD subprocess start failed: {e}"
            print(f"OpenOCD subprocess start failed: {e}")
            self.close()
            return False

    def close(self):
        self.client.close()
        self.is_connected_flag = False
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=1.0)
            except:
                try: self.proc.kill()
                except: pass
            self.proc = None

    def is_connected(self):
        return self.is_connected_flag

    def is_halted(self):
        if not self.is_connected(): return False
        try:
            # 查询状态，标准返回诸如 "halted" / "running"
            res = self.client.send_command("[target current] curstate").strip()
            if "halted" in res:
                return True
            if not res: # 如果没拿到结果，用 poll 备用
                poll_res = self.client.send_command("poll")
                if "halted" in poll_res.lower():
                    return True
            return False
        except:
            return False

    def halt(self):
        if not self.is_connected(): return False
        try:
            self.client.send_command("halt")
            return True
        except:
            return False

    def resume(self):
        if not self.is_connected(): return False
        try:
            self.client.send_command("resume")
            return True
        except:
            return False

    def step(self):
        if not self.is_connected(): return False
        try:
            self.client.send_command("step")
            return True
        except:
            return False

    def reset(self):
        if not self.is_connected(): return
        try:
            self.client.send_command("reset run")
        except:
            pass

    def read_bytes(self, addr, size):
        if not self.is_connected():
            raise ConnectionError("Not connected")
        try:
            # Tcl RPC 命令：read_memory address width count
            # 这里宽度使用 8 bits，数量为 size
            res = self.client.send_command(f"read_memory 0x{addr:X} 8 {size}").strip()
            if not res or "error" in res.lower():
                return None
            # 返回一系列数值，OpenOCD 版本不同可能是 10 进制、0x 十六进制或 Tcl list 文本。
            try:
                tokens = re.findall(r'0x[0-9a-fA-F]+|\b\d+\b', res)
                return bytes(int(x, 0) & 0xFF for x in tokens[:size])
            except ValueError:
                return None
        except:
            return None

    def write_bytes(self, addr, data: bytes):
        if not self.is_connected():
            raise ConnectionError("Not connected")
        try:
            # Tcl RPC 命令：write_memory address width {data_list}
            data_str = " ".join(str(b) for b in data)
            self.client.send_command(f"write_memory 0x{addr:X} 8 {{{data_str}}}")
            return True
        except:
            return False

    def set_breakpoint(self, addr):
        if not self.is_connected(): return
        try:
            # Thumb-2 常用 2 字节硬件断点
            self.client.send_command(f"bp 0x{addr & ~1:X} 2 hw")
        except Exception as e:
            print(f"OpenOCD set_breakpoint failed: {e}")

    def remove_breakpoint(self, addr):
        if not self.is_connected(): return
        try:
            self.client.send_command(f"rbp 0x{addr & ~1:X}")
        except Exception as e:
            print(f"OpenOCD remove_breakpoint failed: {e}")

    def read_core_register(self, name):
        if not self.is_connected(): return 0
        try:
            # Tcl RPC 命令：reg [name]
            # 返回文本格式如 "pc (/32): 0x08000100"
            res = self.client.send_command(f"reg {name.lower()}").strip()
            m = re.search(r'0x[0-9a-fA-F]+', res)
            if m:
                return int(m.group(0), 16)
            return 0
        except Exception:
            return 0


# ==========================================
# 调试后端工厂方法
# ==========================================
def create_backend(config):
    backend_type = config.get("backend", "pyocd").lower()
    target_type = config.get("target_type")
    cfg_file = config.get("cfg_file")
    openocd_exe = config.get("openocd_path")

    if backend_type == "openocd":
        return OpenOCDBackend(target_type=target_type, cfg_file=cfg_file, openocd_exe=openocd_exe)
    else:
        return PyOCDBackend(target_type=target_type)
