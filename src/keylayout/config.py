"""Configuración de keylayout (~/.config/keylayout/config.toml)."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomllib
import tomli_w

APP_NAME = "keylayout"


def config_path() -> Path:
    """Ruta del archivo de configuración (KEYLAYOUT_CONFIG la sobreescribe)."""
    override = os.environ.get("KEYLAYOUT_CONFIG")
    if override:
        return Path(override).expanduser()
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / APP_NAME / "config.toml"


@dataclass
class Config:
    #: Distribuciones que se cargan en el compositor, en orden (códigos XKB: latam, us, es…).
    enabled_layouts: list[str] = field(default_factory=list)
    #: Nombre exacto del teclado (evdev) -> código XKB de su distribución.
    assignments: dict[str, str] = field(default_factory=dict)
    #: Backend del compositor: "auto" o el nombre de uno (p. ej. "umbriel").
    backend: str = "auto"
    #: Si solo se pulsan teclas modificadoras (Alt+Shift del atajo manual), no cambiar.
    ignore_modifiers: bool = True
    #: Modo juego: mantiene `game_layout` mientras se detecta un juego.
    game_enabled: bool = False
    game_layout: str = "latam"
    game_lock: bool = True
    game_restore: bool = True
    game_process_names: list[str] = field(default_factory=list)

    def normalize(self) -> "Config":
        """Deja la config coherente: sin duplicados, specs válidas y sin huérfanas."""
        from . import xkb

        seen: list[str] = []
        for code in self.enabled_layouts:
            spec = xkb.normalize_spec(code)
            if spec and xkb.is_valid_spec(spec) and spec not in seen:
                seen.append(spec)
        cleaned: dict[str, str] = {}
        for name, code in self.assignments.items():
            spec = xkb.normalize_spec(code)
            if not spec or not xkb.is_valid_spec(spec):
                continue
            if spec not in seen:
                seen.append(spec)
            cleaned[name] = spec
        self.enabled_layouts = seen
        self.assignments = cleaned
        game_layout = xkb.normalize_spec(self.game_layout)
        self.game_layout = game_layout if game_layout and xkb.is_valid_spec(game_layout) else "latam"
        process_names: list[str] = []
        for name in self.game_process_names:
            name = name.strip()
            if name and name not in process_names:
                process_names.append(name)
        self.game_process_names = process_names
        return self

    def effective_layouts(self) -> list[str]:
        """Layouts que deben estar cargados: enabled + el de juego si aplica."""
        from . import xkb

        layouts = list(self.enabled_layouts)
        if self.game_enabled:
            game_layout = xkb.normalize_spec(self.game_layout)
            if game_layout and xkb.is_valid_spec(game_layout) and game_layout not in layouts:
                layouts.append(game_layout)
        return layouts

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = path or config_path()
        if not path.exists():
            return cls().normalize()
        with path.open("rb") as fh:
            data: dict[str, Any] = tomllib.load(fh)
        backend_section = data.get("backend", {})
        layouts_section = data.get("layouts", {})
        daemon_section = data.get("daemon", {})
        keyboards = data.get("keyboards", {})
        game_section = data.get("game", {})
        return cls(
            enabled_layouts=list(layouts_section.get("enabled", [])),
            assignments={str(k): str(v) for k, v in keyboards.items()},
            backend=str(backend_section.get("active", "auto")),
            ignore_modifiers=bool(daemon_section.get("ignore_modifiers", True)),
            game_enabled=bool(game_section.get("enabled", False)),
            game_layout=str(game_section.get("layout", "latam")),
            game_lock=bool(game_section.get("lock", True)),
            game_restore=bool(game_section.get("restore", True)),
            game_process_names=[str(n) for n in game_section.get("process_names", [])],
        ).normalize()

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": {"active": self.backend},
            "daemon": {"ignore_modifiers": self.ignore_modifiers},
            "layouts": {"enabled": list(self.enabled_layouts)},
            "keyboards": dict(self.assignments),
            "game": {
                "enabled": self.game_enabled,
                "layout": self.game_layout,
                "lock": self.game_lock,
                "restore": self.game_restore,
                "process_names": list(self.game_process_names),
            },
        }

    def save(self, path: Path | None = None) -> Path:
        path = path or config_path()
        self.normalize()
        path.parent.mkdir(parents=True, exist_ok=True)
        text = (
            "# Configuración de keylayout\n"
            "# Se edita desde la TUI (`keylayout`); el daemon (`keylayoutd`) la vigila.\n"
            "#\n"
            "# [layouts].enabled: distribuciones/variantes (specs XKB) que se cargan en el\n"
            "# compositor: \"latam\", \"latam(dvorak)\", \"us(colemak)\", ...\n"
            "# [keyboards]: nombre exacto del teclado -> spec XKB asignada.\n"
            "# [game]: modo juego (mantiene un layout fijo mientras se detecta un juego).\n\n"
            "# [backend].active: \"auto\", \"umbriel\" o \"labwc\"\n\n"
        ) + tomli_w.dumps(self.to_dict())
        # Escritura atómica para que el daemon nunca lea un archivo a medias.
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".config-", suffix=".toml")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return path
