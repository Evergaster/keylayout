"""Punto de entrada de la TUI: `keylayout`."""

from __future__ import annotations

import argparse
from pathlib import Path

from . import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keylayout",
        description="Distribución de teclado por teclado físico (TUI para Umbriel y labwc).",
    )
    parser.add_argument("--config", type=Path, help="ruta alternativa de config.toml")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from .app import run_tui

    run_tui(config_file=args.config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
