# capture thread: grabs the monitor and keeps only the latest encoded frame.
# usb thread: owns the panel, reconnects, runs commands and sends frames; it releases
# the device while stopped so the vendor app can use it.

from __future__ import annotations

import enum
import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable

import mss
from PIL import Image

from . import capture
from .config import AppConfig
from .protocol import DEFAULT_MODEL, MODELS, Model, Panel, PanelBusyError, PanelError

log = logging.getLogger(__name__)

_MSS = getattr(mss, "MSS", None) or mss.mss


class State(enum.Enum):
    STOPPED = "stopped"
    CONNECTING = "connecting"
    NO_DEVICE = "no_device"
    DEVICE_BUSY = "device_busy"
    NO_MONITOR = "no_monitor"
    STREAMING = "streaming"
    ERROR = "error"


@dataclass(frozen=True)
class Status:
    state: State
    detail: str = ""
    fps: float = 0.0
    model: Model | None = None
    monitor: capture.Monitor | None = None


class MonitorService:
    RECONNECT_DELAY = 2.0
    MONITOR_REFRESH = 2.0

    def __init__(self, config: AppConfig):
        self._config = config.normalized()
        self._lock = threading.Lock()
        self._streaming = False
        self._quit = threading.Event()
        self._wake = threading.Event()
        self._commands: queue.Queue[Callable[[Panel], None]] = queue.Queue()
        self._frame: bytes | None = None
        self._frame_cv = threading.Condition()
        self._preview: Image.Image | None = None
        self._hold_until = 0.0
        self._state = State.STOPPED
        self._detail = ""
        self._model: Model | None = None
        self._connected = False
        self._monitor: capture.Monitor | None = None
        self._sent = 0
        self._fps = 0.0
        self._threads = [threading.Thread(target=self._usb_loop, name="turzx-usb", daemon=True),
                         threading.Thread(target=self._capture_loop, name="turzx-capture", daemon=True)]
        for t in self._threads:
            t.start()

    @property
    def config(self) -> AppConfig:
        with self._lock:
            return self._config

    def update_config(self, config: AppConfig) -> None:
        config = config.normalized()
        with self._lock:
            old, self._config = self._config, config
        if old.display.brightness != config.display.brightness:
            self._submit(lambda p: p.set_brightness(config.display.brightness))
        if old.display.product_id != config.display.product_id:
            self._submit(None)  # none = reconnect
        self._wake.set()

    @property
    def streaming(self) -> bool:
        return self._streaming

    def start(self) -> None:
        self._streaming = True
        self._wake.set()

    def stop(self) -> None:
        self._streaming = False
        self._wake.set()

    def toggle(self) -> None:
        self.stop() if self._streaming else self.start()

    def show_test_pattern(self, seconds: float = 5.0) -> None:
        def run(panel: Panel):
            size = capture.view_size(panel.model.native_size, self.config.display.rotation)
            img = capture.test_pattern(size)
            panel.send_jpeg(capture.encode_frame(img, self.config.display.rotation, 90))
            with self._lock:
                self._preview = img
            self._hold_until = time.monotonic() + seconds
        self._submit(run)

    def status(self) -> Status:
        with self._lock:
            return Status(self._state, self._detail, self._fps, self._model, self._monitor)

    def preview(self) -> Image.Image | None:
        with self._lock:
            return self._preview

    def shutdown(self, timeout: float = 2.0) -> None:
        self._quit.set()
        self._wake.set()
        with self._frame_cv:
            self._frame_cv.notify_all()
        for t in self._threads:
            t.join(timeout)

    def _submit(self, fn: Callable[[Panel], None] | None) -> None:
        self._commands.put(fn)
        self._wake.set()

    def _set_state(self, state: State, detail: str = "") -> None:
        with self._lock:
            if (self._state, self._detail) != (state, detail):
                log.info("State: %s %s", state.value, detail)
            self._state, self._detail = state, detail

    def _native_size(self) -> tuple[int, int]:
        model = self._model or MODELS.get(self.config.display.product_id or 0, DEFAULT_MODEL)
        return model.native_size

    def _usb_loop(self) -> None:
        panel: Panel | None = None
        failures = 0
        last_fps_t, self._sent = time.monotonic(), 0

        def release():
            nonlocal panel
            if panel:
                panel.close()
                panel = None
            self._connected = False

        while not self._quit.is_set():
            now = time.monotonic()
            if now - last_fps_t >= 1.0:
                with self._lock:
                    self._fps = self._sent / (now - last_fps_t)
                self._sent, last_fps_t = 0, now

            wanted = self._streaming or not self._commands.empty() or now < self._hold_until
            if not wanted:
                release()
                if self._state != State.STOPPED:
                    self._set_state(State.STOPPED)
                with self._lock:
                    self._fps = 0.0
                self._wake.wait(0.5)
                self._wake.clear()
                continue

            if panel is None:
                self._set_state(State.CONNECTING)
                try:
                    panel = Panel(self.config.display.product_id)
                    panel.resync()
                    panel.set_brightness(self.config.display.brightness)
                    self._model, failures = panel.model, 0
                    self._connected = True
                    self._set_state(State.STREAMING if self._streaming else State.STOPPED)
                except PanelBusyError as exc:
                    self._set_state(State.DEVICE_BUSY, str(exc))
                except PanelError as exc:
                    self._set_state(State.NO_DEVICE, str(exc))
                except Exception as exc:
                    log.exception("Cannot open panel")
                    self._set_state(State.ERROR, str(exc))
                if panel is None:
                    self._drain_commands()
                    self._wake.wait(self.RECONNECT_DELAY)
                    self._wake.clear()
                    continue

            try:
                while not self._commands.empty():
                    fn = self._commands.get_nowait()
                    if fn is None:
                        release()
                        break
                    fn(panel)
                if panel is None:
                    continue
                if time.monotonic() < self._hold_until or not self._streaming:
                    self._wake.wait(0.1)
                    self._wake.clear()
                    continue
                frame = self._take_frame(0.2)
                if frame is None:
                    continue
                panel.send_jpeg(frame)
                self._sent += 1
                failures = 0
            except PanelError as exc:
                failures += 1
                log.warning("USB error (%d): %s", failures, exc)
                if failures >= 3:
                    release()
                    self._set_state(State.NO_DEVICE, str(exc))
                    self._wake.wait(self.RECONNECT_DELAY)
                else:
                    try:
                        panel.resync()
                    except PanelError:
                        pass
        release()

    def _drain_commands(self) -> None:
        while not self._commands.empty():
            self._commands.get_nowait()

    def _take_frame(self, timeout: float) -> bytes | None:
        with self._frame_cv:
            if self._frame is None:
                self._frame_cv.wait(timeout)
            frame, self._frame = self._frame, None
            return frame

    def _capture_loop(self) -> None:
        sct = _MSS()
        monitor: capture.Monitor | None = None
        last_lookup = 0.0
        last_key = None
        last_send = 0.0
        try:
            while not self._quit.is_set():
                cfg = self.config
                if not self._streaming:
                    monitor, last_key = None, None
                    with self._lock:
                        self._monitor = None
                    time.sleep(0.2)
                    continue
                t0 = time.monotonic()
                size = capture.view_size(self._native_size(), cfg.display.rotation)

                if monitor is None or t0 - last_lookup > self.MONITOR_REFRESH:
                    monitor = capture.pick_monitor(capture.list_monitors(), cfg.capture.monitor, size)
                    last_lookup = t0
                    with self._lock:
                        self._monitor = monitor
                if monitor is None:
                    if self._connected:
                        self._set_state(State.NO_MONITOR, f"{size[0]}x{size[1]}")
                    time.sleep(0.5)
                    continue
                if self._connected and self._state == State.NO_MONITOR:
                    self._set_state(State.STREAMING)

                try:
                    shot = sct.grab(monitor.rect)
                except Exception as exc:  # display changed, session locked...
                    log.debug("Capture failed: %s", exc)
                    monitor = None
                    sct.close()
                    sct = _MSS()
                    time.sleep(0.5)
                    continue

                cursor = capture.cursor_position() if cfg.capture.show_cursor else None
                if cursor and not (monitor.left <= cursor[0] < monitor.left + monitor.width
                                   and monitor.top <= cursor[1] < monitor.top + monitor.height):
                    cursor = None
                key = (shot.raw, cursor, cfg.display.rotation, cfg.capture.quality, cfg.capture.keep_aspect, size)
                now = time.monotonic()
                if key != last_key or now - last_send > cfg.capture.keepalive:
                    img = Image.frombuffer("RGB", shot.size, shot.raw, "raw", "BGRX", 0, 1)
                    if cursor:
                        img = img.copy()
                        capture.draw_cursor(img, cursor[0] - monitor.left, cursor[1] - monitor.top,
                                            max(1.0, monitor.height / 600))
                    view = capture.fit(img, size, cfg.capture.keep_aspect)
                    jpeg = capture.encode_frame(view, cfg.display.rotation, cfg.capture.quality)
                    with self._frame_cv:
                        self._frame = jpeg  # drops a frame not sent yet
                        self._frame_cv.notify()
                    if now >= self._hold_until:
                        with self._lock:
                            self._preview = view
                    last_key, last_send = key, now

                elapsed = time.monotonic() - t0
                time.sleep(max(0.0, 1.0 / cfg.capture.fps - elapsed))
        finally:
            sct.close()
