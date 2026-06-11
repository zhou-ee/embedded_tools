import time
import struct
import multiprocessing
import traceback
import sys
import os
from queue import Empty

# 确保子进程能正确解析路径并导入 core 模块
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

from core.backend import create_backend
from core.conditions import ConditionError, SafeConditionEvaluator
from core.decoder import DataDecoder
from core.types import DebugBreakpoint, SymbolInfo

CMD_STOP = 'STOP'
CMD_CONNECT = 'CONNECT'
CMD_HALT_RESUME = 'HALT_RESUME'
CMD_WRITE_MEM = 'WRITE_MEM'
CMD_UPDATE_TARGETS = 'UPDATE_TARGETS'
CMD_RESET = 'RESET'
CMD_UPDATE_SCOPE_TARGETS = 'UPDATE_SCOPE_TARGETS'
CMD_SET_SCOPE_FREQ = 'SET_SCOPE_FREQ'

# 新增命令类型
CMD_SET_BREAKPOINT = 'SET_BREAKPOINT'
CMD_UPDATE_BREAKPOINT = 'UPDATE_BREAKPOINT'
CMD_REMOVE_BREAKPOINT = 'REMOVE_BREAKPOINT'
CMD_READ_REGS_AND_STACK = 'READ_REGS_AND_STACK'
CMD_CONTINUE = 'CONTINUE'
CMD_HALT = 'HALT'
CMD_STEP_INTO = 'STEP_INTO'
CMD_STEP_OVER = 'STEP_OVER'
CMD_STEP_OUT = 'STEP_OUT'
CMD_UPDATE_ELF_PATH = 'UPDATE_ELF_PATH'
CMD_UPDATE_SVD_PLAN = 'UPDATE_SVD_PLAN'
CMD_READ_SVD_REGISTERS = 'READ_SVD_REGISTERS'

MEMORY_EFFECTIVE_BANDWIDTH_BPS = 750000
MEMORY_READ_OVERHEAD_BYTES = 375
MEMORY_MIN_MERGE_GAP = 16
MEMORY_MAX_MERGE_GAP = 512
MEMORY_MAX_BLOCK_BYTES = 4096
EXPRESSION_MAX_LIVE_READ_BYTES = 8


class MonitorProcess(multiprocessing.Process):
    def __init__(self, cmd_queue, result_queue, scope_data_queue, backend_config):
        super().__init__()
        self.cmd_queue = cmd_queue
        self.result_queue = result_queue
        self.scope_data_queue = scope_data_queue
        self.backend_config = backend_config
        self.backend = None
        self.elf_parser = None
        self._elf_path = str(backend_config.get("elf_path", "") or "")

        self._targets = []
        self._watch_blocks_all = []
        self._watch_blocks_auto = []
        self._watch_blocks_dirty = True
        self._scope_targets = []
        self._scope_blocks = []
        self._scope_freq = 50.0
        self._running = True
        self._breakpoints = {}
        self._held_break_addr = None
        self._temp_breakpoints = {}
        self._suspended_breakpoints = set()
        self._ignore_break_once = {}
        self._condition_eval = SafeConditionEvaluator()
        self._svd_plan = []
        self._gdb_evaluator = None
        self._gdb_retry_time = 0.0
        self._gdb_last_error = ""
        self._expression_infos = {}
        self._last_target_halted = None

    def _merge_policy_for_freq(self, freq_hz):
        freq = max(1.0, float(freq_hz or 1.0))
        bytes_per_sample = MEMORY_EFFECTIVE_BANDWIDTH_BPS / freq
        gap_limit = int(min(
            MEMORY_MAX_MERGE_GAP,
            max(MEMORY_MIN_MERGE_GAP, min(MEMORY_READ_OVERHEAD_BYTES, bytes_per_sample * 0.10))
        ))
        max_block = int(max(64, min(MEMORY_MAX_BLOCK_BYTES, bytes_per_sample * 0.50)))
        return gap_limit, max_block

    def _symbol_read_size(self, sym, min_size=1, default_size=4):
        try:
            raw_size = int(getattr(sym, "size", 0) or 0)
        except (TypeError, ValueError):
            raw_size = 0
        return max(int(min_size), raw_size if raw_size > 0 else int(default_size))

    def _build_memory_blocks(self, symbols, freq_hz, min_size=1, default_size=4):
        entries = []
        for sym in symbols or []:
            if self._is_expression_target(sym):
                continue
            try:
                addr = int(getattr(sym, "addr"))
            except (TypeError, ValueError):
                continue
            size = self._symbol_read_size(sym, min_size=min_size, default_size=default_size)
            entries.append({"sym": sym, "addr": addr, "size": size})

        if not entries:
            return []

        gap_limit, max_block = self._merge_policy_for_freq(freq_hz)
        entries.sort(key=lambda item: item["addr"])
        blocks = []
        current = {
            "start": entries[0]["addr"],
            "end": entries[0]["addr"] + entries[0]["size"],
            "items": [entries[0]],
            "gap_limit": gap_limit,
        }

        for entry in entries[1:]:
            entry_end = entry["addr"] + entry["size"]
            gap = entry["addr"] - current["end"]
            merged_end = max(current["end"], entry_end)
            merged_size = merged_end - current["start"]
            if gap <= gap_limit and merged_size <= max(max_block, entry["size"]):
                current["end"] = merged_end
                current["items"].append(entry)
            else:
                blocks.append(current)
                current = {
                    "start": entry["addr"],
                    "end": entry_end,
                    "items": [entry],
                    "gap_limit": gap_limit,
                }
        blocks.append(current)
        return blocks

    def run(self):
        try:
            self._main_loop()
        except Exception as e:
            tb = traceback.format_exc()
            self.result_queue.put(('ERROR', f"Process Crash: {str(e)}\n{tb}"))
        finally:
            self._safe_close_backend()

    def _safe_close_backend(self):
        if self.backend is not None:
            try:
                self.backend.close()
            except:
                pass
            self.backend = None
        if self._gdb_evaluator is not None:
            try:
                self._gdb_evaluator.close()
            except:
                pass
            self._gdb_evaluator = None
        self._temp_breakpoints.clear()
        self._suspended_breakpoints.clear()
        self._held_break_addr = None
        self._ignore_break_once.clear()
        self._last_target_halted = None

    def _backend_display_name(self):
        return str(self.backend_config.get("backend", "Unknown") or "Unknown").upper()

    def _backend_last_error(self):
        if self.backend is None:
            return ""
        return str(getattr(self.backend, "last_error", "") or "").strip()

    def _connect_failed_message(self, prefix="Connect Failed"):
        detail = self._backend_last_error()
        return f"{prefix}: {detail}" if detail else prefix

    def _load_elf_parser(self):
        elf_path = self._elf_path or str(self.backend_config.get("elf_path", "") or "")
        if not elf_path or not os.path.exists(elf_path):
            self.elf_parser = None
            return
        try:
            from core.elf import ElfParser
            parser = ElfParser(elf_path)
            parser.parse()
            self.elf_parser = parser
        except Exception:
            self.elf_parser = None

    def _update_scope_blocks(self):
        self._scope_blocks = self._build_memory_blocks(
            self._scope_targets,
            self._scope_freq,
            min_size=4,
            default_size=4,
        )

    def _invalidate_watch_blocks(self):
        self._watch_blocks_dirty = True

    def _prune_expression_infos(self):
        active_keys = {self._expression_key(sym) for sym in self._watch_expression_targets()}
        self._expression_infos = {
            key: info for key, info in self._expression_infos.items()
            if key in active_keys
        }

    def _is_expression_target(self, sym):
        return str(getattr(sym, "watch_kind", "") or "") == "expression"

    def _expression_key(self, sym):
        expr = str(getattr(sym, "expression", "") or getattr(sym, "name", "") or "").strip()
        return f"expr:{expr}"

    def _watch_memory_targets(self):
        return [sym for sym in self._targets if not self._is_expression_target(sym)]

    def _watch_expression_targets(self):
        return [sym for sym in self._targets if self._is_expression_target(sym)]

    def _update_watch_blocks(self, watch_interval):
        memory_targets = self._watch_memory_targets()
        auto_targets = [
            sym for sym in memory_targets
            if bool(getattr(sym, "auto_refresh", False))
        ]
        freq = 1.0 / max(0.001, float(watch_interval or 0.2))
        self._watch_blocks_all = self._build_memory_blocks(
            memory_targets,
            freq,
            min_size=1,
            default_size=4,
        )
        self._watch_blocks_auto = self._build_memory_blocks(
            auto_targets,
            freq,
            min_size=1,
            default_size=4,
        )
        self._watch_blocks_dirty = False

    def _watch_blocks_for_state(self, is_halted, watch_interval):
        if self._watch_blocks_dirty:
            self._update_watch_blocks(watch_interval)
        return self._watch_blocks_all if is_halted else self._watch_blocks_auto

    def _close_gdb_evaluator(self):
        if self._gdb_evaluator is None:
            return
        try:
            self._gdb_evaluator.close()
        except:
            pass
        self._gdb_evaluator = None

    def _clear_expression_infos(self):
        self._expression_infos = {}

    def _emit_target_state(self, is_halted=None, force=False):
        if not self.backend or not self.backend.is_connected():
            return
        try:
            halted = bool(self.backend.is_halted() if is_halted is None else is_halted)
        except Exception:
            return
        if force or self._last_target_halted is None or halted != self._last_target_halted:
            self._last_target_halted = halted
            self.result_queue.put(('TARGET_STATE', not halted))

    def _ensure_gdb_evaluator(self, force=False):
        if str(self.backend_config.get("backend", "") or "").lower() != "openocd":
            self._gdb_last_error = "GDB expressions currently require the OpenOCD backend."
            return None
        elf_path = self._elf_path or str(self.backend_config.get("elf_path", "") or "")
        if not elf_path or not os.path.exists(elf_path):
            self._gdb_last_error = "Load an ELF file before evaluating GDB expressions."
            return None
        if self._gdb_evaluator is not None and self._gdb_evaluator.is_running():
            return self._gdb_evaluator

        now = time.perf_counter()
        if not force and now < self._gdb_retry_time:
            return None

        try:
            from core.gdb_evaluator import GdbExpressionEvaluator
            evaluator = GdbExpressionEvaluator(elf_path=elf_path, port=3333)
            if evaluator.connect():
                self._gdb_evaluator = evaluator
                self._gdb_last_error = ""
                return evaluator
            self._gdb_last_error = evaluator.last_error or "Failed to connect GDB to OpenOCD."
            evaluator.close()
        except Exception as exc:
            self._gdb_last_error = str(exc)
        self._gdb_retry_time = time.perf_counter() + 3.0
        return None

    def _is_live_readable_expression(self, info):
        try:
            size = int(info.get("size", 0) or 0)
            address = info.get("address")
            if address is None:
                address = info.get("addr")
            address = int(address)
        except (TypeError, ValueError):
            return False
        if address <= 0 or size <= 0 or size > EXPRESSION_MAX_LIVE_READ_BYTES:
            return False
        type_name = str(info.get("type_name", "") or "").lower()
        if any(token in type_name for token in ("class ", "struct ", "union ")):
            return False
        if "[" in type_name or "]" in type_name:
            return False
        return True

    def _decode_expression_memory(self, info, raw_data):
        address = int(info.get("address") or info.get("addr") or 0)
        size = int(info.get("size", 0) or 0)
        type_name = str(info.get("type_name", "") or "unknown")
        expr = str(info.get("expression", "") or "")
        symbol = SymbolInfo(expr, address, size, type_name)
        value, hex_value = DataDecoder.decode_val(raw_data[:size], symbol)
        return {
            "ok": True,
            "value": value,
            "hex": hex_value,
            "error": "",
            "type_name": type_name,
            "address": address,
            "live": True,
        }

    def _read_expression_memory(self, info):
        try:
            address = int(info.get("address") or info.get("addr") or 0)
            size = int(info.get("size", 0) or 0)
        except (TypeError, ValueError):
            return {"ok": False, "value": "", "error": "Expression address is invalid."}
        if not self.backend or not self.backend.is_connected():
            return {"ok": False, "value": "", "error": "Target is not connected."}
        if address <= 0 or size <= 0:
            return {"ok": False, "value": "", "error": "Expression is not addressable."}
        raw_data = self.backend.read_bytes(address, size)
        if raw_data is None or len(raw_data) < size:
            return {"ok": False, "value": "", "error": f"Could not read expression memory at 0x{address:X}."}
        return self._decode_expression_memory(info, raw_data)

    def _inspect_expression_target(self, sym, evaluator):
        expr = str(getattr(sym, "expression", "") or getattr(sym, "name", "") or "").strip()
        key = self._expression_key(sym)
        if not expr:
            info = {
                "ok": False,
                "expression": expr,
                "error": "Empty expression.",
                "checked_at": time.perf_counter(),
            }
            self._expression_infos[key] = info
            return info

        info = {}
        for attempt in range(3):
            info = evaluator.inspect_expression(expr)
            if self._expression_inspect_complete(info):
                break
            if attempt < 2:
                time.sleep(0.10 + attempt * 0.05)
        info["expression"] = expr
        info["checked_at"] = time.perf_counter()
        if info.get("ok"):
            try:
                info["size"] = int(info.get("size", 0) or 0)
            except (TypeError, ValueError):
                info["size"] = 0
            info["live_read"] = self._is_live_readable_expression(info)
        else:
            info["live_read"] = False
        self._expression_infos[key] = info
        return info

    def _expression_inspect_complete(self, info):
        if not isinstance(info, dict) or not info.get("ok"):
            return False
        try:
            size = int(info.get("size", 0) or 0)
        except (TypeError, ValueError):
            size = 0
        if not str(info.get("type_name", "") or "").strip():
            return False
        if size <= 0:
            return False
        if info.get("address") is None:
            return False
        return True

    def _expression_result_from_cache(self, sym, is_halted):
        key = self._expression_key(sym)
        info = self._expression_infos.get(key)
        if not info:
            return None
        if info.get("live_read"):
            return self._read_expression_memory(info)
        if info.get("ok"):
            if is_halted:
                return None
            return {
                "ok": True,
                "value": str(info.get("value", "") or "-"),
                "hex": "",
                "error": "" if is_halted else "Halt target to refresh this expression.",
                "type_name": str(info.get("type_name", "") or ""),
                "live": False,
            }
        if is_halted and time.perf_counter() - float(info.get("checked_at", 0.0) or 0.0) > 0.5:
            return None
        return {
            "ok": False,
            "value": "",
            "hex": "",
            "error": str(info.get("error", "") or "Invalid expression."),
        }

    def _evaluate_watch_expressions(self, is_halted):
        expr_targets = self._watch_expression_targets()
        if not expr_targets:
            return {}

        results = {}
        pending = []
        for sym in expr_targets:
            cached = self._expression_result_from_cache(sym, is_halted)
            if cached is not None:
                results[self._expression_key(sym)] = cached
            else:
                pending.append(sym)

        if not pending:
            return results
        if not is_halted:
            for sym in pending:
                results[self._expression_key(sym)] = {
                    "ok": False,
                    "value": "-",
                    "hex": "",
                    "error": "Halt target once to validate this expression.",
                }
            return results

        evaluator = self._ensure_gdb_evaluator(force=True)
        if evaluator is None:
            error = self._gdb_last_error or "GDB expression evaluator is not available."
            for sym in pending:
                results[self._expression_key(sym)] = {"value": "", "error": error}
            return results

        for sym in pending:
            key = self._expression_key(sym)
            info = self._inspect_expression_target(sym, evaluator)
            if info.get("live_read"):
                results[key] = self._read_expression_memory(info)
            elif info.get("ok"):
                results[key] = {
                    "ok": True,
                    "value": str(info.get("value", "") or "-"),
                    "hex": "",
                    "error": "",
                    "type_name": str(info.get("type_name", "") or ""),
                    "live": False,
                }
            else:
                results[key] = {
                    "ok": False,
                    "value": "",
                    "hex": "",
                    "error": str(info.get("error", "") or "Invalid expression."),
                }
        return results

    def _main_loop(self):
        self.backend = create_backend(self.backend_config)
        self._load_elf_parser()

        next_watch_time = 0.0
        next_scope_time = 0.0
        next_connection_retry_time = 0.0

        scope_batch_buffer = []
        last_flush_time = 0.0

        base_real_time = time.time()
        base_perf_time = time.perf_counter()

        while self._running:
            # 1. 优先处理主进程下发的命令
            while True:
                try:
                    cmd, payload = self.cmd_queue.get_nowait()
                    self._handle_command(cmd, payload)
                    if not self._running:
                        self._safe_close_backend()
                        return
                except Empty:
                    break
                except Exception:
                    break

            now = time.perf_counter()

            # 【核心护盾 1】：严格的安全校验，断线检测
            if self.backend is None or not self.backend.is_connected():
                if now >= next_connection_retry_time:
                    self.result_queue.put(
                        ('STATUS', "Lost connection. Waiting..."))
                    self._safe_close_backend()
                    time.sleep(0.2)

                    self.backend = create_backend(self.backend_config)
                    self._load_elf_parser()
                    if self.backend.probe_check():
                        try:
                            if self.backend.connect(mode="attach"):
                                display_name = self.backend_config.get("backend", "Unknown").upper()
                                self.result_queue.put(
                                    ('STATUS', f"Monitoring ({display_name}): Connected"))
                                self._apply_enabled_breakpoints()
                                self._emit_target_state(force=True)
                        except Exception:
                            pass
                    else:
                        detail = self._backend_last_error()
                        if detail:
                            self.result_queue.put(
                                ('STATUS', f"Waiting for backend: {detail}"))
                    next_connection_retry_time = time.perf_counter() + 1.0
                time.sleep(0.05)
                continue

            scope_interval = 1.0 / max(1.0, self._scope_freq)
            watch_interval = 0.2

            # --- 示波器高频块读取 ---
            scope_fatal = False
            if self._scope_blocks and now >= next_scope_time:
                data_point = {}
                for block in self._scope_blocks:
                    try:
                        read_size = block['end'] - block['start']
                        val_bytes = self.backend.read_bytes(block['start'],
                                                            read_size)

                        if val_bytes and len(val_bytes) >= read_size:
                            for item in block['items']:
                                sym = item['sym']
                                offset = item['addr'] - block['start']
                                size = item['size']
                                raw_chunk = val_bytes[offset:offset + size]

                                tn = sym.type_name.lower()
                                if "float" in tn and size == 4:
                                    val = struct.unpack('<f', raw_chunk)[0]
                                elif "double" in tn and size == 8:
                                    val = struct.unpack('<d', raw_chunk)[0]
                                else:
                                    signed = not ("u" in tn or "uint" in tn)
                                    val = int.from_bytes(raw_chunk, 'little',
                                                         signed=signed)
                                data_point[sym.addr] = val
                    except Exception:
                        scope_fatal = True
                        break

                if scope_fatal:
                    self._safe_close_backend()
                    continue

                if data_point:
                    accurate_ts = base_real_time + (
                                time.perf_counter() - base_perf_time)
                    scope_batch_buffer.append((accurate_ts, data_point))

                next_scope_time += scope_interval
                if time.perf_counter() - next_scope_time > 0.05:
                    next_scope_time = time.perf_counter()

            if scope_batch_buffer and (now - last_flush_time >= 0.033):
                try:
                    self.scope_data_queue.put_nowait(
                        ('DATA', scope_batch_buffer))
                except:
                    pass
                scope_batch_buffer = []
                last_flush_time = now

            # --- 常规低频监视 ---
            if now >= next_watch_time:
                results, stl_results = {}, {}
                watch_fatal = False
                try:
                    is_halted = self.backend.is_halted()
                    if is_halted:
                        self._service_breakpoint_state()
                        is_halted = self.backend.is_halted()
                    self._emit_target_state(is_halted)

                    watch_blocks = self._watch_blocks_for_state(is_halted, watch_interval)
                    for block in watch_blocks:
                        try:
                            read_size = block['end'] - block['start']
                            data = self.backend.read_bytes(block['start'], read_size)
                            if data is None or len(data) < read_size:
                                continue
                            for item in block['items']:
                                sym = item['sym']
                                addr = item['addr']
                                size = item['size']
                                offset = addr - block['start']
                                chunk = data[offset:offset + size]
                                results[addr] = chunk
                                if is_halted:
                                    self._extract_stl(sym, 0, addr, chunk, stl_results)
                        except Exception:
                            watch_fatal = True
                            break
                    results.update(self._evaluate_watch_expressions(is_halted))
                except Exception:
                    watch_fatal = True

                if watch_fatal:
                    self._safe_close_backend()
                    continue

                if results:
                    self.result_queue.put(('DATA', (results, stl_results)))
                next_watch_time = time.perf_counter() + watch_interval

            if not self._scope_targets:
                time.sleep(0.01)
            else:
                remain = min(next_scope_time,
                             next_watch_time) - time.perf_counter()
                if remain > 0.005:
                    time.sleep(0.001)
                else:
                    pass

    def _handle_command(self, cmd, payload):
        if cmd == CMD_STOP:
            self._running = False
        elif cmd == CMD_CONNECT:
            if self.backend is None:
                self.backend = create_backend(self.backend_config)
            try:
                display_name = self._backend_display_name()
                self.result_queue.put(('STATUS', f"Connecting ({display_name})..."))
                if hasattr(self.backend, "probe_check") and not self.backend.probe_check():
                    self.result_queue.put(('ERROR', self._connect_failed_message("Backend check failed")))
                    return
                if self.backend.connect(mode="attach"):
                    resolved_target = ""
                    if hasattr(self.backend, "get_target_name"):
                        resolved_target = str(self.backend.get_target_name() or "").strip()
                    status = f"Connected ({display_name})"
                    if resolved_target:
                        status += f" | target={resolved_target}"
                    self.result_queue.put(('STATUS', status))
                    self._apply_enabled_breakpoints()
                    self._emit_target_state(force=True)
                else:
                    self.result_queue.put(('ERROR', self._connect_failed_message()))
            except Exception as e:
                self.result_queue.put(('ERROR', str(e)))
        elif cmd == CMD_HALT_RESUME:
            if self.backend and self.backend.is_connected():
                try:
                    if self.backend.is_halted():
                        self._resume_from_halt()
                        self.result_queue.put(('STATUS', "Resumed"))
                    else:
                        self.backend.halt()
                        self.result_queue.put(('STATUS', "Halted"))
                except Exception as e:
                    self.result_queue.put(('ERROR', f"Control Error: {e}"))
        elif cmd == CMD_CONTINUE:
            self._command_continue()
        elif cmd == CMD_HALT:
            self._command_halt()
        elif cmd == CMD_STEP_INTO:
            self._command_step_into()
        elif cmd == CMD_STEP_OVER:
            self._command_step_over()
        elif cmd == CMD_STEP_OUT:
            self._command_step_out()
        elif cmd == CMD_UPDATE_ELF_PATH:
            self._elf_path = str(payload or "")
            self._load_elf_parser()
            self._close_gdb_evaluator()
            self._clear_expression_infos()
            self._invalidate_watch_blocks()
        elif cmd == CMD_UPDATE_SVD_PLAN:
            self._svd_plan = payload or []
        elif cmd == CMD_WRITE_MEM:
            addr, data = payload
            if self.backend and self.backend.is_connected():
                try:
                    self.backend.write_bytes(addr, data)
                except Exception as e:
                    self.result_queue.put(('ERROR', f"Write Error: {e}"))
        elif cmd == CMD_UPDATE_TARGETS:
            self._targets = payload or []
            self._prune_expression_infos()
            self._invalidate_watch_blocks()
        elif cmd == CMD_RESET:
            if self.backend and self.backend.is_connected():
                try:
                    self._clear_all_temp_breakpoints()
                    self._restore_suspended_breakpoints()
                    self._held_break_addr = None
                    self._ignore_break_once.clear()
                    self.backend.reset()
                    self.result_queue.put(('STATUS', "Reset Target"))
                except:
                    pass
        elif cmd == CMD_UPDATE_SCOPE_TARGETS:
            self._scope_targets = payload
            self._update_scope_blocks()
        elif cmd == CMD_SET_SCOPE_FREQ:
            self._scope_freq = float(payload)
            self._update_scope_blocks()
        
        # 新增命令处理
        elif cmd in (CMD_SET_BREAKPOINT, CMD_UPDATE_BREAKPOINT):
            bp = self._coerce_breakpoint(payload)
            if not bp:
                return
            old = self._breakpoints.get(bp.clean_addr)
            if old and self.backend and self.backend.is_connected():
                try:
                    self.backend.remove_breakpoint(old.clean_addr)
                except Exception:
                    pass
            self._breakpoints[bp.clean_addr] = bp
            if self._held_break_addr == bp.clean_addr and not bp.enabled:
                self._held_break_addr = None
            if self.backend and self.backend.is_connected():
                try:
                    if bp.enabled or bp.clean_addr in self._temp_breakpoints:
                        self.backend.set_breakpoint(bp.clean_addr)
                except Exception as e:
                    self.result_queue.put(('STATUS', f"Set Breakpoint Error: {e}"))
        elif cmd == CMD_REMOVE_BREAKPOINT:
            addr = self._clean_addr(payload)
            self._breakpoints.pop(addr, None)
            if self._held_break_addr == addr:
                self._held_break_addr = None
            if self.backend and self.backend.is_connected():
                try:
                    if addr in self._temp_breakpoints:
                        self.backend.set_breakpoint(addr)
                    else:
                        self.backend.remove_breakpoint(addr)
                except Exception as e:
                    self.result_queue.put(('STATUS', f"Remove Breakpoint Error: {e}"))
        elif cmd == CMD_READ_REGS_AND_STACK:
            if self.backend and self.backend.is_connected():
                try:
                    is_halt = self.backend.is_halted()
                    if is_halt:
                        regs, stack_bytes = self._read_regs_and_stack()
                        self.result_queue.put(('REGS_AND_STACK', (regs, stack_bytes)))
                        self._emit_svd_registers()
                    else:
                        self.result_queue.put(('REGS_AND_STACK', (None, b"")))
                except Exception as e:
                    self.result_queue.put(('ERROR', f"Read Registers Failed: {e}"))
        elif cmd == CMD_READ_SVD_REGISTERS:
            if self.backend and self.backend.is_connected():
                try:
                    if self.backend.is_halted():
                        values = self._read_svd_registers()
                        self.result_queue.put(('SVD_REGISTERS', (values, True, "")))
                    else:
                        self.result_queue.put(('SVD_REGISTERS', ({}, False, "CPU running")))
                except Exception as e:
                    self.result_queue.put(('ERROR', f"Read SVD Registers Failed: {e}"))

    def _coerce_breakpoint(self, payload):
        if isinstance(payload, DebugBreakpoint):
            payload.addr = payload.clean_addr
            return payload
        if isinstance(payload, dict):
            try:
                bp = DebugBreakpoint(
                    addr=int(payload.get("addr", 0)) & ~1,
                    label=str(payload.get("label", "")),
                    condition=str(payload.get("condition", "")),
                    enabled=bool(payload.get("enabled", True)),
                    hit_count=int(payload.get("hit_count", 0)),
                    symbol_refs=payload.get("symbol_refs", {}) or {},
                    source_file=str(payload.get("source_file", "")),
                    source_line=int(payload.get("source_line", 0)),
                )
                return bp if bp.addr else None
            except Exception:
                return None
        try:
            return DebugBreakpoint(addr=int(payload) & ~1)
        except Exception:
            return None

    def _clean_addr(self, value):
        if isinstance(value, DebugBreakpoint):
            return value.clean_addr
        if isinstance(value, dict):
            return int(value.get("addr", 0)) & ~1
        return int(value) & ~1

    def _apply_enabled_breakpoints(self):
        if not self.backend or not self.backend.is_connected():
            return
        for bp in self._breakpoints.values():
            if bp.enabled:
                self.backend.set_breakpoint(bp.clean_addr)
        for addr in self._temp_breakpoints:
            self.backend.set_breakpoint(addr)

    def _resume_from_halt(self):
        pc = self.backend.read_core_register("pc") & ~1
        temp_addr, _ = self._find_temp_breakpoint_for_pc(pc)
        if temp_addr is not None:
            self._clear_temp_breakpoint(temp_addr)
            self._restore_suspended_breakpoints()
            self._ignore_break_once.clear()
            self._held_break_addr = None
            self.backend.resume()
            return

        bp = self._find_breakpoint_for_pc(pc)
        if bp:
            self._single_step_over_user_breakpoint(bp)
        else:
            self._ignore_break_once.clear()
            self._held_break_addr = None
        self.backend.resume()

    def _command_continue(self):
        if not self._ensure_connected():
            return
        try:
            if self.backend.is_halted():
                self._resume_from_halt()
            else:
                self.backend.resume()
            self.result_queue.put(('STATUS', "Running"))
        except Exception as e:
            self.result_queue.put(('ERROR', f"Continue failed: {e}"))

    def _command_halt(self):
        if not self._ensure_connected():
            return
        try:
            self.backend.halt()
            self._clear_all_temp_breakpoints()
            self._restore_suspended_breakpoints()
            self._ignore_break_once.clear()
            self._held_break_addr = None
            self.result_queue.put(('STATUS', "Halted"))
            self._emit_regs_and_stack()
        except Exception as e:
            self.result_queue.put(('ERROR', f"Halt failed: {e}"))

    def _command_step_into(self):
        if not self._ensure_halted("step into"):
            return
        try:
            pc = self.backend.read_core_register("pc") & ~1
            bp = self._find_breakpoint_for_pc(pc)
            if bp:
                self._single_step_over_user_breakpoint(bp)
            else:
                self.backend.step()
                self._held_break_addr = None
            self.result_queue.put(('STATUS', "Step into complete"))
            self._emit_regs_and_stack()
        except Exception as e:
            self.result_queue.put(('ERROR', f"Step into failed: {e}"))

    def _command_step_over(self):
        if not self._ensure_halted("step over"):
            return
        try:
            pc = self.backend.read_core_register("pc") & ~1
            bp = self._find_breakpoint_for_pc(pc)
            instr = self._read_thumb_instruction(pc)

            if self._step_over_source_line(pc, bp):
                return

            if instr["is_call"]:
                next_addr = instr["next_addr"]
                if not self._valid_code_addr(next_addr):
                    self.result_queue.put(('STATUS', "Cannot step over: next PC is invalid"))
                    return
                if bp:
                    self._suspend_user_breakpoint(bp.clean_addr)
                if self._set_temp_breakpoint(next_addr, "Step over complete"):
                    self._held_break_addr = None
                    self.backend.resume()
                    self.result_queue.put(('STATUS', f"Step over running to 0x{next_addr:08X}"))
                else:
                    self._restore_suspended_breakpoints()
            else:
                if bp:
                    self._single_step_over_user_breakpoint(bp)
                else:
                    self.backend.step()
                    self._held_break_addr = None
                self.result_queue.put(('STATUS', "Step over complete"))
                self._emit_regs_and_stack()
        except Exception as e:
            self._restore_suspended_breakpoints()
            self.result_queue.put(('ERROR', f"Step over failed: {e}"))

    def _command_step_out(self):
        if not self._ensure_halted("step out"):
            return
        try:
            lr = self.backend.read_core_register("lr") & ~1
            if not self._valid_code_addr(lr):
                self.result_queue.put(('STATUS', f"Cannot step out: invalid LR 0x{lr:08X}"))
                return

            pc = self.backend.read_core_register("pc") & ~1
            bp = self._find_breakpoint_for_pc(pc)
            if bp:
                self._suspend_user_breakpoint(bp.clean_addr)
            if self._set_temp_breakpoint(lr, "Step out complete"):
                self._held_break_addr = None
                self.backend.resume()
                self.result_queue.put(('STATUS', f"Step out running to 0x{lr:08X}"))
            else:
                self._restore_suspended_breakpoints()
        except Exception as e:
            self._restore_suspended_breakpoints()
            self.result_queue.put(('ERROR', f"Step out failed: {e}"))

    def _ensure_connected(self):
        if self.backend and self.backend.is_connected():
            return True
        self.result_queue.put(('STATUS', "Target is not connected"))
        return False

    def _ensure_halted(self, action):
        if not self._ensure_connected():
            return False
        if self.backend.is_halted():
            return True
        self.result_queue.put(('STATUS', f"Cannot {action}: target is running"))
        return False

    def _emit_regs_and_stack(self):
        regs, stack_bytes = self._read_regs_and_stack()
        self.result_queue.put(('REGS_AND_STACK', (regs, stack_bytes)))
        self._emit_svd_registers()

    def _emit_svd_registers(self):
        if not self._svd_plan:
            return
        try:
            values = self._read_svd_registers()
            self.result_queue.put(('SVD_REGISTERS', (values, True, "")))
        except Exception:
            pass

    def _single_step_over_user_breakpoint(self, bp):
        self.backend.remove_breakpoint(bp.clean_addr)
        stepped = False
        try:
            self.backend.step()
            stepped = True
        finally:
            if bp.enabled:
                self.backend.set_breakpoint(bp.clean_addr)
        if stepped:
            self._mark_offset_break_ignored(bp.clean_addr)
        self._held_break_addr = None

    def _mark_offset_break_ignored(self, addr):
        try:
            pc = self.backend.read_core_register("pc") & ~1
            self._ignore_break_once[addr & ~1] = pc
        except Exception:
            pass

    def _suspend_user_breakpoint(self, addr):
        addr = addr & ~1
        bp = self._breakpoints.get(addr)
        if not bp or not bp.enabled or addr in self._suspended_breakpoints:
            return
        self.backend.remove_breakpoint(addr)
        self._suspended_breakpoints.add(addr)

    def _restore_suspended_breakpoints(self):
        if not self.backend or not self.backend.is_connected():
            self._suspended_breakpoints.clear()
            return
        for addr in list(self._suspended_breakpoints):
            bp = self._breakpoints.get(addr)
            if bp and bp.enabled:
                self.backend.set_breakpoint(addr)
        self._suspended_breakpoints.clear()

    def _set_temp_breakpoint(self, addr, reason):
        addr = addr & ~1
        if not self._valid_code_addr(addr):
            return False
        self._temp_breakpoints[addr] = reason
        if not self._is_user_breakpoint_active(addr):
            self.backend.set_breakpoint(addr)
        return True

    def _clear_temp_breakpoint(self, addr):
        addr = addr & ~1
        self._temp_breakpoints.pop(addr, None)
        if not self._is_user_breakpoint_active(addr):
            self.backend.remove_breakpoint(addr)

    def _clear_all_temp_breakpoints(self):
        for addr in list(self._temp_breakpoints.keys()):
            self._clear_temp_breakpoint(addr)

    def _is_user_breakpoint_enabled(self, addr):
        bp = self._breakpoints.get(addr & ~1)
        return bool(bp and bp.enabled)

    def _is_user_breakpoint_active(self, addr):
        addr = addr & ~1
        return self._is_user_breakpoint_enabled(addr) and addr not in self._suspended_breakpoints

    def _valid_code_addr(self, addr):
        addr = int(addr) & ~1
        return 0 < addr < 0xE0000000 and addr not in (0xFFFFFFFE, 0xFFFFFFFC)

    def _read_thumb_instruction(self, pc):
        data = self.backend.read_bytes(pc, 4) or b""
        if len(data) < 2:
            return {"halfword": 0, "is_32bit": False, "is_call": False, "next_addr": pc + 2}

        first = int.from_bytes(data[:2], "little")
        is_32bit = (first & 0xF800) in (0xE800, 0xF000, 0xF800)
        next_addr = pc + (4 if is_32bit else 2)
        second = int.from_bytes(data[2:4], "little") if len(data) >= 4 else 0

        # Thumb BL/BLX immediate and BLX register forms.
        is_bl_imm = is_32bit and (first & 0xF800) == 0xF000 and (second & 0xD000) == 0xD000
        is_blx_reg = (first & 0xFF87) == 0x4780
        return {
            "halfword": first,
            "is_32bit": is_32bit,
            "is_call": bool(is_bl_imm or is_blx_reg),
            "next_addr": next_addr,
        }

    def _step_over_source_line(self, pc, bp):
        if not self.elf_parser:
            return False

        current_file, current_line = self.elf_parser.get_line_by_pc(pc)
        next_file, next_line, next_addr = self.elf_parser.get_next_line_after_pc(
            pc, (current_file, current_line)
        )
        if not next_file or next_line <= 0 or not self._valid_code_addr(next_addr):
            return False

        if bp:
            self._suspend_user_breakpoint(bp.clean_addr)

        if not self._set_temp_breakpoint(next_addr, "Step over complete"):
            self._restore_suspended_breakpoints()
            return False

        self._held_break_addr = None
        self.backend.resume()
        self.result_queue.put(('STATUS', f"Step over running to {os.path.basename(next_file)}:{next_line}"))
        return True

    def _service_breakpoint_state(self):
        if not self.backend or not self.backend.is_connected():
            return
        pc = self.backend.read_core_register("pc") & ~1
        temp_addr, temp_reason = self._find_temp_breakpoint_for_pc(pc)
        if temp_addr is not None:
            self._clear_temp_breakpoint(temp_addr)
            self._restore_suspended_breakpoints()
            self._ignore_break_once.clear()
            self._held_break_addr = None
            self.result_queue.put(('STATUS', temp_reason))
            self._emit_regs_and_stack()
            return

        bp = self._find_breakpoint_for_pc(pc)
        if not bp:
            self._held_break_addr = None
            return
        if self._held_break_addr == bp.clean_addr:
            return

        bp.hit_count += 1
        context = self._read_condition_context(bp)
        should_stop = True
        reason = ""
        if bp.condition.strip():
            try:
                should_stop = self._condition_eval.evaluate(bp.condition, context)
            except ConditionError as exc:
                should_stop = True
                reason = f" condition error: {exc}"

        if should_stop:
            self._clear_all_temp_breakpoints()
            self._restore_suspended_breakpoints()
            self._held_break_addr = bp.clean_addr
            label = bp.label or f"0x{bp.clean_addr:08X}"
            cond_text = f" if {bp.condition}" if bp.condition.strip() else ""
            self.result_queue.put(('STATUS', f"Breakpoint hit: {label}{cond_text}{reason}"))
            self.result_queue.put(('BREAKPOINT_HIT', {
                "addr": bp.clean_addr,
                "hit_count": bp.hit_count,
                "label": bp.label,
                "condition": bp.condition,
            }))
            regs, stack_bytes = self._read_regs_and_stack()
            self.result_queue.put(('REGS_AND_STACK', (regs, stack_bytes)))
            self._emit_svd_registers()
            return

        self.result_queue.put(('BREAKPOINT_HIT', {
            "addr": bp.clean_addr,
            "hit_count": bp.hit_count,
            "label": bp.label,
            "condition": bp.condition,
        }))
        self.result_queue.put(('STATUS', f"Breakpoint skipped: {bp.label or hex(bp.clean_addr)}"))
        try:
            self._single_step_over_user_breakpoint(bp)
            self.backend.resume()
        except Exception as exc:
            self.result_queue.put(('ERROR', f"Conditional breakpoint resume failed: {exc}"))
        self._held_break_addr = None

    def _find_breakpoint_for_pc(self, pc):
        pc = pc & ~1
        candidates = [(pc, 0), ((pc - 2) & ~1, 2), ((pc - 4) & ~1, 4)]
        for addr, offset in candidates:
            if offset and self._should_ignore_offset_break(addr, pc):
                continue
            bp = self._breakpoints.get(addr)
            if bp and bp.enabled:
                return bp
        return None

    def _find_temp_breakpoint_for_pc(self, pc):
        pc = pc & ~1
        candidates = [pc, (pc - 2) & ~1, (pc - 4) & ~1]
        for addr in candidates:
            if addr in self._temp_breakpoints:
                return addr, self._temp_breakpoints[addr]
        return None, ""

    def _should_ignore_offset_break(self, addr, pc):
        ignore_pc = self._ignore_break_once.get(addr)
        if ignore_pc is None:
            return False
        if ignore_pc == pc:
            return True
        self._ignore_break_once.pop(addr, None)
        return False

    def _read_condition_context(self, bp):
        context = {}
        for name in [
            "r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8",
            "r9", "r10", "r11", "r12", "sp", "lr", "pc", "xpsr"
        ]:
            try:
                context[name] = self.backend.read_core_register(name)
                context[name.upper()] = context[name]
            except Exception:
                context[name] = 0
                context[name.upper()] = 0

        for name, sym in (bp.symbol_refs or {}).items():
            try:
                value = self._read_numeric_symbol(sym)
                if value is not None:
                    context[name] = value
            except Exception:
                pass
        return context

    def _read_numeric_symbol(self, sym):
        size = getattr(sym, "size", 0) or 4
        size = max(1, min(int(size), 8))
        data = self.backend.read_bytes(sym.addr, size)
        if not data or len(data) < size:
            return None
        tn = getattr(sym, "type_name", "").lower()
        if "float" in tn and size == 4:
            return struct.unpack("<f", data[:4])[0]
        if "double" in tn and size == 8:
            return struct.unpack("<d", data[:8])[0]
        if "bool" in tn:
            return 1 if data[0] else 0
        signed = not ("uint" in tn or "unsigned" in tn or tn.startswith("u"))
        return int.from_bytes(data[:size], "little", signed=signed)

    def _read_regs_and_stack(self):
        regs = {}
        reg_names = [
            "r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8",
            "r9", "r10", "r11", "r12", "sp", "lr", "pc", "xpsr"
        ]
        for name in reg_names:
            try:
                regs[name] = self.backend.read_core_register(name)
            except Exception:
                regs[name] = 0

        stack_bytes = b""
        sp_val = regs.get("sp", 0)
        if sp_val > 0x10000000:
            try:
                stack_bytes = self.backend.read_bytes(sp_val, 512) or b""
            except Exception:
                pass
        return regs, stack_bytes

    def _read_svd_registers(self):
        values = {}
        if not self._svd_plan or not self.backend or not self.backend.is_connected():
            return values

        for block in self._svd_plan:
            try:
                start = int(self._get_plan_value(block, "start", 0))
                end = int(self._get_plan_value(block, "end", start))
                regs = self._get_plan_value(block, "registers", []) or []
                if end <= start:
                    continue
                size = end - start
                data = self.backend.read_bytes(start, size)
                if not data:
                    continue

                for reg in regs:
                    reg_addr = int(self._get_plan_value(reg, "absolute_address", self._get_plan_value(reg, "addr", 0)))
                    reg_size = max(1, int(self._get_plan_value(reg, "size", 4) or 4))
                    offset = reg_addr - start
                    if offset < 0 or offset + reg_size > len(data):
                        continue
                    chunk = data[offset:offset + reg_size]
                    values[reg_addr] = int.from_bytes(chunk.ljust(reg_size, b"\x00"), "little", signed=False)
            except Exception:
                continue

        return values

    def _get_plan_value(self, obj, key, default=None):
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)

    # ==========================================
    # STL 解析引擎
    # ==========================================
    def _extract_stl(self, n_info, base_offset, addr, full_data, stl_results):
        type_name = getattr(n_info, 'type_name', '')

        if "vector<" in type_name:
            start_off = self._find_exact_offset(getattr(n_info, 'members', []),
                                                ["_M_start"])
            finish_off = self._find_exact_offset(getattr(n_info, 'members', []),
                                                 ["_M_finish"])
            if start_off is None: start_off = 0
            if finish_off is None: finish_off = 4
            req_size = finish_off + 4
            v_data = full_data[
                base_offset:base_offset + req_size] if base_offset + req_size <= len(
                full_data) else self.backend.read_bytes(addr + base_offset,
                                                        req_size)
            if v_data and len(v_data) >= req_size:
                parsed = self._parse_vector_raw(v_data, start_off, finish_off)
                if parsed: stl_results[(addr + base_offset, type_name)] = parsed

        elif "map<" in type_name:
            parent_off = self._find_exact_offset(getattr(n_info, 'members', []),
                                                 ["_M_parent"])
            count_off = self._find_exact_offset(getattr(n_info, 'members', []),
                                                ["_M_node_count"])
            if parent_off is None: parent_off = 4
            if count_off is None: count_off = 16
            req_size = count_off + 4
            m_data = full_data[
                base_offset:base_offset + req_size] if base_offset + req_size <= len(
                full_data) else self.backend.read_bytes(addr + base_offset,
                                                        req_size)
            if m_data and len(m_data) >= req_size:
                parsed = self._parse_map_raw(m_data, parent_off, count_off)
                if parsed: stl_results[(addr + base_offset, type_name)] = parsed

        elif "basic_string<char" in type_name or type_name == "string":
            p_off = self._find_exact_offset(getattr(n_info, 'members', []),
                                            ["_M_p"])
            len_off = self._find_exact_offset(getattr(n_info, 'members', []),
                                              ["_M_string_length", "_M_length"])
            if p_off is None: p_off = 0
            if len_off is None: len_off = 4
            req_size = max(p_off, len_off) + 4
            s_data = full_data[
                base_offset:base_offset + req_size] if base_offset + req_size <= len(
                full_data) else self.backend.read_bytes(addr + base_offset,
                                                        req_size)
            if s_data and len(s_data) >= req_size:
                parsed = self._parse_string_raw(s_data, p_off, len_off)
                if parsed: stl_results[(addr + base_offset, type_name)] = parsed

        elif "list<" in type_name:
            node_off = self._find_exact_offset(getattr(n_info, 'members', []),
                                               ["_M_node"])
            if node_off is None: node_off = 0
            req_size = node_off + 8
            l_data = full_data[
                base_offset:base_offset + req_size] if base_offset + req_size <= len(
                full_data) else self.backend.read_bytes(addr + base_offset,
                                                        req_size)
            if l_data and len(l_data) >= req_size:
                parsed = self._parse_list_raw(l_data, node_off,
                                              addr + base_offset)
                if parsed: stl_results[(addr + base_offset, type_name)] = parsed

        for child in getattr(n_info, 'members', []):
            self._extract_stl(child, base_offset + getattr(child, 'offset', 0),
                              addr, full_data, stl_results)

    def _find_exact_offset(self, members, target_names):
        for m in members:
            if m.name in target_names: return m.offset
            if m.members:
                sub = self._find_exact_offset(m.members, target_names)
                if sub is not None: return m.offset + sub
        return None

    def _parse_vector_raw(self, v_data, start_off, finish_off):
        start_ptr = int.from_bytes(v_data[start_off:start_off + 4], 'little')
        finish_ptr = int.from_bytes(v_data[finish_off:finish_off + 4], 'little')
        if finish_ptr < start_ptr or finish_ptr - start_ptr > 100000: return None
        if start_ptr == 0 or start_ptr == finish_ptr: return {'type': 'vector',
                                                              'data': b'',
                                                              'start_ptr': 0}
        raw_data = self.backend.read_bytes(start_ptr, finish_ptr - start_ptr)
        return {'type': 'vector', 'data': raw_data,
                'start_ptr': start_ptr} if raw_data is not None else None

    def _parse_map_raw(self, m_data, parent_off, count_off):
        root_ptr = int.from_bytes(m_data[parent_off:parent_off + 4], 'little')
        count = int.from_bytes(m_data[count_off:count_off + 4], 'little')
        if count > 5000: return None
        if count == 0: return {'type': 'map', 'nodes': []}
        if root_ptr == 0 or root_ptr % 4 != 0: return None
        nodes = []

        def traverse(node_ptr, depth=0):
            if node_ptr == 0 or depth > 30 or len(nodes) >= count: return
            node_data = self.backend.read_bytes(node_ptr, 64)
            if not node_data or len(node_data) < 16: return
            left_ptr = int.from_bytes(node_data[8:12], 'little')
            right_ptr = int.from_bytes(node_data[12:16], 'little')
            if left_ptr: traverse(left_ptr, depth + 1)
            nodes.append({'ptr': node_ptr + 16, 'payload': node_data[16:]})
            if right_ptr: traverse(right_ptr, depth + 1)

        traverse(root_ptr)
        return {'type': 'map', 'nodes': nodes}

    def _parse_string_raw(self, s_data, p_off, len_off):
        ptr = int.from_bytes(s_data[p_off:p_off + 4], 'little')
        length = int.from_bytes(s_data[len_off:len_off + 4], 'little')
        if length > 5000 or ptr == 0: return None
        if length == 0: return {'type': 'string', 'data': ""}
        str_bytes = self.backend.read_bytes(ptr, length)
        if str_bytes is None: return None
        return {'type': 'string', 'data': str_bytes.decode('utf-8', 'replace')}

    def _parse_list_raw(self, l_data, node_off, base_addr):
        dummy_node_addr = base_addr + node_off
        first_node_ptr = int.from_bytes(l_data[node_off:node_off + 4], 'little')
        if first_node_ptr == 0 or first_node_ptr == dummy_node_addr:
            return {'type': 'list', 'nodes': []}
        nodes = []
        curr_ptr = first_node_ptr
        for _ in range(2000):
            if curr_ptr == dummy_node_addr or curr_ptr == 0: break
            node_full = self.backend.read_bytes(curr_ptr, 64)
            if not node_full or len(node_full) < 8: break
            next_ptr = int.from_bytes(node_full[0:4], 'little')
            nodes.append({'ptr': curr_ptr + 8, 'payload': node_full[8:]})
            curr_ptr = next_ptr
        return {'type': 'list', 'nodes': nodes}
