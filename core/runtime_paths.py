import sys
import os
import shutil
from pathlib import Path


def get_source_root_dir():
    return Path(__file__).resolve().parents[1]


def get_app_root_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return get_source_root_dir()


def get_user_data_dir():
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / "EmbeddedTool"
        return Path.home() / "AppData" / "Roaming" / "EmbeddedTool"
    return Path.home() / ".embedded_tool"


def get_bundled_user_config_dir():
    return get_app_root_dir() / "user_configs"


def get_tools_dir():
    candidates = [
        get_app_root_dir() / "tools",
        get_source_root_dir() / "tools",
        get_source_root_dir().parent / "tools",
        get_app_root_dir().parent / "tools",
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def get_user_config_dir():
    return get_user_data_dir() / "user_configs"


def get_app_settings_path():
    return get_user_data_dir() / "settings.json"


def ensure_user_config_dir():
    dest = get_user_config_dir()
    dest.mkdir(parents=True, exist_ok=True)

    bundled = get_bundled_user_config_dir()
    try:
        if bundled.exists() and bundled.resolve() != dest.resolve():
            for source in bundled.glob("*.cfg"):
                target = dest / source.name
                if not target.exists():
                    shutil.copy2(source, target)
    except Exception:
        pass

    return dest
