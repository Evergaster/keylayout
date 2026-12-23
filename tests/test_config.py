import tomllib

from keylayout.config import Config


def test_roundtrip(tmp_path):
    path = tmp_path / "sub" / "config.toml"
    cfg = Config(
        enabled_layouts=["latam", "us"],
        assignments={"BY Tech Gaming Keyboard": "us", "AT Translated Set 2 keyboard": "latam"},
        backend="auto",
        ignore_modifiers=False,
    )
    cfg.save(path)
    loaded = Config.load(path)
    assert loaded == cfg
    data = tomllib.loads(path.read_text())
    assert data["layouts"]["enabled"] == ["latam", "us"]
    assert data["keyboards"]["BY Tech Gaming Keyboard"] == "us"
    assert data["backend"]["active"] == "auto"
    assert data["daemon"]["ignore_modifiers"] is False


def test_normalize_dedupes_and_adds_assigned_layouts():
    cfg = Config(enabled_layouts=["latam", "latam", "us"], assignments={"k": "es"})
    cfg.normalize()
    assert cfg.enabled_layouts == ["latam", "us", "es"]
    assert cfg.assignments == {"k": "es"}


def test_normalize_keeps_variants_and_drops_invalid_specs():
    cfg = Config(
        enabled_layouts=["latam(dvorak)", "custom", "us", "latam(dvorak)"],
        assignments={"k": "us(colemak)", "bad": "custom", "bad2": "latam(noexiste)"},
    )
    cfg.normalize()
    assert cfg.enabled_layouts == ["latam(dvorak)", "us", "us(colemak)"]
    assert cfg.assignments == {"k": "us(colemak)"}


def test_game_config_roundtrip_and_effective_layouts(tmp_path):
    path = tmp_path / "config.toml"
    cfg = Config(
        enabled_layouts=["latam(dvorak)"],
        assignments={"k": "latam(dvorak)"},
        game_enabled=True,
        game_layout="us",
        game_lock=False,
        game_restore=False,
        game_process_names=["factorio", " factorio ", ""],
    )
    cfg.save(path)
    loaded = Config.load(path)
    assert loaded.game_enabled is True
    assert loaded.game_layout == "us"
    assert loaded.game_lock is False
    assert loaded.game_restore is False
    assert loaded.game_process_names == ["factorio"]
    assert loaded.effective_layouts() == ["latam(dvorak)", "us"]
    loaded.game_enabled = False
    assert loaded.effective_layouts() == ["latam(dvorak)"]


def test_game_config_defaults_off_for_missing_section(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[layouts]\nenabled = ["latam"]\n')
    cfg = Config.load(path)
    assert cfg.game_enabled is False
    assert cfg.game_layout == "latam"
    assert cfg.game_lock is True and cfg.game_restore is True
    assert cfg.game_process_names == []


def test_missing_file_gives_empty_config(tmp_path):
    cfg = Config.load(tmp_path / "nope.toml")
    assert cfg.enabled_layouts == []
    assert cfg.assignments == {}
    assert cfg.backend == "auto"


def test_save_overwrites_cleanly(tmp_path):
    path = tmp_path / "config.toml"
    Config(enabled_layouts=["latam"]).save(path)
    Config(enabled_layouts=["us"], assignments={"kb": "us"}).save(path)
    assert Config.load(path).enabled_layouts == ["us"]
