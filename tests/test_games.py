from pathlib import Path

from keylayout.games import GameInfo, detect_game


def add_proc(
    root: Path,
    pid: int,
    comm: str,
    *,
    ppid: int = 1,
    cmdline: str | None = None,
    cgroup: str = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/test.scope",
    environ: dict[str, str] | None = None,
) -> None:
    d = root / str(pid)
    d.mkdir(parents=True, exist_ok=True)
    (d / "stat").write_text(f"{pid} ({comm}) S {ppid} 1 1 1 0 -1 0\n")
    (d / "cmdline").write_bytes(((cmdline or comm).replace(" ", "\0") + "\0").encode())
    (d / "cgroup").write_text(cgroup + "\n")
    env = b"".join(f"{k}={v}\0".encode() for k, v in (environ or {}).items())
    (d / "environ").write_bytes(env)


def test_no_game_returns_none(tmp_path):
    add_proc(tmp_path, 10, "bash", cmdline="/usr/bin/bash")
    add_proc(tmp_path, 11, "WebKitWebProcess", ppid=10, cmdline="/usr/lib/webkit")
    assert detect_game(proc_root=tmp_path) is None


def test_steam_cgroup_scope(tmp_path):
    add_proc(
        tmp_path,
        42,
        "reaper",
        cgroup="0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-steam-app550-4242.scope",
    )
    game = detect_game(proc_root=tmp_path)
    assert isinstance(game, GameInfo)
    assert (game.source, game.game_id, game.pid) == ("steam", "550", 42)
    assert game.label == "Steam 550"


def test_steam_env_marker(tmp_path):
    add_proc(tmp_path, 50, "hl2_linux", environ={"SteamAppId": "550", "SteamGameId": "550"})
    game = detect_game(proc_root=tmp_path)
    assert game is not None and game.source == "steam" and game.game_id == "550"


def test_steam_client_helpers_not_detected(tmp_path):
    add_proc(tmp_path, 60, "steamwebhelper", environ={"SteamGameId": "884231389"})
    assert detect_game(proc_root=tmp_path) is None


def test_umu_env_marker_for_epic_gog(tmp_path):
    add_proc(
        tmp_path,
        70,
        "wine64-preloader",
        environ={"GAMEID": "umu-1234", "STORE": "gog", "PROTONPATH": "/opt/proton"},
    )
    game = detect_game(proc_root=tmp_path)
    assert game is not None
    assert (game.source, game.game_id) == ("gog", "umu-1234")
    assert game.label == "GOG: umu-1234"


def test_configured_process_names(tmp_path):
    add_proc(tmp_path, 80, "factorio", cmdline="/opt/factorio/bin/x64/factorio")
    assert detect_game(proc_root=tmp_path) is None
    game = detect_game(["Factorio"], proc_root=tmp_path)
    assert game is not None and game.source == "process" and game.game_id == "factorio"


def test_launcher_descendant_wine(tmp_path):
    add_proc(tmp_path, 100, "EpicGamesLaunch", cmdline="/opt/EpicGamesLauncher")
    add_proc(tmp_path, 101, "WebKitWebProcess", ppid=100, cmdline="/usr/lib/webkit")
    add_proc(tmp_path, 102, "wine64-preloader", ppid=100, environ={"WINEPREFIX": "/home/x/.wine"})
    game = detect_game(proc_root=tmp_path)
    assert game is not None
    assert game.source == "epicgameslauncher"
    assert game.pid == 102
    assert "wine64-preloader" in game.label


def test_launcher_helpers_not_detected(tmp_path):
    add_proc(tmp_path, 100, "EpicGamesLaunch", cmdline="/opt/EpicGamesLauncher")
    add_proc(tmp_path, 101, "WebKitWebProcess", ppid=100, cmdline="/usr/lib/webkit")
    add_proc(tmp_path, 102, "python3", ppid=100, cmdline="/usr/bin/python3 helper.py")
    assert detect_game(proc_root=tmp_path) is None
