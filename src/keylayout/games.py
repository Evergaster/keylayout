"""Detección de juegos en ejecución (Steam, Heroic/umu, Lutris, Epic, procesos).

Lee solo `/proc` (Linux) y devuelve un `GameInfo` cuando encuentra un juego
corriendo, o `None`. Pensado para llamarse cada ~2 s desde keylayoutd.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

PROC_ROOT = Path("/proc")

# Scope que crea steam-launch-wrapper: app-steam-app<appid>-<pid>.scope
_STEAM_SCOPE = re.compile(r"(?:^|/)app-steam-app(\d+)-[^/]*\.scope")

# Variables de entorno que delatan un juego aunque no haya cgroup/ventana.
_MARKER_KEYS = {
    b"SteamAppId",
    b"SteamGameId",
    b"GAMEID",
    b"STORE",
    b"PROTONPATH",
    b"STEAM_COMPAT_DATA_PATH",
    b"WINEPREFIX",
    b"LUTRIS_GAME_ID",
    b"HEROIC_LAUNCHER",
}

# Procesos del cliente de Steam que no son el juego aunque hereden SteamAppId.
_STEAM_CLIENT_COMMS = {
    "steam",
    "steamwebhelper",
    "reaper",
    "steam-runtime",
    "steam-launch-wr",
}

# Nombres (comm o basename del exe) de lanzadores propietarios del árbol.
_LAUNCHER_NAMES = {
    "heroic",
    "lutris",
    "bottles",
    "bottles-cli",
    "faugus-launcher",
    "epicgameslaunch",
    "epicgameslauncher",
    "goggalaxy",
    "gog-galaxy",
}

# Procesos que delatan un juego cuando cuelgan de un lanzador.
_RUNNER_HINTS = {
    "wine",
    "wine64",
    "wine-preloader",
    "wine64-preloader",
    "wineserver",
    "proton",
    "pressure-vessel",
    "umu-run",
    "reaper",
}


@dataclass(frozen=True)
class GameInfo:
    source: str
    game_id: str
    label: str
    pid: int


@dataclass
class _Proc:
    pid: int
    ppid: int
    comm: str
    exe_name: str
    cgroup: str
    markers: dict[str, str]


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _read_environ(path: Path) -> dict[str, str]:
    markers: dict[str, str] = {}
    try:
        raw = path.read_bytes()
    except OSError:
        return markers
    for chunk in raw.split(b"\0"):
        key, sep, value = chunk.partition(b"=")
        if not sep or key not in _MARKER_KEYS:
            continue
        markers[key.decode()] = value.decode("utf-8", errors="replace")
    return markers


def _parse_stat(text: str) -> tuple[str, int] | None:
    # "pid (comm) state ppid ..." — comm puede llevar espacios o paréntesis.
    open_p = text.find("(")
    close_p = text.rfind(")")
    if open_p < 0 or close_p < open_p:
        return None
    comm = text[open_p + 1 : close_p]
    rest = text[close_p + 1 :].split()
    if len(rest) < 2:
        return None
    try:
        ppid = int(rest[1])
    except ValueError:
        return None
    return comm, ppid


def _scan(proc_root: Path, my_uid: int) -> list[_Proc]:
    procs: list[_Proc] = []
    try:
        entries = list(os.scandir(proc_root))
    except OSError:
        return procs
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid_dir = Path(entry.path)
        try:
            if entry.stat(follow_symlinks=False).st_uid != my_uid:
                continue
        except OSError:
            continue
        parsed = _parse_stat(_read_text(pid_dir / "stat"))
        if parsed is None:
            continue
        comm, ppid = parsed
        cmdline = _read_text(pid_dir / "cmdline").replace("\0", " ").strip()
        exe_name = ""
        if cmdline:
            exe_name = os.path.basename(cmdline.split(" ", 1)[0])
        procs.append(
            _Proc(
                pid=int(entry.name),
                ppid=ppid,
                comm=comm,
                exe_name=exe_name,
                cgroup=_read_text(pid_dir / "cgroup").strip(),
                markers=_read_environ(pid_dir / "environ"),
            )
        )
    procs.sort(key=lambda p: p.pid)
    return procs


def _is_launcher(proc: _Proc) -> bool:
    return (
        proc.comm.casefold() in _LAUNCHER_NAMES
        or proc.exe_name.casefold() in _LAUNCHER_NAMES
    )


def _is_runner(proc: _Proc) -> bool:
    names = (proc.comm.casefold(), proc.exe_name.casefold())
    if any(any(hint in name for hint in _RUNNER_HINTS) for name in names if name):
        return True
    return bool(
        proc.markers.get("STEAM_COMPAT_DATA_PATH")
        or proc.markers.get("WINEPREFIX")
        or proc.markers.get("GAMEID")
    )


def _human_store(store: str) -> str:
    cleaned = store.strip()
    if not cleaned:
        return "UMU"
    mapping = {"epic": "Epic", "gog": "GOG", "amazon": "Amazon", "nile": "Nile", "steam": "Steam"}
    return mapping.get(cleaned.casefold(), cleaned)


def _match_process_names(proc: _Proc, wanted: set[str]) -> str | None:
    if not wanted:
        return None
    candidates = {proc.comm.casefold(), proc.exe_name.casefold()}
    for name in proc.exe_name.casefold(), proc.comm.casefold():
        if name.endswith(".exe"):
            candidates.add(name[:-4])
    candidates.discard("")
    hit = candidates & wanted
    if hit:
        return sorted(hit)[0]
    return None


def detect_game(
    process_names: Iterable[str] = (),
    proc_root: Path = PROC_ROOT,
    uid: int | None = None,
) -> GameInfo | None:
    """Devuelve el juego en ejecución (si hay) con la evidencia más directa."""
    procs = _scan(proc_root, os.getuid() if uid is None else uid)
    if not procs:
        return None
    by_pid = {p.pid: p for p in procs}
    wanted = {n.strip().casefold() for n in process_names if n and n.strip()}

    # 1) Scope de Steam (steam-launch-wrapper): máxima prioridad y sin ambigüedad.
    for proc in procs:
        match = _STEAM_SCOPE.search(proc.cgroup)
        if match:
            appid = match.group(1)
            return GameInfo("steam", appid, f"Steam {appid}", proc.pid)

    # 2) Marcadores de entorno: SteamAppId/SteamGameId y umu (Heroic/Lutris: Epic/GOG…).
    for proc in procs:
        markers = proc.markers
        steam_app = markers.get("SteamAppId") or markers.get("SteamGameId") or ""
        if steam_app.isdigit() and steam_app != "0" and proc.comm.casefold() not in _STEAM_CLIENT_COMMS:
            return GameInfo("steam", steam_app, f"Steam {steam_app}", proc.pid)
        game_id = markers.get("GAMEID") or ""
        store = markers.get("STORE") or ""
        if game_id and (store or markers.get("PROTONPATH") or markers.get("STEAM_COMPAT_DATA_PATH")):
            source = (store or "umu").casefold()
            label = f"{_human_store(store)}: {game_id}"
            return GameInfo(source, game_id, label, proc.pid)

    # 3) Nombres de proceso configurados a mano (juegos nativos, puertos, etc.).
    for proc in procs:
        hit = _match_process_names(proc, wanted)
        if hit:
            return GameInfo("process", hit, hit, proc.pid)

    # 4) Juego colgando de un lanzador (Heroic, Lutris, Epic, Bottles…).
    for proc in procs:
        if not _is_runner(proc):
            continue
        current = proc
        for _ in range(24):
            parent = by_pid.get(current.ppid)
            if parent is None or parent.pid == current.pid:
                break
            if parent.pid != proc.pid and _is_launcher(parent):
                name = proc.exe_name or proc.comm
                return GameInfo(
                    parent.exe_name.casefold() or parent.comm.casefold(),
                    name,
                    f"{parent.exe_name or parent.comm}: {name}",
                    proc.pid,
                )
            current = parent

    return None
