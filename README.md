# TURZX Monitor

Use a **Turing / TURZX USB smart screen** (like the 9.2" 1920x462 bar) as a real **extended Windows
monitor**: drag windows onto it, play videos, put a browser or a dashboard on it.

The vendor app and AIDA64 can only show sensor panels and media on these screens. TURZX Monitor
turns them into a regular monitor by combining:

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
git clone https://github.com/unaigonzalezz/turzx-monitor
cd turzx-monitor
python -m venv .venv
.venv\Scripts\pip install .
.venv\Scripts\turzx-monitor-gui
```

Then, in the **Virtual monitor** tab, click **Install / apply resolution** (asks for administrator
rights once) and place the new monitor where the screen physically is in *Windows Settings > Display*.

**Close the vendor app (TURZX) and AIDA64 first**: only one program can use the screen at a time.
TURZX Monitor releases the screen while streaming is stopped.

## Usage

`turzx-monitor-gui` opens the settings window and a tray icon. Closing the window keeps it running in
the tray. Every change applies live and is saved to `%APPDATA%\TurzxMonitor\config.json`.

| Tab | Settings |
|---|---|
| Screen | model (auto-detected), brightness, orientation, test pattern |
| Capture | monitor to show (automatic = the virtual one), max FPS, JPEG quality, cursor, aspect ratio |
| Virtual monitor | driver status, install / change resolution / uninstall |
| General | start with Windows, stream on launch, start minimized |

Command line:

```text
turzx-monitor                 settings window + tray (same as turzx-monitor gui)
turzx-monitor run [--fps 60]  stream without UI
turzx-monitor monitors        list monitors and their keys
turzx-monitor devices         list connected screens
turzx-monitor test-pattern    check the orientation
turzx-monitor vdd status|install|uninstall [--width W --height H]
```

## Project layout

```text
src/turzx_monitor/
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
from turzx_monitor.capture import encode_frame, view_size
from turzx_monitor.protocol import Panel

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

GPL-3.0-or-later. Not affiliated with Turing / TURZX.
