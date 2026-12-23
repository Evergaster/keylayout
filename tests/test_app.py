import asyncio

from textual.widgets import Input, OptionList, Static

from keylayout.app import CatalogScreen, KeylayoutApp
from keylayout.config import Config
from keylayout.devices import enumerate_keyboards

from fakes import FakeBackend


def _prompts(app, selector):
    widget = app.query_one(selector, OptionList)
    out = []
    for i in range(widget.option_count):
        option = widget.get_option_at_index(i)
        out.append(str(option.prompt))
    return out


def test_tui_assign_and_persist(tmp_path):
    path = tmp_path / "config.toml"
    backend = FakeBackend(["latam", "us"])
    app = KeylayoutApp(config_file=path, backend=backend)
    keyboards = enumerate_keyboards()
    assert keyboards, "se necesitan teclados reales para probar la TUI"

    async def scenario():
        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            kb_list = app.query_one("#keyboards", OptionList)
            lay_list = app.query_one("#layouts", OptionList)
            assert kb_list.option_count == len(keyboards)
            assert lay_list.option_count == 2
            assert kb_list.highlighted == 0
            assert lay_list.highlighted == 0
            assert "latam" in _prompts(app, "#layouts")[0]
            assert "English (US)" in _prompts(app, "#layouts")[1]

            # selecciona un teclado y la distribución "us"
            kb_list.highlighted = 0
            lay_list.highlighted = 1
            kb_list.focus()
            await pilot.press("a")
            await pilot.pause()

            cfg = Config.load(path)
            assert cfg.assignments[keyboards[0].name] == "us"
            assert cfg.enabled_layouts == ["latam", "us"]
            assert backend.switches == ["us"]
            assert "us" in _prompts(app, "#keyboards")[0]
            assert "Asignado" in str(app.query_one("#status", Static).render())

            # Enter en teclados pasa el foco a distribuciones; Enter en layout asigna
            lay_list.highlighted = 0
            kb_list.focus()
            await pilot.press("enter")
            await pilot.pause()
            assert app.focused is lay_list
            await pilot.press("enter")
            await pilot.pause()
            assert Config.load(path).assignments[keyboards[0].name] == "latam"

            # x quita la asignación
            kb_list.focus()
            await pilot.press("x")
            await pilot.pause()
            assert keyboards[0].name not in Config.load(path).assignments

    asyncio.run(scenario())


def test_tui_catalog_add_and_remove(tmp_path):
    path = tmp_path / "config.toml"
    backend = FakeBackend(["latam"])
    app = KeylayoutApp(config_file=path, backend=backend)

    async def scenario():
        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            await pilot.press("n")
            await pilot.pause()
            assert isinstance(app.screen, CatalogScreen)
            filt = app.screen.query_one("#catalog-filter", Input)
            filt.value = "german"
            await pilot.pause()
            catalog_list = app.screen.query_one("#catalog-list", OptionList)
            prompts = [
                str(catalog_list.get_option_at_index(i).prompt)
                for i in range(catalog_list.option_count)
            ]
            assert any("de" in p and "German" in p for p in prompts), prompts
            catalog_list.highlighted = 0
            await pilot.press("enter")
            await pilot.pause()

            cfg = Config.load(path)
            # eligió el primer resultado de "german" (puede ser 'de' u otro con German)
            added = [c for c in cfg.enabled_layouts if c not in ("latam",)]
            assert len(added) == 1
            assert added[0] == backend.layouts[-1]
            assert backend.ensured and backend.ensured[-1] == cfg.enabled_layouts

            # quitar esa distribución con d
            lay_list = app.query_one("#layouts", OptionList)
            lay_list.focus()
            lay_list.highlighted = len(cfg.enabled_layouts) - 1
            await pilot.press("d")
            await pilot.pause()
            cfg2 = Config.load(path)
            assert cfg2.enabled_layouts == ["latam"]
            assert backend.layouts == ["latam"]

            # escape en el catálogo no añade nada
            await pilot.press("n")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, CatalogScreen)

    asyncio.run(scenario())


def test_tui_remove_assigned_layout_is_refused(tmp_path):
    path = tmp_path / "config.toml"
    cfg = Config(enabled_layouts=["latam", "us"], assignments={"KB_TEST": "us"})
    cfg.save(path)
    backend = FakeBackend(["latam", "us"])
    app = KeylayoutApp(config_file=path, backend=backend)

    async def scenario():
        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            lay_list = app.query_one("#layouts", OptionList)
            lay_list.focus()
            lay_list.highlighted = 1  # us, asignada a KB_TEST
            await pilot.press("d")
            await pilot.pause()
            assert Config.load(path).enabled_layouts == ["latam", "us"]
            assert "asignada" in str(app.query_one("#status", Static).render())

    asyncio.run(scenario())


def test_tui_catalog_shows_variants_and_adds_one(tmp_path):
    path = tmp_path / "config.toml"
    backend = FakeBackend(["latam"])
    app = KeylayoutApp(config_file=path, backend=backend)

    async def scenario():
        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            await pilot.press("n")
            await pilot.pause()
            filt = app.screen.query_one("#catalog-filter", Input)
            filt.value = "dvorak"
            await pilot.pause()
            catalog_list = app.screen.query_one("#catalog-list", OptionList)
            prompts = [
                str(catalog_list.get_option_at_index(i).prompt)
                for i in range(catalog_list.option_count)
            ]
            assert any("latam(dvorak)" in p for p in prompts), prompts[:5]
            assert any("us(dvorak)" in p for p in prompts), prompts[:5]
            # elegir latam(dvorak) exactamente
            filt.value = "latam(dvorak)"
            await pilot.pause()
            catalog_list = app.screen.query_one("#catalog-list", OptionList)
            assert catalog_list.option_count == 1
            await pilot.press("enter")
            await pilot.pause()
            cfg = Config.load(path)
            assert "latam(dvorak)" in cfg.enabled_layouts
            assert backend.ensured[-1] == cfg.enabled_layouts
            assert "Spanish (Latin American, Dvorak)" in _prompts(app, "#layouts")[-1]

    asyncio.run(scenario())


def test_tui_game_settings(tmp_path):
    from keylayout.app import GameScreen

    path = tmp_path / "config.toml"
    backend = FakeBackend(["latam", "latam(dvorak)"])
    app = KeylayoutApp(config_file=path, backend=backend)

    async def scenario():
        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            await pilot.press("g")
            await pilot.pause()
            assert isinstance(app.screen, GameScreen)
            game_list = app.screen.query_one("#game-list", OptionList)
            assert game_list.option_count == 5
            # activar modo juego
            game_list.highlighted = 0
            await pilot.press("enter")
            await pilot.pause()
            cfg = Config.load(path)
            assert cfg.game_enabled is True
            assert "activado" in str(game_list.get_option_at_index(0).prompt)
            # desactivar lock
            game_list.highlighted = 2
            await pilot.press("enter")
            await pilot.pause()
            assert Config.load(path).game_lock is False
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, GameScreen)
            # cambiar layout de juego desde la app
            app.set_game_layout("latam(dvorak)")
            assert Config.load(path).game_layout == "latam(dvorak)"
            assert backend.ensured[-1] == Config.load(path).effective_layouts()

    asyncio.run(scenario())


def test_tui_game_process_names(tmp_path):
    from keylayout.app import GameScreen, ProcessNamesScreen

    path = tmp_path / "config.toml"
    backend = FakeBackend(["latam"])
    app = KeylayoutApp(config_file=path, backend=backend)

    async def scenario():
        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            await pilot.press("g")
            await pilot.pause()
            game_list = app.screen.query_one("#game-list", OptionList)
            game_list.highlighted = 4
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ProcessNamesScreen)
            field = app.screen.query_one("#proc-input", Input)
            field.value = "sober, factorio, Sober,  "
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, GameScreen)
            assert Config.load(path).game_process_names == ["sober", "factorio"]
            updated = app.screen.query_one("#game-list", OptionList)
            assert "sober, factorio" in str(updated.get_option_at_index(4).prompt)
            # editar de nuevo y cancelar no cambia nada
            updated.highlighted = 4
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ProcessNamesScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert Config.load(path).game_process_names == ["sober", "factorio"]

    asyncio.run(scenario())


def test_tui_works_without_compositor(tmp_path):
    path = tmp_path / "config.toml"
    cfg = Config(enabled_layouts=["latam"], assignments={"KB_X": "latam"})
    cfg.save(path)

    class DeadBackend(FakeBackend):
        def available(self):
            return False

    app = KeylayoutApp(config_file=path, backend=DeadBackend(["latam"]))

    async def scenario():
        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            status = str(app.query_one("#status", Static).render())
            assert "no disponible" in status or "compositor" in status
            assert app.query_one("#layouts", OptionList).option_count == 1

    asyncio.run(scenario())
