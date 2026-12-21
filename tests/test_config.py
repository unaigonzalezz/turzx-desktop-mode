import json

from turzx_desktop_mode.config import AppConfig


def test_roundtrip(tmp_path):
    path = tmp_path / "config.json"
    cfg = AppConfig()
    cfg.display.brightness = 77
    cfg.capture.monitor = "MTT1337#abc"
    cfg.save(path)
    loaded = AppConfig.load(path)
    assert loaded == cfg


def test_missing_file_gives_defaults(tmp_path):
    assert AppConfig.load(tmp_path / "nope.json") == AppConfig()


def test_invalid_values_are_fixed(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({
        "display": {"brightness": 500, "rotation": 45, "unknown": 1},
        "capture": {"fps": "fast", "quality": 0},
        "extra": True,
    }))
    cfg = AppConfig.load(path)
    assert cfg.display.brightness == 100
    assert cfg.display.rotation == 270
    assert cfg.capture.fps == AppConfig().capture.fps  # wrong type ignored
    assert cfg.capture.quality == 10


def test_corrupt_file(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json")
    assert AppConfig.load(path) == AppConfig()


def test_settings_migrate_from_legacy_folder(tmp_path, monkeypatch):
    from turzx_desktop_mode import config

    monkeypatch.setenv("APPDATA", str(tmp_path))
    legacy = tmp_path / "TurzxMonitor"
    legacy.mkdir()
    old = AppConfig()
    old.display.brightness = 33
    old.save(legacy / "config.json")
    assert AppConfig.load().display.brightness == 33
    assert (tmp_path / config.APP_NAME / "config.json").exists()
