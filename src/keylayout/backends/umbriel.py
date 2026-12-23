"""Backend de Umbriel (≥ 1.1.0) vía su CLI/IPC.

Umbriel 1.1.0 expone:
  - `umbriel keyboard-layouts [--json]`  → nombres y índice activo del keymap.
  - `umbriel msg keyboard-layout-next`   → cicla a la siguiente distribución.
  - `umbriel config set input.keyboard.layout '"latam,us"'` → override de runtime
    (no toca los archivos del usuario; dura hasta que el compositor termina).

Como 1.1.0 no tiene una acción IPC para fijar un índice concreto, el backend
cicla con `keyboard-layout-next` hasta llegar al objetivo y verifica el índice.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Sequence

from .. import xkb
from .base import Backend, BackendError, LayoutState

CONFIG_KEY = "input.keyboard.layout"
VARIANT_KEY = "input.keyboard.variant"


class UmbrielBackend(Backend):
    name = "umbriel"

    def __init__(self, binary: str | None = None) -> None:
        self.binary = binary or shutil.which("umbriel") or "umbriel"
        self._applied_layouts: list[str] | None = None

    # -- helpers ---------------------------------------------------------
    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        if not env.get("UMBRIEL_SOCKET"):
            runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
            display = env.get("WAYLAND_DISPLAY") or "wayland-0"
            candidate = Path(runtime) / f"umbriel-{display}.sock"
            if candidate.exists():
                env["UMBRIEL_SOCKET"] = str(candidate)
            else:
                matches = sorted(glob.glob(os.path.join(runtime, "umbriel-*.sock")))
                if matches:
                    env["UMBRIEL_SOCKET"] = matches[0]
        return env

    def _run(self, *args: str, timeout: float = 6.0) -> str:
        try:
            proc = subprocess.run(
                [self.binary, *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=self._env(),
            )
        except FileNotFoundError as exc:
            raise BackendError(f"no se encontró el binario {self.binary!r}") from exc
        except subprocess.TimeoutExpired as exc:
            raise BackendError(f"umbriel no respondió (timeout): {' '.join(args)}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip() or f"código {proc.returncode}"
            raise BackendError(f"umbriel {' '.join(args)}: {detail}")
        return proc.stdout

    # -- Backend ---------------------------------------------------------
    def available(self) -> bool:
        try:
            self.state()
            return True
        except BackendError:
            return False

    def state(self) -> LayoutState:
        raw = self._run("keyboard-layouts", "--json").strip()
        try:
            data = json.loads(raw)
            names = [str(n) for n in data["names"]]
            index = int(data.get("current_index", 0))
        except (ValueError, KeyError, TypeError) as exc:
            raise BackendError(f"respuesta inesperada de umbriel keyboard-layouts: {raw!r}") from exc
        return LayoutState(names=names, current_index=index)

    def ensure_layouts(self, codes: Sequence[str]) -> None:
        """Carga en Umbriel las specs dadas (layout+variant) en orden.

        Umbriel recibe dos listas paralelas: `input.keyboard.layout` ("latam,es")
        e `input.keyboard.variant` ("dvorak,"). Ambas son overrides de runtime.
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
        layouts: list[str] = []
        variants: list[str] = []
        for spec in specs:
            code, variant = xkb.parse_spec(spec)
            layouts.append(code)
            variants.append(variant)
        layout_value = ",".join(layouts)
        variant_value = ",".join(variants)
        # El valor de `config set` se parsea como TOML: un string va entre comillas.
        self._run("config", "set", CONFIG_KEY, '"' + layout_value + '"')
        self._run("config", "set", VARIANT_KEY, '"' + variant_value + '"')
        self._applied_layouts = list(specs)
        # Verificar que el compositor realmente cargó esas distribuciones/variantes.
        state = self.state()
        expected = [xkb.description(s) for s in specs]
        if state.names != expected:
            raise BackendError(
                f"umbriel cargó {state.names!r} y se esperaba {expected!r} "
                f"(layout={layout_value!r}, variant={variant_value!r})"
            )

    def switch_to(self, code: str) -> bool:
        if not code:
            return False
        state = self.state()
        if not state.names:
            raise BackendError("umbriel no tiene ninguna distribución cargada")
        target_name = xkb.description(code)
        try:
            target_index = state.names.index(target_name)
        except ValueError:
            # tal vez el nombre del runtime ya es el código
            try:
                target_index = state.names.index(code)
            except ValueError as exc:
                raise BackendError(
                    f"la distribución {code!r} ({target_name!r}) no está cargada en umbriel; "
                    f"cargadas: {state.names!r}"
                ) from exc
        if state.current_index == target_index:
            return False
        steps = (target_index - state.current_index) % len(state.names)
        for _ in range(steps):
            self._run("msg", "keyboard-layout-next")
        after = self.state()
        if after.current_index != target_index:
            raise BackendError(
                f"no se pudo fijar {code!r}: índice {after.current_index}, esperado {target_index}"
            )
        return True

    def release(self) -> None:
        """Quita los overrides de runtime para volver a la config del usuario."""
        if self._applied_layouts is None:
            return
        for key in (VARIANT_KEY, CONFIG_KEY):
            try:
                self._run("config", "unset", key)
            except BackendError:
                pass  # p. ej. no había override de variant
        self._applied_layouts = None
