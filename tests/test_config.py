import json

from axiom.core.config import AppConfig, ConfigStore


def test_defaults_created(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    cfg = store.load()
    assert (tmp_path / "config.json").exists()
    assert cfg.capture.method == "auto"
    assert cfg.interface.splash_enabled is True


def test_roundtrip_and_unknown_keys(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"capture": {"target_fps": 15, "bogus": 1}, "nope": {}}), encoding="utf-8")
    cfg = ConfigStore(p).load()
    assert cfg.capture.target_fps == 15
    assert cfg.capture.method == "auto"


def test_values_clamped_and_safety_rules_enforced(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"capture": {"target_fps": 999, "method": "hack"},
                             "game": "pacman", "actions": {"farm_games": 9999},
                             "logging": {"level": "LOUD"}}), encoding="utf-8")
    cfg = ConfigStore(p).load()
    assert cfg.capture.target_fps == 60
    assert cfg.capture.method == "auto"
    assert cfg.game == ""                       # unknown game: ask again at launch
    assert cfg.actions.farm_games == 50
    assert cfg.actions.real_enabled is False
    assert cfg.logging.level == "INFO"


def test_wrong_types_ignored(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"capture": {"target_fps": "fast", "crop_to_client": "yes"}}), encoding="utf-8")
    cfg = ConfigStore(p).load()
    assert cfg.capture.target_fps == AppConfig().capture.target_fps
    assert cfg.capture.crop_to_client is True


def test_corrupt_file_kept_aside(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{not json", encoding="utf-8")
    cfg = ConfigStore(p).load()
    assert cfg.capture.method == "auto"
    assert list(tmp_path.glob("config.json.corrupt-*"))


def test_reset(tmp_path):
    store = ConfigStore(tmp_path / "c.json")
    store.load().capture.target_fps = 5
    store.save()
    assert store.reset().capture.target_fps == 30
