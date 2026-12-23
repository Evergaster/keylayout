"""keylayoutd: daemon que cambia la distribución según el teclado que escribe."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from pathlib import Path
from typing import Callable

from . import __version__, xkb
from .backends import Backend, BackendError, detect_backend
from .config import Config, config_path
from .devices import (
    EV_KEY,
    MODIFIER_KEYCODES,
    EventReader,
    Keyboard,
    enumerate_keyboards,
)
from .games import GameInfo, detect_game

log = logging.getLogger("keylayoutd")

#: Cada cuánto se reintenta el compositor si aún no está listo / se cayó.
BACKEND_RETRY_S = 2.0
#: Cada cuánto se revisan dispositivos nuevos o desconectados.
DEVICE_RESCAN_S = 1.5
#: No repetir el mismo error de cambio más de una vez cada N segundos.
ERROR_LOG_EVERY_S = 10.0
#: Modo juego: cada cuánto se busca un juego, gracia al cerrar y re-verificación del lock.
GAME_SCAN_S = 2.0
GAME_EXIT_GRACE_S = 4.0
GAME_LOCK_CHECK_S = 1.0


class KeylayoutDaemon:
    def __init__(
        self,
        config_file: Path | None = None,
        backend: Backend | None = None,
        *,
        dry_run: bool = False,
        backend_factory: Callable[[str], Backend] = detect_backend,
        game_detector: Callable[[list[str]], GameInfo | None] = detect_game,
    ) -> None:
        self.config_path = config_file or config_path()
        self._backend_factory = backend_factory
        self._game_detector = game_detector
        self.backend: Backend | None = backend
        self._backend_name: str | None = None
        self._backend_ready = bool(backend) and backend.available() if backend else False
        self._next_backend_retry = 0.0
        self._next_ensure_retry = 0.0
        self._applied_layouts: list[str] | None = None
        self.dry_run = dry_run

        self.game_active: GameInfo | None = None
        self._game_last_seen = 0.0
        self._next_game_scan = 0.0
        self._next_game_lock_check = 0.0
        self._game_prev_layout: str | None = None

        self.config = Config()
        self._config_mtime: float | None = None
        self.keyboards: list[Keyboard] = []
        self.reader = EventReader()

        self._stop = False
        self._reload_requested = False
        self._last_error_log: dict[str, float] = {}

    # -- config ----------------------------------------------------------
    def _mtime(self) -> float | None:
        try:
            return self.config_path.stat().st_mtime
        except OSError:
            return None

    def load_config(self) -> Config:
        self.config = Config.load(self.config_path)
        self._config_mtime = self._mtime()
        return self.config

    # -- backend ---------------------------------------------------------
    def _set_backend(self) -> None:
        name = self.config.backend
        if self.backend is not None and self._backend_name == name:
            return
        if name != "auto" and self.backend is not None and self.backend.name == name:
            self._backend_name = name
            return
        try:
            self.backend = self._backend_factory(name)
            self._backend_name = name
            self._backend_ready = False
            self._applied_layouts = None
            log.info("backend seleccionado: %s", self.backend.name)
        except BackendError as exc:
            self._log_error_once(f"backend:{name}", str(exc))

    def _connect_backend(self) -> None:
        if self.backend is None:
            self._set_backend()
        if self.backend is None:
            return
        if self._backend_ready:
            return
        try:
            if self.backend.available():
                self._backend_ready = True
                self._next_backend_retry = 0.0
                log.info("conectado al backend %s", self.backend.name)
        except BackendError as exc:
            self._log_error_once("connect", str(exc))

    def apply_layouts(self, *, force: bool = False) -> None:
        wanted = self.config.effective_layouts()
        if not wanted or self.dry_run:
            return
        if not self._backend_ready or self.backend is None:
            return
        if not force and self._applied_layouts == wanted:
            return
        now = time.monotonic()
        if not force and now < self._next_ensure_retry:
            return
        try:
            self.backend.ensure_layouts(wanted)
            self._applied_layouts = wanted
            self._next_ensure_retry = 0.0
            log.info("distribuciones cargadas en el compositor: %s", ", ".join(wanted))
        except BackendError as exc:
            self._log_error_once("ensure", str(exc))
            self._next_ensure_retry = now + 5.0
            if not self.backend.available():
                self._backend_ready = False
                self._next_backend_retry = time.monotonic() + BACKEND_RETRY_S

    # -- events ----------------------------------------------------------
    def _log_error_once(self, key: str, message: str) -> None:
        now = time.monotonic()
        last = self._last_error_log.get(key, 0.0)
        if now - last >= ERROR_LOG_EVERY_S:
            self._last_error_log[key] = now
            log.warning("%s", message)

    def handle_event(self, device_name: str, ev_type: int, code: int, value: int) -> bool:
        """Procesa un evento evdev. Devuelve True si provocó un cambio de layout."""
        if ev_type != EV_KEY or value != 1:  # solo pulsaciones iniciales
            return False
        if self.config.ignore_modifiers and code in MODIFIER_KEYCODES:
            return False
        if self.config.game_enabled and self.game_active is not None and self.config.game_lock:
            return False
        layout = self.config.assignments.get(device_name)
        if not layout:
            return False
        if self.dry_run:
            log.info("[dry-run] %s escribe → cambiaría a %s", device_name, layout)
            return True
        if self.backend is None or not self._backend_ready:
            return False
        try:
            changed = self.backend.switch_to(layout)
        except BackendError as exc:
            self._log_error_once(f"switch:{device_name}:{layout}", str(exc))
            try:
                if not self.backend.available():
                    self._backend_ready = False
                    self._next_backend_retry = time.monotonic() + BACKEND_RETRY_S
            except BackendError:
                self._backend_ready = False
            return False
        if changed:
            log.info("distribución → %s (teclado: %s)", layout, device_name)
        return changed

    # -- modo juego ------------------------------------------------------
    def _current_layout_spec(self) -> str | None:
        if self.backend is None or not self._backend_ready:
            return None
        try:
            state = self.backend.state()
        except BackendError:
            return None
        name = state.current_name
        if name is None:
            return None
        return xkb.code_for_name(name) or name

    def _start_game(self, game: GameInfo, now: float) -> None:
        self.game_active = game
        self._game_last_seen = now
        self._game_prev_layout = self._current_layout_spec()
        log.info(
            "juego detectado: %s (%s) → manteniendo %s",
            game.label,
            game.source,
            self.config.game_layout,
        )
        if self.dry_run:
            return
        # El layout de juego debe estar cargado en el compositor.
        self.apply_layouts()
        if self.backend is None or not self._backend_ready:
            return
        try:
            if self.backend.switch_to(self.config.game_layout):
                log.info("layout de juego aplicado: %s", self.config.game_layout)
        except BackendError as exc:
            self._log_error_once("game-start", str(exc))
        self._next_game_lock_check = now + GAME_LOCK_CHECK_S

    def _end_game(self, now: float, restore: bool) -> None:
        game = self.game_active
        prev = self._game_prev_layout
        self.game_active = None
        self._game_prev_layout = None
        self._next_game_lock_check = 0.0
        if game is not None:
            log.info("juego cerrado: %s", game.label)
        if restore and prev and not self.dry_run and self.backend is not None and self._backend_ready:
            try:
                if self.backend.switch_to(prev):
                    log.info("layout restaurado: %s", prev)
            except BackendError as exc:
                self._log_error_once("game-restore", str(exc))

    def _enforce_game_layout(self) -> None:
        if self.dry_run or self.backend is None or not self._backend_ready:
            return
        try:
            state = self.backend.state()
            if state.current_name == xkb.description(self.config.game_layout):
                return
            if self.backend.switch_to(self.config.game_layout):
                log.info("layout de juego reimpuesto: %s", self.config.game_layout)
        except BackendError as exc:
            self._log_error_once("game-lock", str(exc))

    def update_game_state(self, now: float | None = None, *, force: bool = False) -> None:
        """Detecta juegos y aplica/restaura el layout de juego."""
        now = time.monotonic() if now is None else now
        if not self.config.game_enabled:
            if self.game_active is not None:
                self._end_game(now, self.config.game_restore)
            return
        if force or now >= self._next_game_scan:
            self._next_game_scan = now + GAME_SCAN_S
            game: GameInfo | None = None
            try:
                game = self._game_detector(self.config.game_process_names)
            except Exception as exc:  # no tumbar el daemon por /proc
                self._log_error_once("game-detect", f"error detectando juego: {exc}")
            if game is not None:
                self._game_last_seen = now
                if self.game_active is None:
                    self._start_game(game, now)
                elif (game.source, game.game_id) != (
                    self.game_active.source,
                    self.game_active.game_id,
                ):
                    log.info("juego cambió: %s → %s", self.game_active.label, game.label)
                    self.game_active = game
            elif self.game_active is not None and (now - self._game_last_seen) >= GAME_EXIT_GRACE_S:
                self._end_game(now, self.config.game_restore)
        if self.game_active is not None and self.config.game_enabled and self.config.game_lock:
            if force or now >= self._next_game_lock_check:
                self._next_game_lock_check = now + GAME_LOCK_CHECK_S
                self._enforce_game_layout()

    # -- devices ----------------------------------------------------------
    def rescan_devices(self) -> list[Keyboard]:
        keyboards = enumerate_keyboards()
        old = {k.name: k.event_paths for k in self.keyboards}
        new = {k.name: k.event_paths for k in keyboards}
        if old != new:
            added = sorted(set(new) - set(old))
            removed = sorted(set(old) - set(new))
            if added:
                log.info("teclados nuevos: %s", ", ".join(added))
            if removed:
                log.info("teclados desconectados: %s", ", ".join(removed))
        self.keyboards = keyboards
        self.reader.sync(keyboards)
        return keyboards

    # -- loop ------------------------------------------------------------
    def request_stop(self) -> None:
        self._stop = True

    def request_reload(self) -> None:
        self._reload_requested = True

    def run(self) -> None:
        self.load_config()
        self._config_mtime = self._mtime()
        log.info("keylayoutd %s iniciado (config: %s)", __version__, self.config_path)
        self.rescan_devices()
        last_scan = time.monotonic()
        try:
            while not self._stop:
                if self._reload_requested or self._mtime() != self._config_mtime:
                    self._reload_requested = False
                    try:
                        self.load_config()
                        log.info("configuración recargada")
                        # si cambió el nombre del backend, que _set_backend lo note
                        if self.config.backend not in ("auto", self._backend_name):
                            self._set_backend()
                    except Exception as exc:  # archivo a medio escribir, etc.
                        self._log_error_once("config", f"no se pudo leer la config: {exc}")

                now = time.monotonic()
                if not self.dry_run and not self._backend_ready and now >= self._next_backend_retry:
                    self._next_backend_retry = now + BACKEND_RETRY_S
                    self._connect_backend()
                if self._backend_ready and not self.dry_run:
                    self.apply_layouts()
                self.update_game_state()

                for name, ev_type, code, value in self.reader.read_ready(timeout=0.5):
                    self.handle_event(name, ev_type, code, value)

                now = time.monotonic()
                if now - last_scan >= DEVICE_RESCAN_S:
                    last_scan = now
                    self.rescan_devices()
        finally:
            self.reader.close()
            if self.backend is not None and not self.dry_run:
                try:
                    self.backend.release()
                except Exception:
                    pass
            log.info("keylayoutd detenido")


def _print_devices() -> int:
    keyboards = enumerate_keyboards()
    if not keyboards:
        print("No se encontraron teclados físicos legibles (/dev/input/event*).")
        print("Verifica que tu usuario esté en el grupo 'input'.")
        return 1
    for kb in keyboards:
        extra = f" [{kb.vendor}:{kb.product}]" if kb.vendor or kb.product else ""
        print(f"- {kb.name}{extra}")
        for path in kb.event_paths:
            print(f"    {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keylayoutd",
        description="Daemon: cambia la distribución del teclado según cuál esté escribiendo.",
    )
    parser.add_argument("--config", type=Path, help="ruta alternativa de config.toml")
    parser.add_argument("--dry-run", action="store_true", help="no toca el compositor; solo registra")
    parser.add_argument("--print-devices", action="store_true", help="lista teclados detectados y sale")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stderr,
    )
    if args.print_devices:
        return _print_devices()

    if args.config:
        os.environ["KEYLAYOUT_CONFIG"] = str(args.config)

    daemon = KeylayoutDaemon(config_file=args.config, dry_run=args.dry_run)

    def _on_term(signum, frame):
        daemon.request_stop()

    def _on_hup(signum, frame):
        daemon.request_reload()

    signal.signal(signal.SIGTERM, _on_term)
    signal.signal(signal.SIGINT, _on_term)
    signal.signal(signal.SIGHUP, _on_hup)

    daemon.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
