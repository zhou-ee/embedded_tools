import ast
import os
import queue
import re
import shutil
import subprocess
import threading
import time

from core.process_utils import hidden_subprocess_kwargs
from core.runtime_paths import get_source_root_dir, get_tools_dir


def find_arm_gdb():
    exe_name = "arm-none-eabi-gdb.exe" if os.name == "nt" else "arm-none-eabi-gdb"
    candidates = [
        get_tools_dir() / "gcc-arm-none-eabi" / "bin" / exe_name,
        get_source_root_dir() / "tools" / "gcc-arm-none-eabi" / "bin" / exe_name,
        get_source_root_dir().parent / "tools" / "gcc-arm-none-eabi" / "bin" / exe_name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return shutil.which("arm-none-eabi-gdb") or shutil.which("gdb") or ""


def _mi_quote_arg(text):
    escaped = str(text or "").replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _mi_unescape(text):
    try:
        return ast.literal_eval(f'"{text}"')
    except Exception:
        return str(text).replace('\\"', '"').replace("\\\\", "\\")


def _mi_field(line, field):
    prefix = f'{field}="'
    start = line.find(prefix)
    if start < 0:
        return ""
    i = start + len(prefix)
    out = []
    escaped = False
    while i < len(line):
        ch = line[i]
        if escaped:
            out.append("\\" + ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == '"':
            break
        else:
            out.append(ch)
        i += 1
    return _mi_unescape("".join(out))


def _mi_stream_text(lines):
    parts = []
    for line in lines or []:
        if len(line) < 3 or line[0] not in ("~", "@", "&") or line[1] != '"':
            continue
        end = line.rfind('"')
        if end <= 1:
            continue
        parts.append(_mi_unescape(line[2:end]))
    return "".join(parts)


def _parse_int_value(text):
    value = str(text or "").strip()
    if not value:
        return None
    match = re.search(r"0x[0-9a-fA-F]+|\b\d+\b", value)
    if not match:
        return None
    try:
        return int(match.group(0), 0)
    except ValueError:
        return None


def _parse_address(text):
    value = str(text or "")
    match = re.search(r"0x[0-9a-fA-F]+", value)
    if match:
        try:
            return int(match.group(0), 16)
        except ValueError:
            return None
    return _parse_int_value(value)


class GdbExpressionEvaluator:
    def __init__(self, elf_path="", host="127.0.0.1", port=3333):
        self.elf_path = os.path.normpath(str(elf_path or ""))
        self.host = host
        self.port = int(port or 3333)
        self.process = None
        self._reader = None
        self._lines = queue.Queue()
        self._token = 0
        self._connected = False
        self._last_error = ""

    @property
    def last_error(self):
        return self._last_error

    def is_running(self):
        return bool(self.process and self.process.poll() is None)

    def close(self):
        process = self.process
        self.process = None
        self._connected = False
        if not process:
            return
        try:
            if process.poll() is None and process.stdin:
                try:
                    process.stdin.write("-gdb-exit\n")
                    process.stdin.flush()
                except Exception:
                    pass
                try:
                    process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        process.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        process.kill()
        except Exception:
            pass

    def _start_process(self):
        if self.is_running():
            return True
        gdb = find_arm_gdb()
        if not gdb:
            self._last_error = "arm-none-eabi-gdb.exe not found."
            return False

        try:
            self.process = subprocess.Popen(
                [gdb, "--interpreter=mi2", "--quiet", "--nx"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **hidden_subprocess_kwargs(),
            )
        except Exception as exc:
            self.process = None
            self._last_error = f"Failed to start GDB: {exc}"
            return False

        self._lines = queue.Queue()

        def read_loop():
            try:
                stdout = self.process.stdout if self.process else None
                while stdout:
                    line = stdout.readline()
                    if not line:
                        break
                    self._lines.put(line.rstrip("\r\n"))
            except Exception:
                pass

        self._reader = threading.Thread(target=read_loop, name="gdb-mi-reader", daemon=True)
        self._reader.start()
        return True

    def _send_command(self, command, timeout=3.0):
        if not self.is_running() or not self.process.stdin:
            raise RuntimeError("GDB is not running.")

        self._token += 1
        token = str(self._token)
        self.process.stdin.write(f"{token}{command}\n")
        self.process.stdin.flush()

        deadline = time.monotonic() + float(timeout or 3.0)
        collected = []
        while time.monotonic() < deadline:
            try:
                line = self._lines.get(timeout=min(0.05, max(0.01, deadline - time.monotonic())))
            except queue.Empty:
                continue
            collected.append(line)
            if line.startswith(f"{token}^"):
                return line, collected
        raise TimeoutError("GDB command timed out.")

    def connect(self):
        if self._connected and self.is_running():
            return True
        if not self._start_process():
            return False

        try:
            for command in (
                "-gdb-set pagination off",
                "-gdb-set confirm off",
                "-gdb-set target-async off",
                "-gdb-set print object off",
                "-gdb-set print pretty off",
            ):
                try:
                    self._send_command(command, timeout=2.0)
                except Exception:
                    pass
            if self.elf_path and os.path.exists(self.elf_path):
                self._send_command(f"-file-exec-and-symbols {_mi_quote_arg(self.elf_path)}", timeout=5.0)
            result, _ = self._send_command(
                f"-target-select remote {self.host}:{self.port}",
                timeout=6.0,
            )
            if "^error" in result:
                self._last_error = _mi_field(result, "msg") or result
                return False
            for command in ("-thread-info", "-stack-info-frame"):
                try:
                    self._send_command(command, timeout=1.5)
                except Exception:
                    pass
            self._connected = True
            self._last_error = ""
            return True
        except Exception as exc:
            self._last_error = str(exc)
            self.close()
            return False

    def evaluate(self, expression):
        expr = str(expression or "").strip()
        if not expr:
            return {"ok": False, "value": "", "error": "Empty expression."}
        if not self.connect():
            return {"ok": False, "value": "", "error": self._last_error or "GDB is not connected."}
        try:
            result, _ = self._send_command(
                f"-data-evaluate-expression {_mi_quote_arg(expr)}",
                timeout=3.0,
            )
        except Exception as exc:
            self._last_error = str(exc)
            return {"ok": False, "value": "", "error": str(exc)}

        if "^done" in result:
            return {"ok": True, "value": _mi_field(result, "value"), "error": ""}
        self._last_error = _mi_field(result, "msg") or result
        return {
            "ok": False,
            "value": "",
            "error": self._last_error,
        }

    def expression_type(self, expression):
        expr = str(expression or "").strip()
        if not expr:
            return ""
        if not self.connect():
            return ""

        var_name = ""
        try:
            result, _ = self._send_command(
                f"-var-create - * {_mi_quote_arg(expr)}",
                timeout=3.0,
            )
            if "^done" not in result:
                self._last_error = _mi_field(result, "msg") or result
                return ""
            var_name = _mi_field(result, "name")
            return _mi_field(result, "type")
        except Exception as exc:
            self._last_error = str(exc)
            return ""
        finally:
            if var_name:
                try:
                    self._send_command(f"-var-delete {var_name}", timeout=1.0)
                except Exception:
                    pass

    def expression_size(self, expression):
        result = self.evaluate(f"sizeof({expression})")
        if not result.get("ok"):
            return 0
        return int(_parse_int_value(result.get("value")) or 0)

    def expression_address(self, expression):
        expr = str(expression or "").strip()
        if not expr:
            return None, "Empty expression."
        result = self.evaluate(f"&({expr})")
        if not result.get("ok"):
            return None, str(result.get("error") or "Expression is not addressable.")
        addr = _parse_address(result.get("value"))
        if addr is None:
            return None, f"Could not parse expression address: {result.get('value') or ''}"
        return addr, ""

    def console_command(self, command):
        if not self.connect():
            return {"ok": False, "text": "", "error": self._last_error or "GDB is not connected."}
        try:
            result, lines = self._send_command(
                f"-interpreter-exec console {_mi_quote_arg(command)}",
                timeout=3.0,
            )
        except Exception as exc:
            self._last_error = str(exc)
            return {"ok": False, "text": "", "error": str(exc)}

        if "^done" in result:
            return {"ok": True, "text": _mi_stream_text(lines), "error": ""}
        self._last_error = _mi_field(result, "msg") or result
        return {"ok": False, "text": _mi_stream_text(lines), "error": self._last_error}

    def inspect_expression(self, expression):
        expr = str(expression or "").strip()
        if not expr:
            return {"ok": False, "value": "", "error": "Empty expression."}

        value_result = self.evaluate(expr)
        if not value_result.get("ok"):
            return {
                "ok": False,
                "value": "",
                "type_name": "",
                "size": 0,
                "address": None,
                "addressable": False,
                "error": str(value_result.get("error") or "Invalid expression."),
            }

        type_name = self.expression_type(expr)
        if not type_name:
            whatis = self.console_command(f"whatis {expr}")
            match = re.search(r"type\s*=\s*(.+)", str(whatis.get("text") or ""))
            if match:
                type_name = match.group(1).strip()
        if not type_name:
            ptype = self.console_command(f"ptype {expr}")
            match = re.search(r"type\s*=\s*(.+)", str(ptype.get("text") or ""))
            if match:
                type_name = match.group(1).strip().splitlines()[0].strip()

        size = self.expression_size(expr)
        if not size and type_name:
            size_result = self.evaluate(f"sizeof(({type_name})0)")
            if size_result.get("ok"):
                size = int(_parse_int_value(size_result.get("value")) or 0)
        address, address_error = self.expression_address(expr)
        return {
            "ok": True,
            "value": str(value_result.get("value") or ""),
            "type_name": str(type_name or ""),
            "size": int(size or 0),
            "address": address,
            "addressable": address is not None,
            "error": "",
            "address_error": address_error,
        }
