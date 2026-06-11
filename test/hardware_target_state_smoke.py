import argparse
import os
import sys
from multiprocessing import Queue

from PyQt6.QtCore import QCoreApplication, QTimer


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from workers.monitor import MonitorEngine


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--elf", default=r"E:\Develop\Cmake_pack\openocd_test\build\openg4_test.elf")
    parser.add_argument("--cfg", default=r"E:\software_dev\antigravity\embedded_tool\user_configs\stm32g4_daplink .cfg")
    parser.add_argument("--openocd", default=r"E:\software_dev\antigravity\embedded_tool\tools\openocd_pkg\bin\openocd.exe")
    parser.add_argument("--timeout-ms", type=int, default=12000)
    args = parser.parse_args()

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
        "target_state_seen": False,
        "values": [],
        "errors": [],
        "ok": False,
    }

    def stop(ok=False):
        state["ok"] = bool(ok)
        if engine.isRunning():
            engine.stop_engine()
        QTimer.singleShot(500, app.quit)

    def on_status(message):
        print("STATUS", message)

    def on_target_state(running):
        print("TARGET_STATE", running)
        state["target_state_seen"] = True
        state["values"].append(bool(running))
        stop(True)

    def on_error(message):
        print("ERROR", message)
        state["errors"].append(str(message))
        stop(False)

    engine.sig_status.connect(on_status)
    engine.sig_target_state.connect(on_target_state)
    engine.sig_error.connect(on_error)
    engine.start()
    QTimer.singleShot(args.timeout_ms, lambda: stop(False))
    app.exec()
    if engine.isRunning():
        engine.stop_engine()
        engine.wait(2000)
    print("STATE", state)
    return 0 if state["ok"] and state["target_state_seen"] else 1


if __name__ == "__main__":
    sys.exit(main())
