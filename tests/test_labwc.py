import os
import signal

import pytest

from keylayout.backends import BackendError, LabwcBackend, detect_backend, looks_like_labwc
from keylayout.backends import labwc as labwc_mod
from keylayout import xkb

BASE_ENV = """# ~/.config/labwc/environment
XKB_DEFAULT_LAYOUT=latam,latam
XKB_DEFAULT_VARIANT=,dvorak
XKB_DEFAULT_MODEL=pc105
XCURSOR_THEME=bibata-cursor-gruvbox
"""


@pytest.fixture
def bench(tmp_path, monkeypatch):
    cfg = tmp_path / "labwc"
    cfg.mkdir()
    (cfg / "environment").write_text(BASE_ENV)
    sent = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append((pid, sig)))
    monkeypatch.delenv("LABWC_PID", raising=False)
    backend = LabwcBackend(config_dir=cfg, pid=4242)
    return {"cfg": cfg, "backend": backend, "sent": sent}


def test_available_and_initial_state(bench):
    backend = bench["backend"]
    assert backend.available()
    state = backend.state()
    assert state.names == [xkb.description("latam")]
    assert state.current_index == 0
    assert state.current_name == "Spanish (Latin American)"


def test_switch_writes_override_and_signals_without_touching_user_file(bench):
    backend = bench["backend"]
    assert backend.switch_to("latam(dvorak)") is True
    override = bench["cfg"] / "environment.d" / "90-keylayout.env"
    text = override.read_text()
    assert "XKB_DEFAULT_LAYOUT=latam\n" in text
    assert "XKB_DEFAULT_VARIANT=dvorak\n" in text
    assert bench["sent"] == [(4242, signal.SIGHUP)]
    assert (bench["cfg"] / "environment").read_text() == BASE_ENV  # intacto
    assert backend.state().current_name == xkb.description("latam(dvorak)")

    # ya está en esa distribución: no reescribe ni vuelve a señalar
    assert backend.switch_to("latam(dvorak)") is False
    assert bench["sent"] == [(4242, signal.SIGHUP)]

    # cambiar a otra base sin variante limpia el variant
    assert backend.switch_to("es") is True
    text = override.read_text()
    assert "XKB_DEFAULT_LAYOUT=es\n" in text
    assert "XKB_DEFAULT_VARIANT=\n" in text
    assert bench["sent"][-1] == (4242, signal.SIGHUP)


def test_switch_rejects_unknown_layout(bench):
    backend = bench["backend"]
    with pytest.raises(BackendError, match="desconocida"):
        backend.switch_to("custom")
    assert not (bench["cfg"] / "environment.d").exists()
    assert bench["sent"] == []


def test_ensure_layouts_keeps_current_if_listed(bench):
    backend = bench["backend"]
    backend.ensure_layouts(["latam", "latam(dvorak)"])
    assert not (bench["cfg"] / "environment.d" / "90-keylayout.env").exists()
    assert bench["sent"] == []


def test_ensure_layouts_switches_first_when_current_not_listed(bench):
    backend = bench["backend"]
    backend.ensure_layouts(["us", "es"])
    assert backend.state().current_name == xkb.description("us")
    assert bench["sent"] == [(4242, signal.SIGHUP)]


def test_ensure_layouts_rejects_empty_and_invalid(bench):
    backend = bench["backend"]
    with pytest.raises(BackendError, match="vacía"):
        backend.ensure_layouts([])
    with pytest.raises(BackendError, match="desconocida"):
        backend.ensure_layouts(["custom"])


def test_release_removes_override_when_base_defines_variant(bench):
    backend = bench["backend"]
    backend.switch_to("us")
    override = bench["cfg"] / "environment.d" / "90-keylayout.env"
    assert override.exists()
    backend.release()
    assert not override.exists()
    assert backend.state().current_name == xkb.description("latam")
    assert bench["sent"][-1] == (4242, signal.SIGHUP)
    # idempotente
    n = len(bench["sent"])
    backend.release()
    assert len(bench["sent"]) == n


def test_release_clears_variant_when_base_has_none(tmp_path, monkeypatch):
    cfg = tmp_path / "labwc"
    cfg.mkdir()
    (cfg / "environment").write_text("XKB_DEFAULT_LAYOUT=latam\n")
    monkeypatch.setattr(os, "kill", lambda pid, sig: None)
    backend = LabwcBackend(config_dir=cfg, pid=1)
    backend.switch_to("latam(dvorak)")
    backend.release()
    text = (cfg / "environment.d" / "90-keylayout.env").read_text()
    assert "XKB_DEFAULT_LAYOUT=latam\n" in text
    assert "XKB_DEFAULT_VARIANT=\n" in text
    assert backend.state().current_name == xkb.description("latam")


def test_defaults_when_no_environment_file(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "kill", lambda pid, sig: None)
    backend = LabwcBackend(config_dir=tmp_path / "vacio", pid=1)
    assert backend.state().names == [xkb.description("us")]


def test_other_env_files_in_environment_d_are_respected(tmp_path, monkeypatch):
    cfg = tmp_path / "labwc"
    (cfg / "environment.d").mkdir(parents=True)
    (cfg / "environment").write_text("XKB_DEFAULT_LAYOUT=us\n")
    (cfg / "environment.d" / "50-usuario.env").write_text("XKB_DEFAULT_LAYOUT=latam\n")
    monkeypatch.setattr(os, "kill", lambda pid, sig: None)
    backend = LabwcBackend(config_dir=cfg, pid=1)
    assert backend.state().names == [xkb.description("latam")]


def test_no_labwc_process_is_unavailable_and_does_not_write(tmp_path, monkeypatch):
    cfg = tmp_path / "labwc"
    cfg.mkdir()
    (cfg / "environment").write_text(BASE_ENV)
    monkeypatch.delenv("LABWC_PID", raising=False)
    monkeypatch.setattr(labwc_mod, "find_labwc_pid", lambda: None)
    sent = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append((pid, sig)))
    backend = LabwcBackend(config_dir=cfg)
    assert backend.available() is False
    with pytest.raises(BackendError, match="labwc"):
        backend.switch_to("us")
    assert not (cfg / "environment.d").exists()
    assert sent == []


def test_labwc_pid_env_is_used_when_process_matches(monkeypatch):
    monkeypatch.setenv("LABWC_PID", str(os.getpid()))
    monkeypatch.setattr(labwc_mod, "_comm", lambda pid: "labwc")
    assert labwc_mod.find_labwc_pid() == os.getpid()
    # si el pid no es labwc (reciclado) se ignora y se busca por /proc
    monkeypatch.setattr(labwc_mod, "_comm", lambda pid: "otra-cosa")
    assert labwc_mod.find_labwc_pid() is None


def test_detection_by_desktop_and_by_process(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_CURRENT_DESKTOP", raising=False)
    monkeypatch.delenv("XDG_SESSION_DESKTOP", raising=False)
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    monkeypatch.delenv("UMBRIEL_SOCKET", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(labwc_mod, "find_labwc_pid", lambda: None)
    assert looks_like_labwc() is False
    with pytest.raises(BackendError, match="no se detectó"):
        detect_backend("auto")

    # keylayoutd bajo systemd no hereda XDG_CURRENT_DESKTOP: basta el proceso
    monkeypatch.setattr(labwc_mod, "find_labwc_pid", lambda: 777)
    assert looks_like_labwc() is True
    assert isinstance(detect_backend("auto"), LabwcBackend)

    # con el nombre del escritorio en el entorno del cliente
    monkeypatch.setattr(labwc_mod, "find_labwc_pid", lambda: None)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "labwc:wlroots")
    assert looks_like_labwc() is True
    assert detect_backend("labwc").name == "labwc"
