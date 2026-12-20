# usb protocol for the newer turing / turzx screens (winusb, vid 0x1cbe):
# each command is a 500-byte header encrypted with des-cbc (key = iv = slv3tuzx, pkcs7)
# inside a 512-byte packet ending in a1 1a, optionally followed by a payload (e.g. a jpeg).
# the panel always works in portrait at its native size.

from __future__ import annotations

import logging
import struct
import time
from dataclasses import dataclass

import usb.core
import usb.util
from Crypto.Cipher import DES

log = logging.getLogger(__name__)

VENDOR_ID = 0x1CBE


@dataclass(frozen=True)
class Model:
    product_id: int
    name: str
    width: int   # native size, portrait
    height: int

    @property
    def native_size(self) -> tuple[int, int]:
        return self.width, self.height


MODELS: dict[int, Model] = {m.product_id: m for m in (
    Model(0x0028, 'Turing 2.8" round', 480, 480),
    Model(0x0046, 'Turing 4.6"', 320, 960),
    Model(0x0050, 'Turing 5.2"', 720, 1280),
    Model(0x0080, 'Turing 8.0"', 800, 1280),
    Model(0x0088, 'Turing 8.8" (v1.x)', 480, 1920),
    Model(0x0092, 'TURZX 9.2"', 462, 1920),
    Model(0x0123, 'Turing 12.3"', 720, 1920),
)}
DEFAULT_MODEL = MODELS[0x0092]

CMD_SYNC = 10
CMD_BRIGHTNESS = 14
CMD_UPLOAD_JPEG = 101
CMD_UPLOAD_PNG = 102

DES_KEY = b"slv3tuzx"
PACKET_SIZE = 512
MAX_PAYLOAD = 1024 * 1024


class PanelError(RuntimeError):
    pass


class PanelBusyError(PanelError):
    pass


def build_header(command: int, now: float | None = None) -> bytearray:
    header = bytearray(500)
    header[0] = command
    header[2] = 0x1A
    header[3] = 0x6D
    now = time.time() if now is None else now
    midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    header[4:8] = struct.pack("<I", int((now - midnight) * 1000) & 0xFFFFFFFF)
    return header


def encrypt_header(header: bytes | bytearray) -> bytes:
    cipher = DES.new(DES_KEY, DES.MODE_CBC, DES_KEY)
    pad = 8 - len(header) % 8
    encrypted = cipher.encrypt(bytes(header) + bytes([pad]) * pad)
    packet = bytearray(PACKET_SIZE)
    packet[: len(encrypted)] = encrypted
    packet[510] = 0xA1
    packet[511] = 0x1A
    return bytes(packet)


def decrypt_packet(packet: bytes) -> bytes:
    cipher = DES.new(DES_KEY, DES.MODE_CBC, DES_KEY)
    data = cipher.decrypt(packet[:504])
    return data[: -data[-1]]


def jpeg_command(jpeg: bytes) -> bytes:
    if len(jpeg) > MAX_PAYLOAD:
        raise PanelError(f"JPEG too large ({len(jpeg)} bytes > {MAX_PAYLOAD})")
    header = build_header(CMD_UPLOAD_JPEG)
    header[8:12] = len(jpeg).to_bytes(4, "big")
    return encrypt_header(header) + jpeg


def _backend():
    try:
        import libusb_package
        return libusb_package.get_libusb1_backend()
    except Exception:  # fall back to a system-wide libusb
        return None


def find_devices() -> list[Model]:
    backend = _backend()
    found = []
    for dev in usb.core.find(find_all=True, idVendor=VENDOR_ID, backend=backend) or []:
        model = MODELS.get(dev.idProduct)
        if model:
            found.append(model)
    return found


class Panel:
    # not thread-safe: use it from a single thread

    def __init__(self, product_id: int | None = None):
        backend = _backend()
        candidates = [product_id] if product_id else list(MODELS)
        dev = None
        for pid in candidates:
            dev = usb.core.find(idVendor=VENDOR_ID, idProduct=pid, backend=backend)
            if dev is not None:
                break
        if dev is None:
            raise PanelError("No Turing/TURZX USB screen found (VID 1CBE).")
        self.dev = dev
        self.model = MODELS[dev.idProduct]
        try:
            dev.set_configuration()
        except usb.core.USBError as exc:
            raise PanelBusyError(
                f"Cannot open the screen ({exc}). Close the TURZX app, AIDA64 or any other program using it."
            ) from exc
        intf = dev.get_active_configuration()[(0, 0)]

        def direction(d):
            return lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == d

        self.ep_out = usb.util.find_descriptor(intf, custom_match=direction(usb.util.ENDPOINT_OUT))
        self.ep_in = usb.util.find_descriptor(intf, custom_match=direction(usb.util.ENDPOINT_IN))
        if self.ep_out is None or self.ep_in is None:
            self.close()
            raise PanelError("USB endpoints not found.")
        log.info("Opened %s (PID %04X, %dx%d)", self.model.name, self.model.product_id, *self.model.native_size)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _transfer(self, command: int, packet: bytes, timeout: int = 2000) -> bytes | None:
        try:
            self.ep_out.write(packet, timeout)
        except usb.core.USBError as exc:
            raise PanelError(f"USB write failed: {exc}") from exc
        # each reply is followed by a zero-length packet; if it is not read the replies
        # drift, the panel's queue fills up and it stops accepting writes
        for _ in range(16):
            try:
                reply = bytes(self.ep_in.read(PACKET_SIZE, timeout))
            except usb.core.USBError:
                return None
            if not reply:
                continue
            if len(reply) == PACKET_SIZE:
                self._read_quietly(30)
            if reply[0] == command:
                return reply
            log.debug("Dropped stale reply for command %d (waiting for %d)", reply[0], command)
        return None

    def _read_quietly(self, timeout: int) -> bytes | None:
        try:
            return bytes(self.ep_in.read(PACKET_SIZE, timeout))
        except usb.core.USBError:
            return None

    def command(self, command: int, header: bytearray | None = None, payload: bytes = b"") -> bytes | None:
        header = header if header is not None else build_header(command)
        return self._transfer(command, encrypt_header(header) + payload)

    def resync(self) -> bytes | None:
        for _ in range(128):
            if self._read_quietly(100) is None:
                break
        return self.command(CMD_SYNC)

    def set_brightness(self, percent: int) -> bytes | None:
        header = build_header(CMD_BRIGHTNESS)
        header[8] = int(max(0, min(100, percent)) / 100 * 102)
        return self.command(CMD_BRIGHTNESS, header)

    def send_jpeg(self, jpeg: bytes) -> bytes | None:
        return self._transfer(CMD_UPLOAD_JPEG, jpeg_command(jpeg))

    def close(self) -> None:
        try:
            usb.util.dispose_resources(self.dev)
        except Exception:
            pass
