from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import io
import logging
import winreg
from dataclasses import dataclass

from PIL import Image, ImageDraw

log = logging.getLogger(__name__)

user32 = ctypes.windll.user32

VIRTUAL_DISPLAY_IDS = ("MTT1337",)  # virtual display driver


def enable_dpi_awareness() -> None:
    # must run before creating any window or capturing
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


@dataclass(frozen=True)
class Monitor:
    key: str
    device: str
    name: str
    hardware_id: str
    left: int
    top: int
    width: int
    height: int
    primary: bool

    @property
    def is_virtual(self) -> bool:
        return self.hardware_id in VIRTUAL_DISPLAY_IDS

    @property
    def rect(self) -> dict[str, int]:
        return {"left": self.left, "top": self.top, "width": self.width, "height": self.height}

    def label(self) -> str:
        extra = " (virtual)" if self.is_virtual else (" (primary)" if self.primary else "")
        return f"{self.name} - {self.width}x{self.height}{extra}"


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD), ("szDevice", wt.WCHAR * 32)]


class _DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("DeviceName", wt.WCHAR * 32), ("DeviceString", wt.WCHAR * 128),
                ("StateFlags", wt.DWORD), ("DeviceID", wt.WCHAR * 128), ("DeviceKey", wt.WCHAR * 128)]


_MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)
_EDD_GET_DEVICE_INTERFACE_NAME = 1


def _edid_name(hardware_id: str, instance: str) -> str | None:
    # monitor name from the edid stored in the registry (descriptor tag 0xfc)
    path = rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{hardware_id}\{instance}\Device Parameters"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            edid, _ = winreg.QueryValueEx(k, "EDID")
    except OSError:
        return None
    for off in (54, 72, 90, 108):
        block = edid[off:off + 18]
        if len(block) == 18 and block[:3] == b"\0\0\0" and block[3] == 0xFC:
            return block[5:].split(b"\n")[0].decode("ascii", "ignore").strip() or None
    return None


def list_monitors() -> list[Monitor]:
    monitors: list[Monitor] = []

    def callback(hmon, _hdc, _rect, _data):
        info = _MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return True
        r = info.rcMonitor
        dd = _DISPLAY_DEVICEW()
        dd.cb = ctypes.sizeof(dd)
        hardware_id, instance, name = "", "", ""
        if user32.EnumDisplayDevicesW(info.szDevice, 0, ctypes.byref(dd), _EDD_GET_DEVICE_INTERFACE_NAME):
            # device id looks like \\?\DISPLAY#MTT1337#1&28a6823a&0&UID256#{guid}
            parts = dd.DeviceID.split("#")
            if len(parts) >= 3:
                hardware_id, instance = parts[1], parts[2]
            name = _edid_name(hardware_id, instance) or ""
        if not name:
            adapter = _DISPLAY_DEVICEW()
            adapter.cb = ctypes.sizeof(adapter)
            name = info.szDevice.replace("\\\\.\\", "")
            i = 0
            while user32.EnumDisplayDevicesW(None, i, ctypes.byref(adapter), 0):
                if adapter.DeviceName == info.szDevice:
                    name = f"{adapter.DeviceString}"
                    break
                i += 1
        key = f"{hardware_id}#{instance}" if hardware_id else info.szDevice
        monitors.append(Monitor(key, info.szDevice, name, hardware_id, r.left, r.top,
                                r.right - r.left, r.bottom - r.top, bool(info.dwFlags & 1)))
        return True

    user32.EnumDisplayMonitors(None, None, _MONITORENUMPROC(callback), 0)
    return monitors


def pick_monitor(monitors: list[Monitor], wanted: str, view_size: tuple[int, int]) -> Monitor | None:
    # "auto" prefers a virtual display, then any monitor with the panel's size or aspect ratio
    if wanted and wanted != "auto":
        exact = next((m for m in monitors if m.key == wanted or m.device == wanted), None)
        if exact:
            return exact
        # windows changes the instance part of the key when a driver restarts: match the model instead
        hardware_id = wanted.split("#")[0]
        return next((m for m in monitors if m.hardware_id and m.hardware_id == hardware_id), None)
    w, h = view_size
    ratio = w / h

    def aspect_ok(m: Monitor) -> bool:
        return abs(m.width / m.height - ratio) / ratio < 0.03

    for test in (lambda m: m.is_virtual and (m.width, m.height) == (w, h),
                 lambda m: (m.width, m.height) == (w, h),
                 lambda m: m.is_virtual and aspect_ok(m),
                 lambda m: aspect_ok(m) and not m.primary):
        found = next((m for m in monitors if test(m)), None)
        if found:
            return found
    return None


class _CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hCursor", wt.HANDLE), ("ptScreenPos", wt.POINT)]


def cursor_position() -> tuple[int, int] | None:
    ci = _CURSORINFO()
    ci.cbSize = ctypes.sizeof(ci)
    if user32.GetCursorInfo(ctypes.byref(ci)) and ci.flags & 1:  # cursor_showing
        return ci.ptScreenPos.x, ci.ptScreenPos.y
    return None


_ARROW = [(0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12)]


def draw_cursor(img: Image.Image, x: int, y: int, scale: float = 1.0) -> None:
    ImageDraw.Draw(img).polygon([(x + px * scale, y + py * scale) for px, py in _ARROW],
                                fill=(255, 255, 255), outline=(0, 0, 0))


def view_size(native_size: tuple[int, int], rotation: int) -> tuple[int, int]:
    w, h = native_size
    return (h, w) if rotation in (90, 270) else (w, h)


def fit(img: Image.Image, size: tuple[int, int], keep_aspect: bool = True) -> Image.Image:
    if img.size == size:
        return img
    if not keep_aspect:
        return img.resize(size, Image.Resampling.BILINEAR)
    scale = min(size[0] / img.width, size[1] / img.height)
    inner = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    canvas = Image.new("RGB", size)
    canvas.paste(img.resize(inner, Image.Resampling.BILINEAR),
                 ((size[0] - inner[0]) // 2, (size[1] - inner[1]) // 2))
    return canvas


_TRANSPOSE = {90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_270}


def encode_frame(view: Image.Image, rotation: int, quality: int) -> bytes:
    img = view.transpose(_TRANSPOSE[rotation]) if rotation in _TRANSPOSE else view
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, subsampling=0 if quality >= 90 else 2)
    return buf.getvalue()


def test_pattern(size: tuple[int, int]) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size, (15, 30, 70))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w - 1, h - 1), outline=(255, 210, 0), width=8)
    colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]
    bar = min(w, h) // 6
    for i, c in enumerate(colors):
        x = w // 2 - 2 * bar + i * bar
        d.rectangle((x, h // 2 - bar // 2, x + bar - 8, h // 2 + bar // 2), fill=c)
    font = max(16, min(w, h) // 12)
    d.text((24, 24), "TOP-LEFT", fill=(255, 255, 255), font_size=font)
    d.text((w - 24, h - 24), "BOTTOM-RIGHT", fill=(255, 160, 0), font_size=font, anchor="rb")
    return img
