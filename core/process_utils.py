import os
import subprocess


def hidden_subprocess_kwargs(extra_creationflags=0, hidden_console=False):
    if os.name != "nt":
        return {}

    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)

    if hidden_console:
        creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
    else:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    creationflags |= int(extra_creationflags or 0)
    return {
        "startupinfo": startupinfo,
        "creationflags": creationflags,
    }
