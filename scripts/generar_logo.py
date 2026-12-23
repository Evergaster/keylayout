#!/usr/bin/env python3
"""Genera los SVG del logo de keylayout (símbolo, lockup README e icono de fondo).

El wordmark va en contornos (sin <text>) a partir de Maple Mono NF Bold (OFL).
Requiere: fonttools. El SVG del símbolo se construye a mano con primitivas.

Uso:
    .venv/bin/python scripts/generar_logo.py [--font RUTA_TTF] [--out DIR]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

DEFAULT_FONT = Path.home() / ".local/share/fonts/maple-nf/MapleMono-NF-Bold.ttf"
OUT_DIR = Path(__file__).resolve().parents[1] / "assets" / "logo"

# Tecla redondeada (216×190, rx 46) con una tilde/onda recortada (evenodd).
# La onda es simétrica respecto a 180° alrededor del centro de la tecla (128,127).
SYMBOL_D = (
    "M66 32H190A46 46 0 0 1 236 78V176A46 46 0 0 1 190 222H66"
    "A46 46 0 0 1 20 176V78A46 46 0 0 1 66 32Z"
    "M52 122C80 82 104 82 128 114C152 146 176 146 204 106"
    "A14 14 0 0 1 204 134C176 174 152 174 128 142C104 110 80 110 52 150"
    "A14 14 0 0 1 52 122Z"
)

# Corte para tamaños chicos (16/22/24 px): misma tecla más llena y onda de 36 px
# de grosor (en vez de 28) y puntas de radio 18, para que la onda sobreviva.
SYMBOL_SMALL_D = (
    "M64 24H192A48 48 0 0 1 240 72V184A48 48 0 0 1 192 232H64"
    "A48 48 0 0 1 16 184V72A48 48 0 0 1 64 24Z"
    "M46 118C80 74 104 74 128 110C152 146 176 146 210 102"
    "A18 18 0 0 1 210 138C176 182 152 182 128 146C104 110 80 110 46 154"
    "A18 18 0 0 1 46 118Z"
)

INK_LIGHT = "#111111"   # para fondos claros (README claro)
INK_DARK = "#EDEDED"    # para fondos oscuros (README oscuro / barra oscura)
WORD = "keylayout"
FONT_SIZE = 160
TRACKING = -1.2         # px entre glifos (monoespaciada, ligeramente cerrada)
GAP = 56                # aire entre símbolo y wordmark
RIGHT_MARGIN = 28
HEIGHT = 256
CENTER_Y = 127          # centro óptico vertical del símbolo


def wordmark_path(font_path: Path, text: str, size: float, tracking: float) -> tuple[str, tuple[float, float, float, float]]:
    font = TTFont(str(font_path))
    upem = font["head"].unitsPerEm
    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    scale = size / upem
    x = 0.0
    parts: list[str] = []
    minx = miny = float("inf")
    maxx = maxy = float("-inf")
    for char in text:
        glyph_name = cmap[ord(char)]
        pen = SVGPathPen(glyphs, precision=2)
        glyphs[glyph_name].draw(TransformPen(pen, (scale, 0, 0, -scale, x, 0)))
        commands = pen.getCommands()
        if commands:
            parts.append(commands)
        bounds_pen = BoundsPen(glyphs)
        glyphs[glyph_name].draw(TransformPen(bounds_pen, (scale, 0, 0, -scale, x, 0)))
        if bounds_pen.bounds:
            x0, y0, x1, y1 = bounds_pen.bounds
            minx, miny = min(minx, x0), min(miny, y0)
            maxx, maxy = max(maxx, x1), max(maxy, y1)
        x += font["hmtx"][glyph_name][0] * scale + tracking
    return " ".join(parts), (minx, miny, maxx, maxy)


def symbol_svg(ink: str, title: str = "keylayout", path_d: str = SYMBOL_D) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">\n'
        f"  <title>{title}</title>\n"
        "  <desc>Tecla con una tilde recortada: una tecla, dos distribuciones.</desc>\n"
        f'  <path fill="{ink}" fill-rule="evenodd" d="{path_d}"/>\n'
        "</svg>\n"
    )


def lockup_svg(font_path: Path, ink: str) -> str:
    text_d, (x0, y0, x1, y1) = wordmark_path(font_path, WORD, FONT_SIZE, TRACKING)
    dx = 236 + GAP - x0
    dy = CENTER_Y - (y0 + y1) / 2
    width = round(x1 + dx + RIGHT_MARGIN)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {HEIGHT}" width="{width}" height="{HEIGHT}">\n'
        "  <title>keylayout</title>\n"
        "  <desc>keylayout: distribución de teclado por teclado físico.</desc>\n"
        f'  <g fill="{ink}">\n'
        f'    <path fill-rule="evenodd" d="{SYMBOL_D}"/>\n'
        f'    <path transform="translate({dx:.2f} {dy:.2f})" d="{text_d}"/>\n'
        "  </g>\n"
        "</svg>\n"
    )


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"escrito {path.relative_to(OUT_DIR.parents[1])}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=DEFAULT_FONT, help="TTF de Maple Mono NF Bold")
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    if not args.font.exists():
        raise SystemExit(f"No se encontró la fuente: {args.font}")

    out = args.out
    write(out / "symbol.svg", symbol_svg(INK_LIGHT))
    write(out / "logo-light.svg", lockup_svg(args.font, INK_LIGHT))
    write(out / "logo-dark.svg", lockup_svg(args.font, INK_DARK))
    # Icono de fondo / bandeja: solo el símbolo, en un color, para el panel claro u oscuro.
    write(out / "icon-background-light.svg", symbol_svg(INK_LIGHT, "keylayout — daemon"))
    write(out / "icon-background-dark.svg", symbol_svg(INK_DARK, "keylayout — daemon"))
    # Corte para 16/22/24 px (misma silueta, onda más gruesa).
    write(out / "icon-small-light.svg", symbol_svg(INK_LIGHT, "keylayout — 16 px", SYMBOL_SMALL_D))
    write(out / "icon-small-dark.svg", symbol_svg(INK_DARK, "keylayout — 16 px", SYMBOL_SMALL_D))


if __name__ == "__main__":
    main()
