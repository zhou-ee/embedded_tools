import argparse
import os
import sys
import time


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.backend import create_backend
from core.elf import ElfParser
from workers.builder import BuildWorker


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


def build_project(project, build_type="Debug"):
    worker = BuildWorker(project, build_type, "", False)
    worker.run()
    return latest_file(os.path.join(project, "build"), [".elf"])


def resolve_symbol(elf_path, preferred_names):
    if not elf_path or not os.path.exists(elf_path):
        return None
    parser = ElfParser(elf_path)
    symbols = parser.parse()
    by_name = {sym.name: sym for sym in symbols}
    for name in preferred_names:
        if name in by_name:
            return by_name[name]
    for sym in symbols:
        if sym.addr and sym.size > 0 and 0x20000000 <= sym.addr < 0x60000000:
            return sym
    return None


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print(f"[OK] {message}")


def main():
    parser = argparse.ArgumentParser(description="Exercise the connected MCU/debug probe.")
    parser.add_argument("--project", default=r"E:\Develop\Cmake_pack\openocd_test")
    parser.add_argument("--backend", choices=["openocd", "pyocd"], default="openocd")
    parser.add_argument("--cfg", default=os.path.join(ROOT_DIR, "user_configs", "stm32g4_daplink .cfg"))
    parser.add_argument("--target", default="stm32g431cbux")
    parser.add_argument("--elf", default="")
    parser.add_argument("--symbol", action="append", default=[])
    parser.add_argument("--build", action="store_true", help="Build the project before connecting.")
    parser.add_argument("--cycles", type=int, default=4)
    parser.add_argument("--read-size", type=int, default=4)
    args = parser.parse_args()

    project = os.path.normpath(args.project)
    elf_path = os.path.normpath(args.elf) if args.elf else ""
    if args.build:
        print("[INFO] Building project...")
        elf_path = build_project(project)
    if not elf_path:
        elf_path = latest_file(os.path.join(project, "build"), [".elf"])
    print(f"[INFO] ELF: {elf_path or '(not found)'}")

    config = {
        "backend": args.backend,
        "target_type": args.target,
        "cfg_file": os.path.normpath(args.cfg) if args.cfg else "",
        "openocd_path": "",
        "elf_path": elf_path,
    }

    backend = create_backend(config)
    check(backend.probe_check(), f"{args.backend} probe/tool is available")
    check(backend.connect(mode="attach"), "backend connected")

    try:
        check(backend.halt(), "target halted")
        time.sleep(0.1)
        check(backend.is_halted(), "halt state observed")

        pc = backend.read_core_register("pc")
        sp = backend.read_core_register("sp")
        print(f"[INFO] pc=0x{pc:08X} sp=0x{sp:08X}")
        check(pc != 0, "PC is readable")

        read_addr = sp & ~0x3
        for _ in range(max(1, args.cycles)):
            data = backend.read_bytes(read_addr, max(4, args.read_size))
            check(data is not None and len(data) >= max(4, args.read_size), f"memory read at 0x{read_addr:08X}")

        symbol = resolve_symbol(elf_path, args.symbol + ["test_counter", "watch_counter", "main"])
        if symbol and 0x20000000 <= symbol.addr < 0x60000000:
            data = backend.read_bytes(symbol.addr, max(1, min(32, symbol.size or 4)))
            check(data is not None and len(data) > 0, f"symbol memory read: {symbol.name}")
        elif symbol:
            print(f"[INFO] Symbol {symbol.name} is not RAM-backed; skipping memory read")
        else:
            print("[INFO] No suitable symbol found; skipping symbol memory read")

        if pc:
            bp_addr = pc & ~1
            backend.set_breakpoint(bp_addr)
            time.sleep(0.05)
            backend.remove_breakpoint(bp_addr)
            print(f"[OK] breakpoint set/remove at 0x{bp_addr:08X}")

        check(backend.step(), "single step command accepted")
        time.sleep(0.05)
        backend.halt()
        new_pc = backend.read_core_register("pc")
        print(f"[INFO] pc_after_step=0x{new_pc:08X}")

        check(backend.resume(), "target resumed")
        time.sleep(0.1)
        backend.halt()
        check(backend.is_halted(), "target re-halted after resume")
    finally:
        backend.close()

    print("hardware smoke ok")


if __name__ == "__main__":
    main()
