from turzx_desktop_mode import protocol


def test_packet_layout_and_roundtrip():
    header = protocol.build_header(protocol.CMD_BRIGHTNESS, now=1_700_000_000.0)
    header[8] = 51
    packet = protocol.encrypt_header(header)
    assert len(packet) == protocol.PACKET_SIZE
    assert packet[510:] == b"\xa1\x1a"
    assert protocol.decrypt_packet(packet) == bytes(header)


def test_header_fields():
    header = protocol.build_header(101)
    assert header[0] == 101 and header[2:4] == b"\x1a\x6d" and len(header) == 500


def test_jpeg_command_carries_size_and_payload():
    jpeg = b"\xff\xd8" + b"x" * 1000 + b"\xff\xd9"
    data = protocol.jpeg_command(jpeg)
    header = protocol.decrypt_packet(data[:512])
    assert header[0] == protocol.CMD_UPLOAD_JPEG
    assert int.from_bytes(header[8:12], "big") == len(jpeg)
    assert data[512:] == jpeg


def test_jpeg_too_large():
    try:
        protocol.jpeg_command(b"0" * (protocol.MAX_PAYLOAD + 1))
    except protocol.PanelError:
        return
    raise AssertionError("expected PanelError")


def test_models():
    assert protocol.MODELS[0x0092].native_size == (462, 1920)
