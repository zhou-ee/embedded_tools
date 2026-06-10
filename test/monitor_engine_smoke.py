import argparse
import multiprocessing
import os
import sys


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from PyQt6.QtCore import QCoreApplication, QTimer

from core.elf import ElfParser
from workers.monitor import MonitorEngine


def latest_file(root, suffixes):
    matches = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            if any(name.lower().endswith(suffix) for suffix in suffixes):
                path = os.path.join(dirpath, name)
                matches.append(path)
    if not matches:
        return ""
    return max(matches, key=os.path.getmtime)


def choose_watch_symbol(elf_path):
    parser = ElfParser(elf_path)
    symbols = parser.parse()
    preferred = ["SystemCoreClock", "uwTick", "test_counter", "watch_counter"]
    for name in preferred:
        for sym in symbols:
            if sym.name == name and sym.addr:
                sym.auto_refresh = True
                return sym
    for sym in symbols:
        if sym.addr and sym.size > 0 and 0x20000000 <= sym.addr < 0x60000000:
            sym.auto_refresh = True
            return sym
    return None


def main():
    parser = argparse.ArgumentParser(description="Run MonitorEngine signal-path smoke test.")
    parser.add_argument("--project", default=r"E:\Develop\Cmake_pack\openocd_test")
    parser.add_argument("--backend", choices=["openocd", "pyocd"], default="openocd")
    parser.add_argument("--cfg", default=os.path.join(ROOT_DIR, "user_configs", "stm32g4_daplink .cfg"))
    parser.add_argument("--target", default="stm32g431cbux")
    parser.add_argument("--elf", default="")
    parser.add_argument("--timeout-ms", type=int, default=12000)
    args = parser.parse_args()

    app = QCoreApplication.instance() or QCoreApplication(sys.argv)
    elf_path = os.path.normpath(args.elf) if args.elf else latest_file(os.path.join(args.project, "build"), [".elf"])
    if not elf_path:
        raise SystemExit("ELF not found; build the project first.")

    config = {
        "backend": args.backend,
        "target_type": args.target,
        "cfg_file": os.path.normpath(args.cfg) if args.cfg else "",
        "openocd_path": "",
        "elf_path": elf_path,
    }
    scope_q = multiprocessing.Queue()
    engine = MonitorEngine(scope_q, config)
    watch_symbol = choose_watch_symbol(elf_path)

    state = {
        "connected": False,
        "data": False,
        "halted": False,
        "stepped": False,
        "errors": [],
    }

    def on_status(text):
        print(f"[STATUS] {text}")
        lower = str(text).lower()
        if "connected" in lower or "monitoring" in lower:
            state["connected"] = True
            if watch_symbol:
                engine.update_targets([watch_symbol])
            QTimer.singleShot(300, engine.halt_target)
        if "halted" in lower:
            state["halted"] = True
            QTimer.singleShot(250, engine.step_into)
        if "step" in lower and "complete" in lower:
            state["stepped"] = True
            QTimer.singleShot(250, engine.continue_run)

    def on_data(results, stl):
        print(f"[DATA] {len(results)} values")
        state["data"] = True

    def on_error(text):
        print(f"[ERROR] {text}")
        state["errors"].append(str(text))

    def finish():
        engine.stop_engine()
        engine.wait(4000)
        failures = []
        for key in ("connected", "halted", "stepped"):
            if not state[key]:
                failures.append(key)
        if watch_symbol and not state["data"]:
            failures.append("data")
        if state["errors"]:
            failures.append("errors")
        if failures:
            raise SystemExit(f"monitor engine smoke failed: {failures}; errors={state['errors']}")
        print("monitor engine smoke ok")
        app.quit()

    engine.sig_status.connect(on_status)
    engine.sig_data.connect(on_data)
    engine.sig_error.connect(on_error)
    engine.start()
    QTimer.singleShot(args.timeout_ms, finish)
    app.exec()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
