from __future__ import annotations

import ctypes
import sys
import winreg
from pathlib import Path

from PIL import Image, ImageDraw

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "TurzxDesktopMode"
_LEGACY_RUN_VALUES = ("Turzxtend", "TurzxMonitor")


def autostart_command() -> str:
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    if pythonw.exists():
        exe = pythonw
    return f'"{exe}" -m turzx_desktop_mode gui --minimized'


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            winreg.QueryValueEx(k, _RUN_VALUE)
        return True
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, _RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, _RUN_VALUE)
            except FileNotFoundError:
                pass


def migrate_legacy_autostart() -> None:
    # entries from earlier names launch a module that no longer exists
    found = False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_ALL_ACCESS) as k:
            for value in _LEGACY_RUN_VALUES:
                try:
                    winreg.QueryValueEx(k, value)
                    winreg.DeleteValue(k, value)
                    found = True
                except OSError:
                    pass
    except OSError:
        return
    if found:
        set_autostart(True)


_mutex = None


def acquire_single_instance(name: str = "Local\\TurzxDesktopModeSingleton") -> bool:
    global _mutex
    kernel32 = ctypes.windll.kernel32
    _mutex = kernel32.CreateMutexW(None, False, name)
    return kernel32.GetLastError() != 183  # error_already_exists


def message_box(text: str, title: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)


def app_icon(size: int = 64, active: bool = True) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 64
    d.rounded_rectangle((3 * s, 20 * s, 61 * s, 44 * s), radius=5 * s, fill=(30, 30, 30), outline=(220, 220, 220),
                        width=max(1, int(3 * s)))
    d.rectangle((9 * s, 26 * s, 55 * s, 38 * s), fill=(0, 160, 255) if active else (110, 110, 110))
    return img
