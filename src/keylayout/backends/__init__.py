"""Registro y detección de backends."""

from __future__ import annotations

import glob
import os
from pathlib import Path

from .base import Backend, BackendError, LayoutState
from .umbriel import UmbrielBackend

REGISTRY: dict[str, type[Backend]] = {
    "umbriel": UmbrielBackend,
}


def looks_like_umbriel() -> bool:
    desktop = " ".join(
        filter(
            None,
            (
                os.environ.get("XDG_CURRENT_DESKTOP", ""),
                os.environ.get("XDG_SESSION_DESKTOP", ""),
                os.environ.get("DESKTOP_SESSION", ""),
            ),
        )
    ).lower()
    if "umbriel" in desktop:
        return True
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    if os.environ.get("UMBRIEL_SOCKET"):
        return True
    return bool(glob.glob(os.path.join(runtime, "umbriel-*.sock")))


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
    raise BackendError(
        "no se detectó un compositor soportado "
        "(por ahora solo umbriel; añade backends en keylayout/backends/)"
    )


__all__ = [
    "Backend",
    "BackendError",
    "LayoutState",
    "REGISTRY",
    "UmbrielBackend",
    "detect_backend",
    "looks_like_umbriel",
]
