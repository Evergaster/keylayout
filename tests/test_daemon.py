from keylayout.config import Config
from keylayout.daemon import KeylayoutDaemon
from keylayout.games import GameInfo

from fakes import FakeBackend


def make_daemon(
    tmp_path,
    *,
    assignments=None,
    enabled=None,
    ignore_modifiers=True,
    game_enabled=False,
    game_layout="latam",
    game_lock=True,
    game_restore=True,
    game_detector=None,
):
    path = tmp_path / "config.toml"
    cfg = Config(
        enabled_layouts=enabled if enabled is not None else ["latam", "us"],
        assignments=assignments or {"KB_A": "latam", "KB_B": "us"},
        ignore_modifiers=ignore_modifiers,
        game_enabled=game_enabled,
        game_layout=game_layout,
        game_lock=game_lock,
        game_restore=game_restore,
    )
    cfg.save(path)
    backend = FakeBackend(cfg.effective_layouts())
    kwargs = {"game_detector": game_detector} if game_detector is not None else {}
    daemon = KeylayoutDaemon(config_file=path, backend=backend, **kwargs)
    daemon.load_config()
    daemon.apply_layouts()
    return daemon, backend, path


def test_typed_key_switches_to_assigned_layout(tmp_path):
    daemon, backend, _ = make_daemon(tmp_path)
    assert backend.ensured == [["latam", "us"]]
    assert daemon.handle_event("KB_B", 1, 30, 1) is True
    assert backend.current_index == 1
    assert backend.switches == ["us"]
    # ya está en us: no vuelve a cambiar
    assert daemon.handle_event("KB_B", 1, 31, 1) is False
    # ahora escribe KB_A
    assert daemon.handle_event("KB_A", 1, 30, 1) is True
    assert backend.current_index == 0


def test_release_repeat_and_modifiers_do_not_switch(tmp_path):
    daemon, backend, _ = make_daemon(tmp_path, assignments={"KB_A": "latam"})
    assert daemon.handle_event("KB_B", 1, 30, 1) is False  # no asignado
    assert daemon.handle_event("KB_A", 1, 30, 0) is False  # release
    assert daemon.handle_event("KB_A", 1, 30, 2) is False  # repeat
    assert daemon.handle_event("KB_A", 4, 30, 1) is False  # EV_MSC, no tecla
    for code in (42, 54, 56, 100):
        assert daemon.handle_event("KB_A", 1, code, 1) is False
    assert backend.switches == []


def test_modifiers_can_trigger_if_disabled(tmp_path):
    daemon, backend, _ = make_daemon(
        tmp_path, assignments={"KB_A": "latam"}, enabled=["latam", "us"], ignore_modifiers=False
    )
    backend.current_index = 1
    assert daemon.handle_event("KB_A", 1, 42, 1) is True
    assert backend.current_index == 0


def test_label_for_bookkeeping_of_enabled_layouts_and_reload(tmp_path):
    daemon, backend, path = make_daemon(tmp_path, enabled=["latam"])
    # asignación nueva con layout aún no cargado: al recargar, el daemon lo aplica
    cfg = daemon.config
    cfg.enabled_layouts = ["latam", "us"]
    cfg.assignments["KB_B"] = "us"
    cfg.save(path)
    daemon.load_config()
    daemon.apply_layouts()
    assert backend.ensured[-1] == ["latam", "us"]
    assert daemon.handle_event("KB_B", 1, 44, 1) is True


def test_empty_enabled_layouts_does_not_touch_backend(tmp_path):
    path = tmp_path / "config.toml"
    Config(enabled_layouts=[]).save(path)
    backend = FakeBackend([])
    daemon = KeylayoutDaemon(config_file=path, backend=backend)
    daemon.load_config()
    daemon.apply_layouts()
    assert backend.ensured == []


def test_switch_error_does_not_crash(tmp_path):
    daemon, backend, _ = make_daemon(tmp_path, assignments={"KB_A": "es"}, enabled=["latam", "us"])
    # aunque la config lo pida, el compositor no tiene 'es' cargado
    backend.layouts = ["latam", "us"]
    assert daemon.handle_event("KB_A", 1, 30, 1) is False
    assert backend.switches == []


def test_variant_assignment_switches(tmp_path):
    daemon, backend, _ = make_daemon(
        tmp_path,
        enabled=["latam(dvorak)", "us"],
        assignments={"KB_A": "latam(dvorak)", "KB_B": "us"},
    )
    assert backend.current_index == 0
    assert daemon.handle_event("KB_B", 1, 30, 1) is True
    assert backend.current_index == 1
    assert daemon.handle_event("KB_A", 1, 30, 1) is True
    assert backend.current_index == 0
    assert backend.switches == ["us", "latam(dvorak)"]


def test_dry_run_does_not_call_backend(tmp_path):
    daemon, backend, _ = make_daemon(tmp_path)
    daemon.dry_run = True
    assert daemon.handle_event("KB_B", 1, 30, 1) is True
    assert backend.switches == []


def test_game_mode_locks_and_restores(tmp_path):
    box = {"game": None}
    daemon, backend, _ = make_daemon(
        tmp_path,
        enabled=["latam(dvorak)", "latam"],
        assignments={"KB_A": "latam(dvorak)", "KB_B": "latam"},
        game_enabled=True,
        game_layout="latam",
        game_lock=True,
        game_restore=True,
        game_detector=lambda names: box["game"],
    )
    assert backend.current_index == 0  # latam(dvorak)

    daemon.update_game_state(now=100.0, force=True)
    assert daemon.game_active is None

    box["game"] = GameInfo("steam", "550", "Steam 550", 4242)
    daemon.update_game_state(now=101.0, force=True)
    assert daemon.game_active is not None
    assert backend.current_index == 1  # latam (layout de juego)
    assert "latam" in backend.switches

    # Teclear en cualquier teclado no cambia nada mientras está bloqueado.
    assert daemon.handle_event("KB_A", 1, 30, 1) is False
    assert daemon.handle_event("KB_B", 1, 30, 1) is False
    assert backend.current_index == 1

    # Si se cambia a mano (Alt+Shift), el lock lo reimpone.
    backend.current_index = 0
    daemon.update_game_state(now=102.0, force=True)
    assert backend.current_index == 1

    # El juego desaparece: hay gracia antes de restaurar.
    box["game"] = None
    daemon.update_game_state(now=103.0, force=True)
    assert daemon.game_active is not None
    assert backend.current_index == 1

    daemon.update_game_state(now=107.0, force=True)
    assert daemon.game_active is None
    assert backend.current_index == 0  # restaurado latam(dvorak)


def test_game_mode_disabled_does_nothing(tmp_path):
    daemon, backend, _ = make_daemon(
        tmp_path,
        assignments={"KB_A": "latam", "KB_B": "us"},
        game_enabled=False,
        game_detector=lambda names: GameInfo("steam", "550", "Steam 550", 1),
    )
    daemon.update_game_state(now=100.0, force=True)
    assert daemon.game_active is None
    assert backend.current_index == 0
    assert daemon.handle_event("KB_B", 1, 30, 1) is True
    assert backend.current_index == 1


def test_game_mode_without_lock_allows_keyboard_switch(tmp_path):
    box = {"game": None}
    daemon, backend, _ = make_daemon(
        tmp_path,
        enabled=["latam(dvorak)", "latam"],
        assignments={"KB_A": "latam(dvorak)", "KB_B": "latam"},
        game_enabled=True,
        game_layout="latam",
        game_lock=False,
        game_restore=False,
        game_detector=lambda names: box["game"],
    )
    box["game"] = GameInfo("steam", "550", "Steam 550", 1)
    daemon.update_game_state(now=100.0, force=True)
    assert daemon.game_active is not None
    assert backend.current_index == 1
    # sin lock, el teclado KB_A puede cambiarlo
    assert daemon.handle_event("KB_A", 1, 30, 1) is True
    assert backend.current_index == 0
    # al cerrar sin restore se queda como esté
    box["game"] = None
    daemon.update_game_state(now=110.0, force=True)
    assert daemon.game_active is None
    assert backend.current_index == 0


def test_game_layout_added_to_backend_even_if_not_enabled(tmp_path):
    daemon, backend, _ = make_daemon(
        tmp_path,
        enabled=["latam(dvorak)"],
        assignments={"KB_A": "latam(dvorak)"},
        game_enabled=True,
        game_layout="latam",
        game_detector=lambda names: GameInfo("steam", "550", "Steam 550", 1),
    )
    assert backend.layouts == ["latam(dvorak)", "latam"]
    daemon.update_game_state(now=100.0, force=True)
    assert daemon.game_active is not None
    assert backend.current_index == 1
