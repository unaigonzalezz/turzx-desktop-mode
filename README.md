<h1 align="center">TURZX Desktop Mode</h1>

<p align="center">
  <b>Use your TURZX / Turing USB smart screen as a real extended Windows monitor.</b>
</p>

<p align="center">
  <a href="#why">Why</a> -
  <a href="#supported-screens">Supported screens</a> -
  <a href="#install">Install</a> -
  <a href="#usage">Usage</a> -
  <a href="#support">Support</a> -
  <a href="#contributing">Contributing</a> -
  <a href="#acknowledgements">Acknowledgements</a> -
  <a href="#license">License</a>
</p>

<p align="center">
  <img src="./docs/screenshot.png" alt="TURZX Desktop Mode settings window">
</p>

Drag windows onto the screen, play videos, put a browser, Spotify or a dashboard on it, just like
any other monitor.

## Why

The official TURZX software has a **Desktop Mode** that turns some of its screens into a normal
monitor, such as the **8.8"** model. The **9.2" bar (1920x462) has no native Desktop Mode**: the
vendor app and AIDA64 can only show sensor panels, images and videos on it.

TURZX Desktop Mode adds that missing mode by combining:

1. **[Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver)** (open source),
   which adds a virtual monitor with the screen's resolution to Windows.
2. A small service that captures that monitor (with the mouse cursor), rotates it to the panel's
   native orientation, encodes it as JPEG and sends it over USB (≈20-30 fps, only when something changes).

## Supported screens

The newer USB models (they appear as a WinUSB device, **not** a COM port), VID `1CBE`:

| Model | PID | Native resolution | Tested |
|---|---|---|---|
| TURZX 9.2" | `0092` | 462x1920 | ✅ |
| Turing 8.8" (HW v1.x) | `0088` | 480x1920 | |
| Turing 2.8" round, 4.6", 5.2", 8.0", 12.3" | `0028` `0046` `0050` `0080` `0123` | | |

Older serial models (3.5", 5" rev C, 8.8" rev C...) use a different protocol and are not supported.

## Install

Requires Windows 10/11 and Python 3.10+.

```powershell
git clone https://github.com/unaigonzalezz/turzx-desktop-mode
cd turzx-desktop-mode
python -m venv .venv
.venv\Scripts\pip install .
.venv\Scripts\turzx-desktop-mode-gui
```

Then, in the **Virtual monitor** tab, click **Install / apply resolution** (asks for administrator
rights once) and place the new monitor where the screen physically is in *Windows Settings > Display*.

**Close the vendor app (TURZX) and AIDA64 first**: only one program can use the screen at a time.
TURZX Desktop Mode releases the screen while streaming is stopped.

## Usage

`turzx-desktop-mode-gui` opens the settings window and a tray icon. Closing the window keeps it running in
the tray. Every change applies live and is saved to `%APPDATA%\TurzxDesktopMode\config.json`.

| Tab | Settings |
|---|---|
| Screen | model (auto-detected), brightness, orientation, test pattern |
| Capture | monitor to show (automatic = the virtual one), max FPS, JPEG quality, cursor, aspect ratio |
| Virtual monitor | driver status, install / change resolution / uninstall |
| General | start with Windows, stream on launch, start minimized |
| Support | Ko-fi and GitHub links, contribute or report an issue |

Command line:

```text
turzx-desktop-mode                 settings window + tray (same as turzx-desktop-mode gui)
turzx-desktop-mode run [--fps 60]  stream without UI
turzx-desktop-mode monitors        list monitors and their keys
turzx-desktop-mode devices         list connected screens
turzx-desktop-mode test-pattern    check the orientation
turzx-desktop-mode vdd status|install|uninstall [--width W --height H]
```

## Project layout

```text
src/turzx_desktop_mode/
  protocol.py   USB protocol and Panel class (no UI, reusable on its own)
  capture.py    monitor enumeration, cursor, frame fitting/rotation/encoding
  service.py    MonitorService: capture + USB threads, reconnects, status
  config.py     AppConfig dataclasses, JSON load/save with validation
  vdd.py        Virtual Display Driver status and elevated install
  gui.py        tkinter settings window
  tray.py       pystray tray icon
  cli.py        command line entry points
  i18n.py       UI strings
  resources/install_virtual_monitor.ps1
tests/
```

Using the screen from your own code:

```python
from PIL import Image
from turzx_desktop_mode.capture import encode_frame, view_size
from turzx_desktop_mode.protocol import Panel

with Panel() as panel:
    panel.resync()
    img = Image.open("banner.png").convert("RGB").resize(view_size(panel.model.native_size, 270))
    panel.send_jpeg(encode_frame(img, rotation=270, quality=85))
```

## Protocol

Every command is a 500-byte header encrypted with DES-CBC (key and IV `slv3tuzx`, PKCS7) in a
512-byte packet ending with `A1 1A`, optionally followed by a payload. Command `101` shows a JPEG
(size big-endian at bytes 8-11), `14` sets the brightness, `10` syncs. Each reply (512 bytes,
first byte = command id) is followed by a zero-length packet that **must be read**, or the panel's
queue fills up and it stops accepting writes.

## Development

```powershell
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\pytest
```

## Support

If you enjoy this project, you can support its development by buying me a coffee ☕ or starring the
project on GitHub ⭐.

Every coffee and every star helps me continue improving the app, adding new features, and maintaining
future updates.

<a href="https://ko-fi.com/X8X4LBFTT" target="_blank">
  <img src="https://storage.ko-fi.com/cdn/kofi2.png?v=3" alt="Buy me a coffee on Ko-fi" height="36">
</a>

- ☕ [Buy me a coffee on Ko-fi](https://ko-fi.com/X8X4LBFTT)
- ⭐ [Star this project on GitHub](https://github.com/unaigonzalezz/turzx-desktop-mode)

The same links are in the app, in the **Support** tab and the tray menu.

## Contributing

Pull requests are welcome on [GitHub](https://github.com/unaigonzalezz/turzx-desktop-mode). Testing on
other Turing / TURZX USB models is especially helpful: if you have one, please open an
[issue](https://github.com/unaigonzalezz/turzx-desktop-mode/issues) with the result. For bigger changes,
open an issue first to discuss what you would like to change. Commits follow
[Conventional Commits](https://www.conventionalcommits.org/).

## Acknowledgements

This project stands on the work of others:

- **[turing-smart-screen-python](https://github.com/mathoudebine/turing-smart-screen-python)**
  by Matthieu Houdebine and contributors, which reverse-engineered and documented the protocol of
  these screens, including the USB models.
- **[turing-smart-screen-cli](https://github.com/phstudy/turing-smart-screen-cli)** by phstudy,
  whose notes on the USB transport (DES/PKCS7 headers, replies) made the protocol clear.
- **[Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver)** by
  MikeTheTech and the VirtualDrivers team, which provides the virtual monitor.
- The Python libraries it is built on: [PyUSB](https://github.com/pyusb/pyusb),
  [libusb](https://libusb.info/) (via [libusb-package](https://github.com/pyocd/libusb-package)),
  [PyCryptodome](https://www.pycryptodome.org/), [python-mss](https://github.com/BoboTiG/python-mss),
  [Pillow](https://python-pillow.org/) and [pystray](https://github.com/moses-palmer/pystray).

Thanks to all of them!

## License

MIT. Not affiliated with Turing / TURZX.
