import io

from PIL import Image

from turzx_desktop_mode import capture


def mon(key, w, h, virtual=False, primary=False, left=0):
    return capture.Monitor(key, "\\\\.\\DISPLAY1", key, "MTT1337" if virtual else "ABC0001",
                           left, 0, w, h, primary)


def test_view_size():
    assert capture.view_size((462, 1920), 270) == (1920, 462)
    assert capture.view_size((462, 1920), 0) == (462, 1920)


def test_pick_monitor_prefers_virtual_with_exact_size():
    ms = [mon("a", 1920, 1080, primary=True), mon("b", 1920, 462), mon("v", 1920, 462, virtual=True)]
    assert capture.pick_monitor(ms, "auto", (1920, 462)).key == "v"
    assert capture.pick_monitor(ms, "b", (1920, 462)).key == "b"
    assert capture.pick_monitor(ms, "missing", (1920, 462)) is None


def test_pick_monitor_by_aspect_ratio():
    ms = [mon("a", 1920, 1080, primary=True), mon("v", 3840, 924, virtual=True)]
    assert capture.pick_monitor(ms, "auto", (1920, 462)).key == "v"
    assert capture.pick_monitor([ms[0]], "auto", (1920, 462)) is None


def test_fit_letterbox_and_stretch():
    img = Image.new("RGB", (100, 100), (255, 0, 0))
    boxed = capture.fit(img, (400, 100))
    assert boxed.size == (400, 100)
    assert boxed.getpixel((0, 50)) == (0, 0, 0) and boxed.getpixel((200, 50)) == (255, 0, 0)
    assert capture.fit(img, (400, 100), keep_aspect=False).getpixel((0, 50)) == (255, 0, 0)


def test_encode_frame_rotates_to_native():
    view = capture.test_pattern((1920, 462))
    jpeg = capture.encode_frame(view, 270, 80)
    assert Image.open(io.BytesIO(jpeg)).size == (462, 1920)


def test_pick_monitor_survives_instance_change():
    ms = [mon("ABC0001#5&1&UID1", 1920, 1080, primary=True), mon("MTT1337#1&28a6823a&2&UID256", 1920, 462, virtual=True)]
    found = capture.pick_monitor(ms, "MTT1337#1&28a6823a&1&UID256", (1920, 462))
    assert found.key == "MTT1337#1&28a6823a&2&UID256"
