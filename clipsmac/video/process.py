"""Launch media tools without creating console windows in the Windows app."""

import shutil
import subprocess
import sys
from pathlib import Path

from .platform_input import WINDOWS


def media_tool(name):
    if WINDOWS:
        neighbor = Path(sys.executable).with_name(f"{name}.exe")
        if neighbor.is_file():
            return str(neighbor)
    return shutil.which(name)


def media_command(command):
    executable = media_tool(command[0])
    if executable is None:
        raise FileNotFoundError(f"Falta {command[0]}. Instala FFmpeg y vuelve a abrir ClipMac.")
    return [executable, *command[1:]]


def run(command, **options):
    return subprocess.run(media_command(command), creationflags=window_flags(), **options)


def popen(command, **options):
    return subprocess.Popen(media_command(command), creationflags=window_flags(), **options)


def window_flags():
    return subprocess.CREATE_NO_WINDOW if WINDOWS else 0
