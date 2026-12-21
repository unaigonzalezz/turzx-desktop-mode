from __future__ import annotations

import dataclasses
import json
import logging
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

APP_NAME = "TurzxDesktopMode"
LEGACY_APP_NAMES = ("Turzxtend", "TurzxMonitor")  # earlier names, newest first
ROTATIONS = (0, 90, 180, 270)


def app_dir() -> Path:
    base = Path(os.environ.get("APPDATA") or str(Path.home() / ".config"))
    new = base / APP_NAME
    if not new.exists():
        old = next((base / n for n in LEGACY_APP_NAMES if (base / n / "config.json").exists()), None)
        if old:
            try:
                new.mkdir(parents=True)
                shutil.copy2(old / "config.json", new / "config.json")
            except OSError as exc:
                log.warning("Cannot migrate settings from %s: %s", old, exc)
    return new


def default_config_path() -> Path:
    return app_dir() / "config.json"


@dataclass
class DisplayConfig:
    product_id: int | None = None  # none = first supported panel found
    brightness: int = 50
    rotation: int = 270            # 270 = landscape


@dataclass
class CaptureConfig:
    monitor: str = "auto"          # "auto" or a Monitor.key
    fps: int = 30
    quality: int = 80
    show_cursor: bool = True
    keep_aspect: bool = True
    keepalive: float = 2.0         # resend the frame every n seconds even if unchanged


@dataclass
class VirtualMonitorConfig:
    width: int = 1920
    height: int = 462


@dataclass
class AppConfig:
    display: DisplayConfig = field(default_factory=DisplayConfig)
    capture: CaptureConfig = field(default_factory=CaptureConfig)
    virtual_monitor: VirtualMonitorConfig = field(default_factory=VirtualMonitorConfig)
    stream_on_start: bool = True
    start_minimized: bool = False

    def normalized(self) -> "AppConfig":
        c = dataclasses.replace(
            self,
            display=dataclasses.replace(self.display),
            capture=dataclasses.replace(self.capture),
            virtual_monitor=dataclasses.replace(self.virtual_monitor),
        )
        c.display.brightness = _clamp(c.display.brightness, 0, 100)
        if c.display.rotation not in ROTATIONS:
            c.display.rotation = 270
        c.capture.fps = _clamp(c.capture.fps, 1, 60)
        c.capture.quality = _clamp(c.capture.quality, 10, 95)
        c.capture.keepalive = max(0.5, float(c.capture.keepalive))
        c.virtual_monitor.width = _clamp(c.virtual_monitor.width, 64, 7680)
        c.virtual_monitor.height = _clamp(c.virtual_monitor.height, 64, 7680)
        return c

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        return _from_dict(cls, data).normalized()

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        path = path or default_config_path()
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError, TypeError) as exc:
            log.warning("Invalid config %s (%s); using defaults", path, exc)
            return cls()

    def save(self, path: Path | None = None) -> None:
        path = path or default_config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(path)


def _clamp(value, lo, hi):
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = lo
    return max(lo, min(hi, value))


def _from_dict(cls, data: Any):
    # ignores unknown keys and values of the wrong type
    if not isinstance(data, dict):
        return cls()
    kwargs = {}
    for f in dataclasses.fields(cls):
        if f.name not in data:
            continue
        value = data[f.name]
        default = getattr(cls(), f.name)
        if dataclasses.is_dataclass(default):
            kwargs[f.name] = _from_dict(type(default), value)
        elif default is None or value is None or isinstance(value, type(default)) or (
                isinstance(default, float) and isinstance(value, int)):
            kwargs[f.name] = value
        else:
            log.warning("Ignoring config %s=%r (wrong type)", f.name, value)
    return cls(**kwargs)
