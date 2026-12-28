"""Registro y detección de backends."""

from __future__ import annotations

import glob
import os
from pathlib import Path

from . import labwc as _labwc
from .base import Backend, BackendError, LayoutState
from .labwc import LabwcBackend, find_labwc_pid
from .umbriel import UmbrielBackend

REGISTRY: dict[str, type[Backend]] = {
    "umbriel": UmbrielBackend,
    "labwc": LabwcBackend,
}


def _desktop_name() -> str:
    return " ".join(
        filter(
            None,
            (
                os.environ.get("XDG_CURRENT_DESKTOP", ""),
                os.environ.get("XDG_SESSION_DESKTOP", ""),
                os.environ.get("DESKTOP_SESSION", ""),
            ),
        )
    ).lower()


def looks_like_umbriel() -> bool:
    desktop = _desktop_name()
    if "umbriel" in desktop:
        return True
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    if os.environ.get("UMBRIEL_SOCKET"):
        return True
    return bool(glob.glob(os.path.join(runtime, "umbriel-*.sock")))


def looks_like_labwc() -> bool:
    if "labwc" in _desktop_name():
        return True
    # keylayoutd bajo systemd no hereda XDG_CURRENT_DESKTOP: el proceso manda.
    return _labwc.find_labwc_pid() is not None


def detect_backend(name: str = "auto") -> Backend:
    """Instancia el backend pedido; con 'auto' elige el del entorno actual."""
    name = (name or "auto").strip().lower()
    if name != "auto":
        if name not in REGISTRY:
            raise BackendError(
                f"backend desconocido {name!r}; disponibles: {', '.join(sorted(REGISTRY))}"
            )
        return REGISTRY[name]()
    if looks_like_umbriel():
        return UmbrielBackend()
    if looks_like_labwc():
        return LabwcBackend()
    raise BackendError(
        "no se detectó un compositor soportado "
        f"({', '.join(sorted(REGISTRY))}); añade backends en keylayout/backends/"
    )


__all__ = [
    "Backend",
    "BackendError",
    "LabwcBackend",
    "LayoutState",
    "REGISTRY",
    "UmbrielBackend",
    "detect_backend",
    "find_labwc_pid",
    "looks_like_labwc",
    "looks_like_umbriel",
]
