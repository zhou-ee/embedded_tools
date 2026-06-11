import argparse
import os
import struct
import sys
import time
from multiprocessing import Queue

from PyQt6.QtCore import QCoreApplication, QTimer

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.elf import ElfParser
from core.types import SymbolInfo
from core.watch_expressions import parse_watch_address_expression, resolve_watch_member_expression
from workers.monitor import MonitorEngine


def decode_float(raw):
    return struct.unpack("<f", bytes(raw[:4]))[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--elf", default=r"E:\Develop\Cmake_pack\openocd_test\build\openg4_test.elf")
    parser.add_argument("--cfg", default=r"E:\software_dev\antigravity\embedded_tool\user_configs\stm32g4_daplink .cfg")
    parser.add_argument("--openocd", default=r"E:\software_dev\antigravity\embedded_tool\tools\openocd_pkg\bin\openocd.exe")
    parser.add_argument("--timeout-ms", type=int, default=15000)
    args = parser.parse_args()

    elf_parser = ElfParser(args.elf)
    parsed_symbols = elf_parser.parse()
    symbols = {s.name: s for s in parsed_symbols}
    sinx = symbols["sinx"]
    namespace_sinx = symbols["testspacename::testsinx"]
    class_sinx, class_sinx_error = resolve_watch_member_expression("testclass.sinx", symbols)
    if class_sinx_error or class_sinx is None:
        raise SystemExit(f"Failed to resolve testclass.sinx from DWARF: {class_sinx_error}")
    sinx.auto_refresh = True
    namespace_sinx.auto_refresh = True
    class_sinx.auto_refresh = True
    raw_addr_watch, raw_addr_error = parse_watch_address_expression(f"0x{class_sinx.addr:08X}", symbols)
    if raw_addr_error or raw_addr_watch is None:
        raise SystemExit(f"Failed to build raw address watch: {raw_addr_error}")
    if raw_addr_watch.type_name != "float" or raw_addr_watch.size != 4:
        raise SystemExit(f"Raw address type inference failed: {raw_addr_watch}")
    expr = SymbolInfo(
        "testclass.sinx",
        0,
        0,
        "gdb expr",
        watch_kind="expression",
        expression="testclass.sinx",
    )
    expr_key = "expr:testclass.sinx"
    class_sinx_addr = class_sinx.addr

    app = QCoreApplication(sys.argv)
    engine = MonitorEngine(
        Queue(),
        {
            "backend": "openocd",
            "cfg_file": args.cfg,
            "openocd_path": args.openocd,
            "target_type": "",
            "elf_path": args.elf,
        },
    )
    state = {
        "memory_seen": False,
        "member_seen": False,
        "raw_address_seen": False,
        "expr_halted_seen": False,
        "expr_running_seen": False,
        "running_after_expr": False,
        "halt_requested": False,
        "continue_requested": False,
        "errors": [],
        "ok": False,
        "values": [],
        "start": time.monotonic(),
    }

    def stop(ok=False):
        state["ok"] = bool(ok)
        if engine.isRunning():
            try:
                engine.continue_run()
            except Exception:
                pass
            engine.stop_engine()
        QTimer.singleShot(600, app.quit)

    def on_status(message):
        print("STATUS", message)
        lower = str(message).lower()
        if "connected" in lower:
            engine.update_targets([sinx, namespace_sinx, class_sinx, raw_addr_watch, expr])
            if not state["halt_requested"]:
                state["halt_requested"] = True
                QTimer.singleShot(1200, engine.halt_target)
        if "halted" in lower and not state["continue_requested"]:
            state["continue_requested"] = True
            QTimer.singleShot(1400, engine.continue_run)
        if lower.strip() in ("running", "resumed"):
            state["running_after_expr"] = bool(state["expr_halted_seen"])

    def on_error(message):
        print("ERROR", message)
        state["errors"].append(str(message))
        stop(False)

    def on_data(data, stl):
        print("DATA_KEYS", list(data.keys()))
        if sinx.addr in data and namespace_sinx.addr in data:
            print("MEM", decode_float(data[sinx.addr]), decode_float(data[namespace_sinx.addr]))
            state["memory_seen"] = True
        if class_sinx_addr in data:
            class_value = decode_float(data[class_sinx_addr])
            print("MEMBER", class_value)
            state["member_seen"] = True
        if raw_addr_watch.addr in data and len(data[raw_addr_watch.addr]) >= raw_addr_watch.size:
            print("RAW_ADDR", hex(raw_addr_watch.addr), data[raw_addr_watch.addr].hex())
            state["raw_address_seen"] = True
        if expr_key in data:
            print("EXPR", data[expr_key])
            payload = data[expr_key]
            if isinstance(payload, dict) and payload.get("ok") and payload.get("value") not in ("", "-"):
                state["values"].append(str(payload.get("value")))
                if state["running_after_expr"]:
                    state["expr_running_seen"] = True
                else:
                    state["expr_halted_seen"] = True
        if (
            state["memory_seen"]
            and state["member_seen"]
            and state["raw_address_seen"]
            and state["expr_halted_seen"]
            and state["expr_running_seen"]
        ):
            stop(True)

    engine.sig_status.connect(on_status)
    engine.sig_error.connect(on_error)
    engine.sig_data.connect(on_data)
    engine.start()
    QTimer.singleShot(args.timeout_ms, lambda: stop(False))
    app.exec()
    if engine.isRunning():
        engine.stop_engine()
        engine.wait(2000)
    print("STATE", state)
    return 0 if state["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
