import json
import textwrap

import pytest

from keylayout.backends import BackendError, UmbrielBackend
from keylayout.backends import umbriel as umbriel_mod

FAKE_UMBRIEL = textwrap.dedent(
    """\
    #!{python}
    import json, os, sys
    state_path = os.environ["FAKE_UMBRIEL_STATE"]
    base_desc = {{"latam": "Spanish (Latin American)", "us": "English (US)", "es": "Spanish"}}
    var_desc = {{
        ("latam", "dvorak"): "Spanish (Latin American, Dvorak)",
        ("us", "dvorak"): "English (Dvorak)",
        ("es", "dvorak"): "Spanish (Dvorak)",
    }}
    args = sys.argv[1:]
    log = os.environ.get("FAKE_UMBRIEL_LOG")
    if log:
        with open(log, "a") as fh:
            fh.write(" ".join(args) + "\\n")
    state = json.load(open(state_path))
    if "layouts" not in state:
        state = {{"layouts": ["latam"], "variants": [""], "current_index": 0}}
    def names():
        out = []
        for i, code in enumerate(state["layouts"]):
            variant = state["variants"][i] if i < len(state["variants"]) else ""
            key = (code, variant)
            out.append(var_desc.get(key, base_desc.get(code, code)) if variant else base_desc.get(code, code))
        return out
    if args[:1] == ["keyboard-layouts"]:
        print(json.dumps({{"current_index": state["current_index"], "names": names()}}))
    elif args[:3] == ["config", "set", "input.keyboard.layout"]:
        value = args[3].strip('"')
        state["layouts"] = value.split(",") if value else []
        old = state.get("variants", [])
        state["variants"] = [old[i] if i < len(old) else "" for i in range(len(state["layouts"]))]
        state["current_index"] = 0
        json.dump(state, open(state_path, "w"))
    elif args[:3] == ["config", "set", "input.keyboard.variant"]:
        value = args[3].strip('"')
        state["variants"] = value.split(",") if value else [""]
        json.dump(state, open(state_path, "w"))
    elif args[:3] == ["config", "unset", "input.keyboard.layout"]:
        state = {{"layouts": ["latam"], "variants": [""], "current_index": 0}}
        json.dump(state, open(state_path, "w"))
    elif args[:3] == ["config", "unset", "input.keyboard.variant"]:
        state["variants"] = [""] * len(state["layouts"])
        json.dump(state, open(state_path, "w"))
    elif args[:2] == ["msg", "keyboard-layout-next"]:
        state["current_index"] = (state["current_index"] + 1) % len(names())
        json.dump(state, open(state_path, "w"))
    else:
        print("unknown", file=sys.stderr)
        sys.exit(1)
    """
)


@pytest.fixture
def fake_umbriel(tmp_path, monkeypatch):
    script = tmp_path / "umbriel"
    script.write_text(FAKE_UMBRIEL.format(python="/usr/bin/env python3"))
    script.chmod(0o755)
    state_path = tmp_path / "state.json"
    state_path.write_text(json.dumps({"layouts": ["latam"], "variants": [""], "current_index": 0}))
    monkeypatch.setenv("FAKE_UMBRIEL_STATE", str(state_path))
    monkeypatch.setenv("FAKE_UMBRIEL_LOG", str(tmp_path / "calls.log"))
    monkeypatch.delenv("UMBRIEL_SOCKET", raising=False)
    # que _env no le meta un socket real de la sesión
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    return {"binary": str(script), "state": state_path, "log": tmp_path / "calls.log"}


def test_ensure_layouts_and_switch_cycles(fake_umbriel):
    backend = UmbrielBackend(binary=fake_umbriel["binary"])
    assert backend.available()
    backend.ensure_layouts(["latam", "us", "es"])
    assert backend.state().names == ["Spanish (Latin American)", "English (US)", "Spanish"]

    # índice 0 -> es (índice 2): dos llamadas a keyboard-layout-next
    assert backend.switch_to("es") is True
    assert backend.state().current_index == 2
    # ya está en es: no llama nada
    assert backend.switch_to("es") is False
    # es (2) -> us (1): wrap de 3 elementos -> 2 pasos (2->0->1)
    assert backend.switch_to("us") is True
    assert backend.state().current_index == 1
    # us (1) -> latam (0): 2 pasos por wrap (1->2->0)
    assert backend.switch_to("latam") is True
    assert backend.state().current_index == 0

    calls = fake_umbriel["log"].read_text().splitlines()
    assert calls.count("msg keyboard-layout-next") == 6
    assert 'config set input.keyboard.layout "latam,us,es"' in calls
    assert 'config set input.keyboard.variant ",,"' in calls


def test_ensure_layouts_with_variants(fake_umbriel):
    backend = UmbrielBackend(binary=fake_umbriel["binary"])
    backend.ensure_layouts(["latam(dvorak)", "es"])
    assert backend.state().names == ["Spanish (Latin American, Dvorak)", "Spanish"]
    calls = fake_umbriel["log"].read_text().splitlines()
    assert 'config set input.keyboard.layout "latam,es"' in calls
    assert 'config set input.keyboard.variant "dvorak,"' in calls
    assert backend.switch_to("es") is True
    assert backend.state().current_index == 1
    assert backend.switch_to("latam(dvorak)") is True
    assert backend.state().current_index == 0


def test_ensure_layouts_rejects_invalid_pseudo_layout(fake_umbriel):
    backend = UmbrielBackend(binary=fake_umbriel["binary"])
    with pytest.raises(BackendError, match="desconocida"):
        backend.ensure_layouts(["custom"])


def test_switch_to_unloaded_layout_raises(fake_umbriel):
    backend = UmbrielBackend(binary=fake_umbriel["binary"])
    with pytest.raises(BackendError, match="no está cargada"):
        backend.switch_to("es")


def test_bad_script_detects_wrong_result(fake_umbriel, monkeypatch):
    backend = UmbrielBackend(binary=fake_umbriel["binary"])
    # un binario que dice OK pero no carga lo pedido
    bad_script = fake_umbriel["binary"] + "-bad"
    with open(bad_script, "w") as fh:
        fh.write("#!/bin/sh\n[ \"$1\" = keyboard-layouts ] && echo '{\"current_index\":0,\"names\":[]}' ; exit 0\n")
    import os

    os.chmod(bad_script, 0o755)
    bad = UmbrielBackend(binary=bad_script)
    with pytest.raises(BackendError, match="umbriel cargó"):
        bad.ensure_layouts(["latam"])


def test_release_unsets_layout_and_variant(fake_umbriel):
    backend = UmbrielBackend(binary=fake_umbriel["binary"])
    backend.ensure_layouts(["latam(dvorak)", "us"])
    backend.release()
    assert backend.state().names == ["Spanish (Latin American)"]
    calls = fake_umbriel["log"].read_text().splitlines()
    assert calls.count("config unset input.keyboard.layout") >= 1
    assert calls.count("config unset input.keyboard.variant") >= 1


def test_env_socket_fallback(fake_umbriel, tmp_path, monkeypatch):
    (tmp_path / "umbriel-wayland-7.sock").write_text("")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-7")
    backend = UmbrielBackend(binary=fake_umbriel["binary"])
    env = backend._env()
    assert env["UMBRIEL_SOCKET"] == str(tmp_path / "umbriel-wayland-7.sock")
