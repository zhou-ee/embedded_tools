import sys
from pathlib import Path


def get_source_root_dir():
    return Path(__file__).resolve().parents[1]


def get_app_root_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return get_source_root_dir()


def get_user_config_dir():
    return get_app_root_dir() / "user_configs"
