"""Backend de labwc vía environment + SIGHUP (reconfigure).

labwc (wlroots) no tiene IPC para consultar ni fijar la distribución:

  - La distribución se define con las variables de entorno
    `XKB_DEFAULT_LAYOUT` / `XKB_DEFAULT_VARIANT`, que labwc lee de
    `~/.config/labwc/environment` y luego de `environment.d/*.env`.
  - Al recibir SIGHUP (`labwc --reconfigure`) vuelve a leer esos archivos y
    recrea el keymap si cambió.
  - Todos los teclados comparten un único keymap (grupo de teclados de
    wlroots), así que no se cargan varias distribuciones y se elige índice
    como en Umbriel: se carga solo la que toca y el índice siempre es 0.

Por eso el cambio se hace escribiendo `environment.d/90-keylayout.env` (labwc lo
lee después de `environment`, así que lo pisa) y mandando SIGHUP al proceso
labwc. No se toca el archivo del usuario; `release()` borra el override y
recarga para volver a lo que él tenga configurado.
"""

from __future__ import annotations

import os
import signal
import tempfile
from pathlib import Path
from typing import Sequence

from .. import xkb
from .base import Backend, BackendError, LayoutState

ENV_LAYOUT = "XKB_DEFAULT_LAYOUT"
ENV_VARIANT = "XKB_DEFAULT_VARIANT"
#: Nombre del override dentro de environment.d/ (se lee en orden alfabético).
OVERRIDE_NAME = "90-keylayout.env"


def default_config_dir() -> Path:
    """Directorio de configuración de labwc (donde vive `environment`)."""
    override = os.environ.get("KEYLAYOUT_LABWC_CONFIG")
    if override:
        return Path(override).expanduser()
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "labwc"


def _read_environ(pid: int) -> dict[str, str]:
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return {}
    env: dict[str, str] = {}
    for item in raw.split(b"\0"):
        if b"=" in item:
            key, _, value = item.partition(b"=")
            env[key.decode(errors="replace")] = value.decode(errors="replace")
    return env


def _comm(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/comm").read_text().strip()
    except OSError:
        return ""


def find_labwc_pid() -> int | None:
    """PID del labwc de esta sesión (mismo XDG_RUNTIME_DIR), o None.

    `LABWC_PID` (que labwc exporta a sus hijos) manda si existe; si no —p. ej.
    keylayoutd bajo systemd, que no hereda ese entorno— se buscan procesos
    `labwc` cuyo XDG_RUNTIME_DIR coincide con el nuestro. Un labwc anidado
    (otra sesión dentro de la actual) trae WAYLAND_DISPLAY en su entorno, así
    que se prefiere el que no lo trae.
    """
    raw = os.environ.get("LABWC_PID", "").strip()
    if raw.isdigit():
        pid = int(raw)
        if _comm(pid) == "labwc":
            return pid
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    candidates: list[tuple[bool, int]] = []
    proc = Path("/proc")
    try:
        entries = list(proc.iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if _comm(pid) != "labwc":
            continue
        env = _read_environ(pid)
        if env.get("XDG_RUNTIME_DIR") != runtime:
            continue
        candidates.append(("WAYLAND_DISPLAY" in env, pid))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][1]


def _parse_env_file(path: Path) -> dict[str, str]:
    """Igual que labwc: KEY=valor por línea, `#` al inicio comenta, gana el último."""
    values: dict[str, str] = {}
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return values
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, sep, value = stripped.partition("=")
        if not sep:
            continue
        key = key.strip()
        if not key:
            continue
        values[key] = value.strip()
    return values


class LabwcBackend(Backend):
    name = "labwc"

    def __init__(self, config_dir: Path | None = None, pid: int | None = None) -> None:
        self.config_dir = Path(config_dir) if config_dir else default_config_dir()
        self._pid = pid

    # -- rutas -------------------------------------------------------------
    @property
    def base_env_file(self) -> Path:
        return self.config_dir / "environment"

    @property
    def override_dir(self) -> Path:
        return self.config_dir / "environment.d"

    @property
    def override_file(self) -> Path:
        return self.override_dir / OVERRIDE_NAME

    # -- helpers -----------------------------------------------------------
    def _pid_or_raise(self) -> int:
        pid = self._pid if self._pid is not None else find_labwc_pid()
        if pid is None:
            raise BackendError(
                "no se encontró el proceso labwc de esta sesión "
                "(¿labwc está corriendo con el mismo XDG_RUNTIME_DIR?)"
            )
        return pid

    def _effective_env(self) -> dict[str, str]:
        """Entorno XKB que tiene labwc tras leer environment + environment.d/*.env."""
        values = _parse_env_file(self.base_env_file)
        try:
            extra = sorted(self.override_dir.glob("*.env"))
        except OSError:
            extra = []
        for path in extra:
            values.update(_parse_env_file(path))
        return values

    def _spec_from_env(self) -> str:
        env = self._effective_env()
        layout = env.get(ENV_LAYOUT, "").split(",")[0].strip()
        variant = env.get(ENV_VARIANT, "").split(",")[0].strip()
        if not layout:
            return "us"  # valor por defecto de xkbcommon si no hay XKB_DEFAULT_LAYOUT
        return layout if not variant else f"{layout}({variant})"

    def _write_override(self, layout: str, variant: str) -> None:
        self.override_dir.mkdir(parents=True, exist_ok=True)
        text = (
            "# keylayout: distribución activa. labwc lee este archivo después de\n"
            "# `environment` (lo pisa) al arrancar y al reconfigurar (SIGHUP).\n"
            "# Lo mantiene keylayoutd; se borra al detenerlo.\n"
            f"{ENV_LAYOUT}={layout}\n"
            f"{ENV_VARIANT}={variant}\n"
        )
        fd, tmp = tempfile.mkstemp(dir=self.override_dir, prefix=".keylayout-", suffix=".env")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.chmod(tmp, 0o644)
            os.replace(tmp, self.override_file)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def _signal(self, pid: int) -> None:
        try:
            os.kill(pid, signal.SIGHUP)
        except ProcessLookupError as exc:
            raise BackendError(f"labwc (pid {pid}) ya no existe") from exc
        except PermissionError as exc:
            raise BackendError(f"sin permiso para señalar a labwc (pid {pid})") from exc

    # -- Backend -----------------------------------------------------------
    def available(self) -> bool:
        try:
            self._pid_or_raise()
            return True
        except BackendError:
            return False

    def state(self) -> LayoutState:
        spec = self._spec_from_env()
        name = xkb.description(spec) if xkb.is_valid_spec(spec) else spec
        return LayoutState(names=[name], current_index=0)

    def ensure_layouts(self, codes: Sequence[str]) -> None:
        """Valida las specs y deja cargada la actual (o la primera si no está en la lista).

        labwc solo puede tener un keymap con la distribución activa: no hay
        varias cargadas entre las que ciclar. Si la que tiene no está en
        `codes`, se cambia a la primera.
        """
        specs: list[str] = []
        for spec in codes:
            cleaned = xkb.normalize_spec(spec)
            if not cleaned:
                continue
            if not xkb.is_valid_spec(cleaned):
                raise BackendError(f"distribución XKB desconocida o no instalada: {spec!r}")
            specs.append(cleaned)
        if not specs:
            raise BackendError("la lista de distribuciones está vacía")
        current = self._spec_from_env()
        if current not in specs:
            self.switch_to(specs[0])

    def switch_to(self, code: str) -> bool:
        if not code:
            return False
        spec = xkb.normalize_spec(code)
        if not spec or not xkb.is_valid_spec(spec):
            raise BackendError(f"distribución XKB desconocida o no instalada: {code!r}")
        if self._spec_from_env() == spec:
            return False
        layout, variant = xkb.parse_spec(spec)
        pid = self._pid_or_raise()
        self._write_override(layout, variant)
        self._signal(pid)
        return True

    def release(self) -> None:
        """Quita el override y recarga labwc para volver a la config del usuario."""
        if not self.override_file.exists():
            return
        base = _parse_env_file(self.base_env_file)
        pid = self._pid if self._pid is not None else find_labwc_pid()
        if ENV_VARIANT in base:
            # el environment del usuario ya fija ambas variables: basta borrar
            try:
                self.override_file.unlink()
            except OSError:
                pass
        else:
            # labwc conserva en su proceso las variables que ya no aparecen en
            # los archivos; el variant vacío evita heredar el nuestro.
            layout = base.get(ENV_LAYOUT, "").split(",")[0].strip() or "us"
            self._write_override(layout, "")
        if pid is not None:
            try:
                self._signal(pid)
            except BackendError:
                pass
