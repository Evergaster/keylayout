"""Genera capturas (SVG) de la TUI con datos de ejemplo, sin tocar Umbriel."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from fakes import FakeBackend  # noqa: E402

from keylayout.app import CatalogScreen, KeylayoutApp  # noqa: E402
from keylayout.config import Config  # noqa: E402
from keylayout.devices import enumerate_keyboards  # noqa: E402


def main(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = out_dir / "screenshot-config.toml"
    kbs = enumerate_keyboards()
    assignments = {}
    for kb in kbs:
        low = kb.name.lower()
        if "gaming" in low:
            assignments[kb.name] = "latam"
        elif "translated" in low:
            assignments[kb.name] = "latam(dvorak)"
    cfg = Config(
        enabled_layouts=["latam", "latam(dvorak)"],
        assignments=assignments,
        game_enabled=True,
        game_layout="latam",
    )
    cfg.save(cfg_path)
    backend = FakeBackend(["latam", "latam(dvorak)"])
    # simula que el último teclado activo fue el del portátil (dvorak) para que se vea ●
    backend.current_index = 1

    app = KeylayoutApp(config_file=cfg_path, backend=backend)

    async def scenario():
        async with app.run_test(size=(120, 34)) as pilot:
            await pilot.pause()
            await pilot.pause()
            svg = app.export_screenshot()
            (out_dir / "keylayout-tui.svg").write_text(svg)
            # modal del catálogo
            await pilot.press("n")
            await pilot.pause()
            await pilot.pause()
            svg2 = app.export_screenshot()
            (out_dir / "keylayout-catalogo.svg").write_text(svg2)
            await pilot.press("escape")
            await pilot.pause()
            # modal de modo juego
            await pilot.press("g")
            await pilot.pause()
            await pilot.pause()
            svg3 = app.export_screenshot()
            (out_dir / "keylayout-modo-juego.svg").write_text(svg3)

    asyncio.run(scenario())
    print("ok")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("capturas"))
