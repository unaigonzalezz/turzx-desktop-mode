from __future__ import annotations

import argparse
import logging
import logging.handlers
import sys
import time
from pathlib import Path

from . import __version__, capture, i18n, vdd
from .config import AppConfig, app_dir


def _setup_logging(verbose: bool, to_file: bool) -> None:
    handlers: list[logging.Handler] = []
    if sys.stderr is not None:  # none under pythonw
        handlers.append(logging.StreamHandler())
    if to_file:
        app_dir().mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            app_dir() / "turzx-desktop-mode.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8"))
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="turzx-desktop-mode",
                                 description="Use a Turing/TURZX USB smart screen as a Windows monitor.")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--config", type=Path, help="config file (default: %%APPDATA%%\\TurzxDesktopMode\\config.json)")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="command")

    g = sub.add_parser("gui", help="settings window and tray icon (default)")
    g.add_argument("--minimized", action="store_true", help="start hidden in the tray")

    r = sub.add_parser("run", help="stream without any UI")
    r.add_argument("--monitor", help="monitor key or \\\\.\\DISPLAYn (see 'monitors'); default: config")
    r.add_argument("--rotation", type=int, choices=(0, 90, 180, 270))
    r.add_argument("--fps", type=int)
    r.add_argument("--quality", type=int)
    r.add_argument("--brightness", type=int)

    sub.add_parser("monitors", help="list monitors")
    sub.add_parser("devices", help="list connected screens")
    tp = sub.add_parser("test-pattern", help="show a test pattern")
    tp.add_argument("--rotation", type=int, choices=(0, 90, 180, 270))

    v = sub.add_parser("vdd", help="virtual monitor driver")
    v.add_argument("action", choices=("status", "install", "uninstall"))
    v.add_argument("--width", type=int)
    v.add_argument("--height", type=int)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    command = args.command or "gui"
    _setup_logging(args.verbose, to_file=command in ("gui", "run"))
    capture.enable_dpi_awareness()
    config = AppConfig.load(args.config)

    if command == "gui":
        return run_gui(config, args.config, minimized=args.minimized or config.start_minimized)
    if command == "run":
        return run_headless(config, args)
    if command == "monitors":
        for m in capture.list_monitors():
            print(f"{m.device:<14} {m.label():<45} at ({m.left},{m.top})  key={m.key}")
        return 0
    if command == "devices":
        from .protocol import find_devices
        models = find_devices()
        for m in models:
            print(f"{m.name}  PID {m.product_id:04X}  {m.width}x{m.height}")
        if not models:
            print("No supported screen connected.")
        return 0 if models else 1
    if command == "test-pattern":
        from .protocol import Panel, PanelError
        rotation = args.rotation if args.rotation is not None else config.display.rotation
        try:
            with Panel(config.display.product_id) as panel:
                panel.resync()
                size = capture.view_size(panel.model.native_size, rotation)
                panel.send_jpeg(capture.encode_frame(capture.test_pattern(size), rotation, 90))
        except PanelError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"Test pattern sent ({size[0]}x{size[1]}, rotation {rotation}).")
        return 0
    if command == "vdd":
        if args.action == "status":
            print("installed" if vdd.is_installed() else "not installed")
            for w, h in vdd.configured_resolutions():
                print(f"  mode {w}x{h}")
            for m in capture.list_monitors():
                if m.is_virtual:
                    print(f"  active: {m.device} {m.width}x{m.height}")
            return 0
        vm = config.virtual_monitor
        code = vdd.run_elevated(width=args.width or vm.width, height=args.height or vm.height,
                                uninstall=args.action == "uninstall")
        print("ok" if code == 0 else f"failed ({code}); log: %TEMP%\\turzx_desktop_mode_vdd.log")
        return 0 if code == 0 else 1
    return 2


def run_headless(config: AppConfig, args) -> int:
    from .service import MonitorService
    import dataclasses
    cap = dataclasses.replace(config.capture)
    disp = dataclasses.replace(config.display)
    if args.monitor:
        cap.monitor = args.monitor
    if args.fps:
        cap.fps = args.fps
    if args.quality:
        cap.quality = args.quality
    if args.rotation is not None:
        disp.rotation = args.rotation
    if args.brightness is not None:
        disp.brightness = args.brightness
    service = MonitorService(dataclasses.replace(config, capture=cap, display=disp))
    service.start()
    try:
        while True:
            time.sleep(5)
            st = service.status()
            logging.getLogger("turzx_desktop_mode").info("%s %s %.1f fps", st.state.value, st.detail, st.fps)
    except KeyboardInterrupt:
        pass
    finally:
        service.shutdown()
    return 0


def run_gui(config: AppConfig, config_path: Path | None, minimized: bool) -> int:
    from . import winutil
    from .gui import SettingsWindow
    from .service import MonitorService
    from .tray import TrayIcon

    if not winutil.acquire_single_instance():
        winutil.message_box(i18n.t("already_running"), i18n.t("app_title"))
        return 1
    winutil.migrate_legacy_autostart()

    service = MonitorService(config)
    window: SettingsWindow
    tray: TrayIcon

    def quit_app():
        tray.stop()
        service.shutdown()
        window.destroy()

    window = SettingsWindow(service, config_path, on_quit=quit_app)
    tray = TrayIcon(service, window.post, on_show=window.show, on_quit=quit_app,
                    on_brightness=window.set_brightness)
    window.tickers.append(tray.refresh)
    tray.start()
    if config.stream_on_start:
        service.start()
    try:
        window.run(minimized=minimized)
    finally:
        service.shutdown()
        try:
            tray.stop()
        except Exception:
            pass
    return 0


def gui_main() -> int:
    return main(["gui", *sys.argv[1:]])
