from __future__ import annotations

import webbrowser
from typing import Callable

import pystray

from . import KOFI_URL, winutil
from .i18n import t
from .service import MonitorService


class TrayIcon:
    def __init__(self, service: MonitorService, post: Callable[[Callable[[], None]], None],
                 on_show: Callable[[], None], on_quit: Callable[[], None],
                 on_brightness: Callable[[int], None]):
        self.service = service
        self._active = None

        def ui(fn):
            return lambda icon, item: post(fn)

        def brightness_item(level: int):
            return pystray.MenuItem(f"{level}%", ui(lambda: on_brightness(level)),
                                    checked=lambda item: service.config.display.brightness == level, radio=True)

        menu = pystray.Menu(
            pystray.MenuItem(t("tray.show"), ui(on_show), default=True),
            pystray.MenuItem(lambda item: t("stop") if service.streaming else t("start"), ui(service.toggle)),
            pystray.MenuItem(t("tray.brightness"),
                             pystray.Menu(*[brightness_item(b) for b in (10, 25, 50, 75, 100)])),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("\u2615 " + t("support.kofi"), lambda icon, item: webbrowser.open(KOFI_URL)),
            pystray.MenuItem(t("tray.quit"), ui(on_quit)),
        )
        self.icon = pystray.Icon("turzx-desktop-mode", winutil.app_icon(64, False), t("app_title"), menu)

    def start(self) -> None:
        self.icon.run_detached()

    def refresh(self) -> None:
        status = self.service.status()
        active = self.service.streaming
        if active != self._active:
            self._active = active
            self.icon.icon = winutil.app_icon(64, active)
            self.icon.update_menu()
        title = f"{t('app_title')} - {t('state.' + status.state.value, detail=status.detail)}"
        if self.icon.title != title[:127]:
            self.icon.title = title[:127]

    def stop(self) -> None:
        self.icon.stop()
