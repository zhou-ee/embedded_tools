import os
import shutil
import subprocess

from core.process_utils import hidden_subprocess_kwargs
from core.runtime_paths import get_app_root_dir, get_source_root_dir


def _tool_candidates(tool_name):
    exe_name = f"{tool_name}.exe" if os.name == "nt" else tool_name
    return [
        get_app_root_dir() / "tools" / "llvm" / "bin" / exe_name,
        get_source_root_dir() / "tools" / "llvm" / "bin" / exe_name,
        get_source_root_dir().parent / "tools" / "llvm" / "bin" / exe_name,
        get_app_root_dir().parent / "tools" / "llvm" / "bin" / exe_name,
        get_app_root_dir() / "tools" / "clangd" / "bin" / exe_name,
        get_source_root_dir() / "tools" / "clangd" / "bin" / exe_name,
    ]


def find_clang_tool(tool_name):
    for candidate in _tool_candidates(tool_name):
        if candidate.exists():
            return str(candidate)
    return shutil.which(tool_name) or ""


def find_clang_format():
    return find_clang_tool("clang-format")


def find_clang_tidy():
    return find_clang_tool("clang-tidy")


def format_source_text(path, text, fallback_style="LLVM", timeout=10):
    executable = find_clang_format()
    if not executable:
        return False, text, "clang-format.exe not found."

    style = str(fallback_style or "LLVM").strip() or "LLVM"
    cmd = [
        executable,
        "--style=file",
        f"--fallback-style={style}",
        f"--assume-filename={path}",
    ]
    try:
        process = subprocess.run(
            cmd,
            input=text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **hidden_subprocess_kwargs(),
        )
    except Exception as exc:
        return False, text, str(exc)

    if process.returncode != 0:
        message = (process.stderr or process.stdout or "clang-format failed.").strip()
        return False, text, message
    return True, process.stdout, ""
