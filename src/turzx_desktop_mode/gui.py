from __future__ import annotations

import dataclasses
import logging
import os
import queue
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import ttk
from typing import Callable

from PIL import ImageTk

from . import KOFI_URL, REPO_URL, __version__, capture, vdd, winutil
from .config import AppConfig, default_config_path
from .i18n import t
from .protocol import MODELS
from .service import MonitorService, State

log = logging.getLogger(__name__)

_STATE_COLORS = {
    State.STREAMING: "#22a447", State.CONNECTING: "#e0a800", State.NO_MONITOR: "#e0a800",
    State.STOPPED: "#8a8a8a", State.NO_DEVICE: "#d9342b", State.DEVICE_BUSY: "#d9342b", State.ERROR: "#d9342b",
}
_ROTATIONS = (270, 90, 0, 180)
_PREVIEW_W, _PREVIEW_H = 600, 170


class SettingsWindow:
    def __init__(self, service: MonitorService, config_path: Path | None, on_quit: Callable[[], None]):
        self.service = service
        self.config_path = config_path
        self.on_quit = on_quit
        self._calls: queue.Queue[Callable[[], None]] = queue.Queue()
        self._apply_job: str | None = None
        self._loading = False
        self._preview_src = None
        self._preview_photo = None
        self._monitors: list[capture.Monitor] = []
        self.tickers: list[Callable[[], None]] = []

        self.root = tk.Tk()
        self.root.title(t("app_title"))
        self.root.resizable(False, False)
        self._icon = ImageTk.PhotoImage(winutil.app_icon(64))
        self.root.iconphoto(True, self._icon)
        self.root.protocol("WM_DELETE_WINDOW", self.hide)
        self._build()
        self._load(service.config)
        self.root.after(250, self._tick)

    def post(self, fn: Callable[[], None]) -> None:
        # safe to call from any thread
        self._calls.put(fn)

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide(self) -> None:
        self.root.withdraw()

    def run(self, minimized: bool = False) -> None:
        if minimized:
            self.root.withdraw()
        self.root.mainloop()

    def destroy(self) -> None:
        self.root.destroy()

    def set_brightness(self, value: int) -> None:
        self.v_brightness.set(value)
        self._changed()

    def _build(self) -> None:
        root = self.root
        pad = {"padx": 10, "pady": 4}
        outer = ttk.Frame(root, padding=10)
        outer.grid(sticky="nsew")

        top = ttk.Frame(outer)
        top.grid(row=0, column=0, sticky="ew")
        self.dot = tk.Canvas(top, width=14, height=14, highlightthickness=0)
        self.dot.grid(row=0, column=0, padx=(0, 6))
        self.dot_item = self.dot.create_oval(2, 2, 12, 12, fill="#8a8a8a", outline="")
        self.l_status = ttk.Label(top, text="", width=58)
        self.l_status.grid(row=0, column=1, sticky="w")
        self.b_toggle = ttk.Button(top, text=t("start"), command=self._toggle, width=12)
        self.b_toggle.grid(row=0, column=2, sticky="e")
        top.columnconfigure(1, weight=1)

        pf = ttk.LabelFrame(outer, text=t("preview"), padding=6)
        pf.grid(row=1, column=0, sticky="ew", pady=8)
        self.preview = tk.Canvas(pf, width=_PREVIEW_W, height=_PREVIEW_H, bg="#111", highlightthickness=0)
        self.preview.grid()

        nb = ttk.Notebook(outer)
        nb.grid(row=2, column=0, sticky="nsew")

        f = ttk.Frame(nb, padding=8)
        nb.add(f, text=t("tab.display"))
        self.v_device = tk.StringVar()
        self._device_values = [t("device.auto")] + [m.name for m in MODELS.values()]
        ttk.Label(f, text=t("device")).grid(row=0, column=0, sticky="w", **pad)
        cb = ttk.Combobox(f, textvariable=self.v_device, values=self._device_values, state="readonly", width=34)
        cb.grid(row=0, column=1, sticky="w", **pad)
        cb.bind("<<ComboboxSelected>>", self._changed)
        self.l_detected = ttk.Label(f, text="", foreground="#666")
        self.l_detected.grid(row=0, column=2, sticky="w", **pad)

        self.v_brightness = tk.IntVar()
        ttk.Label(f, text=t("brightness")).grid(row=1, column=0, sticky="w", **pad)
        self._scale(f, self.v_brightness, 0, 100, row=1)

        self.v_rotation = tk.StringVar()
        self._rotation_labels = [t(f"rot.{r}") for r in _ROTATIONS]
        ttk.Label(f, text=t("rotation")).grid(row=2, column=0, sticky="w", **pad)
        cb = ttk.Combobox(f, textvariable=self.v_rotation, values=self._rotation_labels, state="readonly", width=34)
        cb.grid(row=2, column=1, sticky="w", **pad)
        cb.bind("<<ComboboxSelected>>", self._changed)
        ttk.Button(f, text=t("test_pattern"), command=lambda: self.service.show_test_pattern()).grid(
            row=3, column=1, sticky="w", **pad)

        f = ttk.Frame(nb, padding=8)
        nb.add(f, text=t("tab.capture"))
        self.v_monitor = tk.StringVar()
        ttk.Label(f, text=t("monitor")).grid(row=0, column=0, sticky="w", **pad)
        self.cb_monitor = ttk.Combobox(f, textvariable=self.v_monitor, state="readonly", width=44)
        self.cb_monitor.grid(row=0, column=1, sticky="w", **pad)
        self.cb_monitor.bind("<<ComboboxSelected>>", self._changed)
        ttk.Button(f, text=t("refresh"), command=self._refresh_monitors).grid(row=0, column=2, **pad)

        self.v_fps = tk.IntVar()
        ttk.Label(f, text=t("fps")).grid(row=1, column=0, sticky="w", **pad)
        self._scale(f, self.v_fps, 1, 60, row=1)
        self.v_quality = tk.IntVar()
        ttk.Label(f, text=t("quality")).grid(row=2, column=0, sticky="w", **pad)
        self._scale(f, self.v_quality, 10, 95, row=2)
        self.v_cursor = tk.BooleanVar()
        ttk.Checkbutton(f, text=t("show_cursor"), variable=self.v_cursor, command=self._changed).grid(
            row=3, column=1, sticky="w", **pad)
        self.v_aspect = tk.BooleanVar()
        ttk.Checkbutton(f, text=t("keep_aspect"), variable=self.v_aspect, command=self._changed).grid(
            row=4, column=1, sticky="w", **pad)

        f = ttk.Frame(nb, padding=8)
        nb.add(f, text=t("tab.virtual"))
        ttk.Label(f, text=t("vdd.help"), wraplength=560, foreground="#555").grid(
            row=0, column=0, columnspan=4, sticky="w", **pad)
        ttk.Label(f, text=t("vdd.status")).grid(row=1, column=0, sticky="w", **pad)
        self.l_vdd = ttk.Label(f, text="")
        self.l_vdd.grid(row=1, column=1, columnspan=3, sticky="w", **pad)
        ttk.Label(f, text=t("vdd.resolution")).grid(row=2, column=0, sticky="w", **pad)
        self.v_vw, self.v_vh = tk.IntVar(), tk.IntVar()
        res = ttk.Frame(f)
        res.grid(row=2, column=1, columnspan=3, sticky="w", **pad)
        for i, var in enumerate((self.v_vw, self.v_vh)):
            e = ttk.Spinbox(res, from_=64, to=7680, textvariable=var, width=7, command=self._changed)
            e.grid(row=0, column=i * 2)
            e.bind("<FocusOut>", self._changed)
            if i == 0:
                ttk.Label(res, text=" x ").grid(row=0, column=1)
        ttk.Button(res, text=t("vdd.use_panel"), command=self._use_panel_resolution).grid(row=0, column=3, padx=10)
        btns = ttk.Frame(f)
        btns.grid(row=3, column=0, columnspan=4, sticky="w", **pad)
        self.b_vdd_install = ttk.Button(btns, text=t("vdd.install"), command=self._vdd_install)
        self.b_vdd_install.grid(row=0, column=0, padx=(0, 6))
        self.b_vdd_remove = ttk.Button(btns, text=t("vdd.uninstall"), command=self._vdd_uninstall)
        self.b_vdd_remove.grid(row=0, column=1, padx=6)
        ttk.Button(btns, text=t("vdd.display_settings"), command=vdd.open_display_settings).grid(row=0, column=2, padx=6)
        self.l_vdd_msg = ttk.Label(f, text="", foreground="#555")
        self.l_vdd_msg.grid(row=4, column=0, columnspan=4, sticky="w", **pad)

        f = ttk.Frame(nb, padding=8)
        nb.add(f, text=t("tab.general"))
        self.v_autostart = tk.BooleanVar(value=winutil.is_autostart_enabled())
        ttk.Checkbutton(f, text=t("autostart"), variable=self.v_autostart, command=self._autostart).grid(
            row=0, column=0, columnspan=2, sticky="w", **pad)
        self.v_stream_on_start = tk.BooleanVar()
        ttk.Checkbutton(f, text=t("stream_on_start"), variable=self.v_stream_on_start, command=self._changed).grid(
            row=1, column=0, columnspan=2, sticky="w", **pad)
        self.v_start_min = tk.BooleanVar()
        ttk.Checkbutton(f, text=t("start_minimized"), variable=self.v_start_min, command=self._changed).grid(
            row=2, column=0, columnspan=2, sticky="w", **pad)
        ttk.Button(f, text=t("open_folder"), command=self._open_folder).grid(row=3, column=0, columnspan=2,
                                                                             sticky="w", **pad)

        f = ttk.Frame(nb, padding=8)
        nb.add(f, text=t("tab.support"))
        ttk.Label(f, text=t("support.text"), wraplength=580, justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w", **pad)
        ttk.Label(f, text=t("support.thanks"), wraplength=580, justify="left", foreground="#555").grid(
            row=1, column=0, columnspan=2, sticky="w", **pad)
        links = ttk.Frame(f)
        links.grid(row=2, column=0, columnspan=2, sticky="w", **pad)
        ttk.Button(links, text="\u2615 " + t("support.kofi"), command=lambda: webbrowser.open(KOFI_URL)).grid(
            row=0, column=0, padx=(0, 6))
        ttk.Button(links, text="\u2b50 " + t("support.star"), command=lambda: webbrowser.open(REPO_URL)).grid(
            row=0, column=1, padx=6)
        ttk.Separator(f).grid(row=3, column=0, columnspan=2, sticky="ew", pady=10)
        ttk.Label(f, text=t("support.contribute"), wraplength=580, justify="left").grid(
            row=4, column=0, columnspan=2, sticky="w", **pad)
        contrib = ttk.Frame(f)
        contrib.grid(row=5, column=0, columnspan=2, sticky="w", **pad)
        ttk.Button(contrib, text=t("support.repo"), command=lambda: webbrowser.open(REPO_URL)).grid(
            row=0, column=0, padx=(0, 6))
        ttk.Button(contrib, text=t("support.issue"),
                   command=lambda: webbrowser.open(REPO_URL + "/issues/new")).grid(row=0, column=1, padx=6)
        ttk.Label(f, text=f"{t('app_title')} {__version__} - MIT", foreground="#888").grid(
            row=6, column=0, columnspan=2, sticky="w", **pad)

    def _scale(self, parent, var: tk.IntVar, lo: int, hi: int, row: int) -> None:
        label = ttk.Label(parent, width=4)

        def moved(_=None):
            var.set(int(float(scale.get())))
            label.configure(text=str(var.get()))
            self._changed()

        scale = ttk.Scale(parent, from_=lo, to=hi, orient="horizontal", length=300, command=moved)
        scale.grid(row=row, column=1, sticky="w", padx=10, pady=4)
        label.grid(row=row, column=2, sticky="w")
        var.trace_add("write", lambda *_: (scale.set(var.get()), label.configure(text=str(var.get()))))

    def _load(self, cfg: AppConfig) -> None:
        self._loading = True
        try:
            pid = cfg.display.product_id
            self.v_device.set(MODELS[pid].name if pid in MODELS else self._device_values[0])
            self.v_brightness.set(cfg.display.brightness)
            self.v_rotation.set(self._rotation_labels[_ROTATIONS.index(cfg.display.rotation)])
            self.v_fps.set(cfg.capture.fps)
            self.v_quality.set(cfg.capture.quality)
            self.v_cursor.set(cfg.capture.show_cursor)
            self.v_aspect.set(cfg.capture.keep_aspect)
            self.v_vw.set(cfg.virtual_monitor.width)
            self.v_vh.set(cfg.virtual_monitor.height)
            self.v_stream_on_start.set(cfg.stream_on_start)
            self.v_start_min.set(cfg.start_minimized)
            self._refresh_monitors(select=cfg.capture.monitor)
            self._refresh_vdd()
        finally:
            self._loading = False

    def _read(self) -> AppConfig:
        cfg = self.service.config
        names = {m.name: pid for pid, m in MODELS.items()}
        monitor_idx = self.cb_monitor.current()
        monitor = "auto" if monitor_idx <= 0 else self._monitors[monitor_idx - 1].key
        rot_idx = self._rotation_labels.index(self.v_rotation.get()) if self.v_rotation.get() in self._rotation_labels else 0

        def safe_int(var, default):
            try:
                return int(var.get())
            except (tk.TclError, ValueError):
                return default

        return dataclasses.replace(
            cfg,
            display=dataclasses.replace(cfg.display, product_id=names.get(self.v_device.get()),
                                        brightness=self.v_brightness.get(), rotation=_ROTATIONS[rot_idx]),
            capture=dataclasses.replace(cfg.capture, monitor=monitor, fps=self.v_fps.get(),
                                        quality=self.v_quality.get(), show_cursor=self.v_cursor.get(),
                                        keep_aspect=self.v_aspect.get()),
            virtual_monitor=dataclasses.replace(cfg.virtual_monitor,
                                                width=safe_int(self.v_vw, cfg.virtual_monitor.width),
                                                height=safe_int(self.v_vh, cfg.virtual_monitor.height)),
            stream_on_start=self.v_stream_on_start.get(),
            start_minimized=self.v_start_min.get(),
        ).normalized()

    def _changed(self, *_):
        if self._loading:
            return
        if self._apply_job:
            self.root.after_cancel(self._apply_job)
        self._apply_job = self.root.after(250, self._apply)

    def _apply(self) -> None:
        self._apply_job = None
        cfg = self._read()
        self.service.update_config(cfg)
        try:
            cfg.save(self.config_path)
        except OSError as exc:
            log.error("Cannot save config: %s", exc)

    def _toggle(self) -> None:
        self.service.toggle()
        self._update_status()

    def _refresh_monitors(self, select: str | None = None) -> None:
        select = select if select is not None else self._read().capture.monitor
        self._monitors = capture.list_monitors()
        values = [t("monitor.auto")] + [m.label() for m in self._monitors]
        self.cb_monitor.configure(values=values)
        keys = [m.key for m in self._monitors]
        self.cb_monitor.current(keys.index(select) + 1 if select in keys else 0)
        self._refresh_vdd()

    def _refresh_vdd(self) -> None:
        installed = vdd.is_installed()
        active = next((m for m in self._monitors if m.is_virtual), None)
        text = t("vdd.installed") if installed else t("vdd.not_installed")
        text += " - " + (t("vdd.active", label=active.label()) if active else t("vdd.inactive"))
        self.l_vdd.configure(text=text)
        self.b_vdd_remove.state(["!disabled"] if installed else ["disabled"])

    def _use_panel_resolution(self) -> None:
        st = self.service.status()
        model = st.model or MODELS.get(self.service.config.display.product_id or 0x0092)
        w, h = capture.view_size(model.native_size, self.service.config.display.rotation)
        self.v_vw.set(w)
        self.v_vh.set(h)
        self._changed()

    def _run_vdd(self, **kwargs) -> None:
        self.l_vdd_msg.configure(text=t("vdd.working"))
        for b in (self.b_vdd_install, self.b_vdd_remove):
            b.state(["disabled"])

        def work():
            code = vdd.run_elevated(**kwargs)

            def done():
                self.b_vdd_install.state(["!disabled"])
                self.l_vdd_msg.configure(text=t("vdd.done") if code == 0 else t("vdd.failed", code=code))
                self.root.after(3000, self._refresh_monitors)
                self._refresh_monitors()
            self.post(done)
        threading.Thread(target=work, daemon=True).start()

    def _vdd_install(self) -> None:
        self._apply()
        cfg = self.service.config.virtual_monitor
        self._run_vdd(width=cfg.width, height=cfg.height)

    def _vdd_uninstall(self) -> None:
        self._run_vdd(uninstall=True)

    def _autostart(self) -> None:
        try:
            winutil.set_autostart(self.v_autostart.get())
        except OSError as exc:
            log.error("Cannot change autostart: %s", exc)
            self.v_autostart.set(winutil.is_autostart_enabled())

    def _open_folder(self) -> None:
        path = (self.config_path or default_config_path()).parent
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(path)

    def _tick(self) -> None:
        while not self._calls.empty():
            try:
                self._calls.get_nowait()()
            except Exception:
                log.exception("UI callback failed")
        for fn in self.tickers:
            try:
                fn()
            except Exception:
                log.exception("Ticker failed")
        if self.root.state() != "withdrawn":
            self._update_status()
            self._update_preview()
        self.root.after(200, self._tick)

    def _update_status(self) -> None:
        st = self.service.status()
        text = t(f"state.{st.state.value}", detail=st.detail)
        if st.state == State.STREAMING:
            text += " - " + t("status.fps", fps=st.fps)
            if st.monitor:
                text += f" - {st.monitor.name}"
        elif st.state in (State.DEVICE_BUSY, State.ERROR) and st.detail:
            text += f": {st.detail[:60]}"
        self.l_status.configure(text=text)
        self.dot.itemconfigure(self.dot_item, fill=_STATE_COLORS.get(st.state, "#8a8a8a"))
        self.b_toggle.configure(text=t("stop") if self.service.streaming else t("start"))
        self.l_detected.configure(text=f"{t('detected')}: {st.model.name}" if st.model else "")

    def _update_preview(self) -> None:
        img = self.service.preview()
        if img is None or img is self._preview_src:
            return
        self._preview_src = img
        scale = min(_PREVIEW_W / img.width, _PREVIEW_H / img.height)
        thumb = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
        self._preview_photo = ImageTk.PhotoImage(thumb)
        self.preview.delete("all")
        self.preview.create_image(_PREVIEW_W // 2, _PREVIEW_H // 2, image=self._preview_photo)
