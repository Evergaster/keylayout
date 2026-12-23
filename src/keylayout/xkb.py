"""Catálogo XKB: distribuciones base + variantes (Dvorak, Colemak, intl…).

Cada entrada se identifica con una *spec*: `latam` (base) o `latam(dvorak)`
(layout + variante). Las descripciones son las mismas que reporta Umbriel en
`umbriel keyboard-layouts --json`, para poder cruzar estado y configuración.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

RULES_FILES = (
    Path("/usr/share/X11/xkb/rules/evdev.xml"),
    Path("/usr/share/X11/xkb/rules/evdev.extras.xml"),
)
SYMBOLS_DIR = Path("/usr/share/X11/xkb/symbols")


@dataclass(frozen=True)
class XkbLayout:
    code: str
    variant: str
    description: str

    @property
    def spec(self) -> str:
        return self.code if not self.variant else f"{self.code}({self.variant})"


def parse_spec(spec: str) -> tuple[str, str]:
    """`latam(dvorak)` -> ("latam", "dvorak"); `latam` -> ("latam", "")."""
    text = (spec or "").strip()
    if "(" in text and text.endswith(")"):
        code, _, rest = text.partition("(")
        return code.strip(), rest[:-1].strip()
    return text, ""


def normalize_spec(spec: str) -> str:
    code, variant = parse_spec(spec)
    return code if not variant else f"{code}({variant})"


def _symbols_exist(code: str) -> bool:
    # Si no hay datos XKB instalados no filtramos; si los hay, el layout debe
    # tener archivo de símbolos (evita pseudo-layouts como "custom").
    if not SYMBOLS_DIR.is_dir():
        return True
    return (SYMBOLS_DIR / code).is_file()


def _parse_file(path: Path) -> list[XkbLayout]:
    if not path.exists():
        return []
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return []
    out: list[XkbLayout] = []
    layout_list = root.find("layoutList")
    if layout_list is None:
        return []
    for layout in layout_list.findall("layout"):
        item = layout.find("configItem")
        if item is None:
            continue
        code = (item.findtext("name") or "").strip()
        if not code or not _symbols_exist(code):
            continue
        desc = (item.findtext("description") or code).strip()
        out.append(XkbLayout(code, "", desc))
        variant_list = layout.find("variantList")
        if variant_list is None:
            continue
        for variant in variant_list.findall("variant"):
            vitem = variant.find("configItem")
            if vitem is None:
                continue
            vname = (vitem.findtext("name") or "").strip()
            if not vname:
                continue
            vdesc = (vitem.findtext("description") or f"{desc} ({vname})").strip()
            out.append(XkbLayout(code, vname, vdesc))
    return out


@lru_cache(maxsize=1)
def catalog() -> tuple[XkbLayout, ...]:
    """Catálogo completo (bases + variantes), ordenado por descripción."""
    seen: dict[str, XkbLayout] = {}
    for path in RULES_FILES:
        for entry in _parse_file(path):
            seen.setdefault(entry.spec, entry)
    return tuple(sorted(seen.values(), key=lambda e: (e.description.casefold(), e.spec)))


@lru_cache(maxsize=1)
def _by_spec() -> dict[str, str]:
    return {e.spec: e.description for e in catalog()}


@lru_cache(maxsize=1)
def _by_description() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for e in catalog():
        mapping.setdefault(e.description.casefold(), e.spec)
        mapping.setdefault(e.spec.casefold(), e.spec)
    return mapping


def description(spec: str) -> str:
    """Descripción legible de una spec; si no está en el catálogo, la spec."""
    mapping = _by_spec()
    if spec in mapping:
        return mapping[spec]
    normalized = normalize_spec(spec)
    return mapping.get(normalized, normalized or spec)


def code_for_name(name: str) -> str | None:
    """Spec a partir de la descripción que reporta el compositor (o de la spec)."""
    if not name:
        return None
    return _by_description().get(name.strip().casefold())


def is_valid_spec(spec: str) -> bool:
    """¿La spec existe en XKB? Si no hay catálogo instalado, no bloquea."""
    if not catalog():
        return True
    return normalize_spec(spec) in _by_spec()


def search(query: str) -> list[XkbLayout]:
    """Filtra el catálogo por spec, código o descripción (sin distinguir mayúsculas)."""
    q = query.strip().casefold()
    if not q:
        return list(catalog())
    return [
        e
        for e in catalog()
        if q in e.spec.casefold() or q in e.code.casefold() or q in e.description.casefold()
    ]
