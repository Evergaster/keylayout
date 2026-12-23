"""Interfaz común de backends de compositor/entorno de escritorio."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Sequence


class BackendError(RuntimeError):
    """Error al hablar con el compositor (socket caído, layout no cargado…)."""


@dataclass(frozen=True)
class LayoutState:
    #: Nombres de las distribuciones cargadas en el keymap activo, en orden.
    names: list[str]
    #: Índice (0-based) de la distribución activa.
    current_index: int

    @property
    def current_name(self) -> str | None:
        if 0 <= self.current_index < len(self.names):
            return self.names[self.current_index]
        return None


class Backend(ABC):
    """Lo que keylayout necesita de un compositor.

    Para añadir otro entorno (Sway, Hyprland, KDE, X11…): implementa esta clase
    y regístrala en keylayout.backends.REGISTRY.
    """

    name: str = "base"

    @abstractmethod
    def available(self) -> bool:
        """¿El compositor está vivo y accesible?"""

    @abstractmethod
    def state(self) -> LayoutState:
        """Distribuciones cargadas y cuál está activa."""

    @abstractmethod
    def ensure_layouts(self, codes: Sequence[str]) -> None:
        """Deja cargadas (en ese orden) las distribuciones indicadas."""

    @abstractmethod
    def switch_to(self, code: str) -> bool:
        """Cambia la distribución activa al código XKB dado. True si cambió."""

    def release(self) -> None:
        """Limpieza opcional al apagar el daemon (p. ej. quitar overrides)."""

    def current_code(self) -> str | None:
        from .. import xkb

        name = self.state().current_name
        if name is None:
            return None
        return xkb.code_for_name(name) or name
