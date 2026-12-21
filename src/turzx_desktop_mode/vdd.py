# helpers for the virtual display driver (github.com/VirtualDrivers/Virtual-Display-Driver).
# installing or reconfiguring it needs admin rights, so that runs the bundled script elevated.

from __future__ import annotations

import logging
import subprocess
import winreg
import xml.etree.ElementTree as ET
from importlib import resources
from pathlib import Path

log = logging.getLogger(__name__)

SETTINGS_FILE = Path(r"C:\VirtualDisplayDriver\vdd_settings.xml")
HARDWARE_ID = r"Root\MttVDD"
_CREATE_NO_WINDOW = 0x08000000


def is_installed() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\ROOT\DISPLAY") as root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    return False
                i += 1
                try:
                    with winreg.OpenKey(root, sub) as k:
                        ids, _ = winreg.QueryValueEx(k, "HardwareID")
                    if any(x.lower() == HARDWARE_ID.lower() for x in ids):
                        return True
                except OSError:
                    continue
    except OSError:
        return False


def configured_resolutions() -> list[tuple[int, int]]:
    try:
        root = ET.parse(SETTINGS_FILE).getroot()
    except (OSError, ET.ParseError):
        return []
    out = []
    for r in root.iter("resolution"):
        try:
            out.append((int(r.findtext("width")), int(r.findtext("height"))))
        except (TypeError, ValueError):
            pass
    return out


def script_path() -> Path:
    return Path(str(resources.files("turzx_desktop_mode") / "resources" / "install_virtual_monitor.ps1"))


def run_elevated(*, width: int | None = None, height: int | None = None, uninstall: bool = False) -> int:
    # returns the script exit code, -1 if the uac prompt was refused
    args = f'-NoProfile -ExecutionPolicy Bypass -File "{script_path()}"'
    if uninstall:
        args += " -Uninstall"
    else:
        args += f" -Width {int(width or 1920)} -Height {int(height or 462)}"
    ps = (f"try {{ $p = Start-Process powershell -Verb RunAs -Wait -PassThru -WindowStyle Hidden "
          f"-ArgumentList '{args.replace(chr(39), chr(39) * 2)}'; exit $p.ExitCode }} catch {{ exit -1 }}")
    log.info("Running VDD script elevated: %s", args)
    proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=_CREATE_NO_WINDOW)
    log.info("VDD script exit code %s", proc.returncode)
    return proc.returncode if proc.returncode < 2**31 else proc.returncode - 2**32


def open_display_settings() -> None:
    subprocess.Popen(["explorer", "ms-settings:display"], creationflags=_CREATE_NO_WINDOW)
