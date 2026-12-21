from __future__ import annotations

_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app_title": "TURZX Desktop Mode",
        "start": "Start", "stop": "Stop",
        "state.stopped": "Stopped",
        "state.connecting": "Connecting to the screen...",
        "state.no_device": "Screen not found",
        "state.device_busy": "Screen in use by another program",
        "state.no_monitor": "No monitor to show ({detail})",
        "state.streaming": "Streaming",
        "state.error": "Error",
        "status.fps": "{fps:.0f} fps",
        "tab.display": "Screen", "tab.capture": "Capture", "tab.virtual": "Virtual monitor",
        "tab.general": "General",
        "device": "Device", "device.auto": "Auto-detect", "detected": "Detected",
        "brightness": "Brightness", "rotation": "Orientation",
        "rot.270": "Landscape", "rot.90": "Landscape (flipped)", "rot.0": "Portrait",
        "rot.180": "Portrait (flipped)",
        "test_pattern": "Show test pattern",
        "monitor": "Monitor", "monitor.auto": "Automatic (virtual monitor)", "refresh": "Refresh",
        "fps": "Max FPS", "quality": "JPEG quality", "show_cursor": "Draw mouse cursor",
        "keep_aspect": "Keep aspect ratio (black bars)",
        "vdd.status": "Driver status", "vdd.installed": "Installed",
        "vdd.not_installed": "Not installed", "vdd.active": "Active monitor: {label}",
        "vdd.inactive": "No virtual monitor active",
        "vdd.resolution": "Resolution", "vdd.use_panel": "Use screen resolution",
        "vdd.install": "Install / apply resolution", "vdd.uninstall": "Uninstall",
        "vdd.display_settings": "Windows display settings...",
        "vdd.help": "The virtual monitor is what lets you drag windows to the screen. "
                    "Installing it asks for administrator permission.",
        "vdd.working": "Working... accept the administrator prompt.",
        "vdd.done": "Done.", "vdd.failed": "Failed (code {code}). See the log.",
        "autostart": "Start with Windows", "stream_on_start": "Start streaming on launch",
        "start_minimized": "Start minimized to the tray",
        "open_folder": "Open settings folder",
        "preview": "Preview",
        "tray.show": "Settings", "tray.quit": "Quit", "tray.brightness": "Brightness",
        "already_running": "TURZX Desktop Mode is already running (see the tray icon).",
        "tab.support": "Support",
        "support.text": "If you enjoy this project, you can support its development by buying me a coffee \u2615 "
                        "or starring the project on GitHub \u2b50.",
        "support.thanks": "Every coffee and every star helps me continue improving the app, adding new features, "
                          "and maintaining future updates.",
        "support.kofi": "Buy me a coffee on Ko-fi", "support.star": "Star this project on GitHub",
        "support.contribute": "Found a bug or have an idea? The code is open source and contributions are welcome.",
        "support.repo": "Contribute on GitHub", "support.issue": "Report an issue",
    },
}

_lang = "en"


def t(key: str, **kwargs) -> str:
    text = _STRINGS[_lang].get(key) or _STRINGS["en"].get(key, key)
    return text.format(**kwargs) if kwargs else text
