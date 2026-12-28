"""TUI de keylayout (Textual)."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from rich.markup import escape
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Input, OptionList, Static
from textual.widgets.option_list import Option

from . import __version__, xkb
from .backends import Backend, BackendError, LayoutState, detect_backend
from .config import Config, config_path
from .devices import Keyboard, enumerate_keyboards
from .games import detect_game

PLACEHOLDER_ID = "__placeholder__"


def daemon_status() -> str:
    try:
        proc = subprocess.run(
            ["systemctl", "--user", "is-active", "keylayoutd"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "desconocido"
    value = (proc.stdout or proc.stderr or "").strip().splitlines()
    state = value[0] if value else "desconocido"
    return {"active": "activo", "inactive": "inactivo", "failed": "falló"}.get(state, state)


class CatalogScreen(ModalScreen[str | None]):
    """Busca en el catálogo XKB (todos los layouts instalados) y devuelve el código."""

    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    CSS = """
    CatalogScreen {
        align: center middle;
        background: #000000 60%;
    }
    #catalog {
        width: 70%;
        max-width: 84;
        height: 80%;
        border: round #4a4a4a;
        background: #141414;
        padding: 1 2;
    }
    #catalog-title {
        height: 1;
        color: #9a9a9a;
        text-style: bold;
        margin-bottom: 1;
    }
    #catalog-filter {
        background: #1c1c1c;
        border: round #3a3a3a;
        color: #e0e0e0;
    }
    #catalog-filter:focus {
        border: round #6a6a6a;
    }
    #catalog-list {
        height: 1fr;
        margin-top: 1;
        background: #141414;
        border: none;
    }
    #catalog-list > .option-list--option {
        color: #c8c8c8;
        padding: 0 1;
    }
    #catalog-list > .option-list--option-highlighted {
        background: #303030;
        color: #ffffff;
        text-style: bold;
    }
    #catalog-hint {
        height: 1;
        color: #6f6f6f;
        margin-top: 1;
    }
    """

    def __init__(self, existing: set[str]) -> None:
        super().__init__()
        self.existing = existing

    def compose(self) -> ComposeResult:
        with Container(id="catalog"):
            yield Static("AÑADIR DISTRIBUCIÓN O VARIANTE (catálogo XKB)", id="catalog-title")
            yield Input(placeholder="Filtrar por código o nombre…", id="catalog-filter")
            yield OptionList(id="catalog-list", markup=False)
            yield Static("Enter: añadir   Esc: cancelar", id="catalog-hint")

    def on_mount(self) -> None:
        self._fill("")
        self.query_one("#catalog-filter", Input).focus()

    def _fill(self, query: str) -> None:
        option_list = self.query_one("#catalog-list", OptionList)
        option_list.clear_options()
        shown = 0
        for entry in xkb.search(query):
            if entry.spec in self.existing:
                continue
            option_list.add_option(
                Option(f"{entry.spec:<24} {entry.description}", id=entry.spec)
            )
            shown += 1
        if shown == 0:
            option_list.add_option(Option("(sin resultados)", id=PLACEHOLDER_ID, disabled=True))
        else:
            option_list.highlighted = 0

    @on(Input.Changed, "#catalog-filter")
    def _on_filter(self, event: Input.Changed) -> None:
        self._fill(event.value)

    @on(Input.Submitted, "#catalog-filter")
    def _on_submit(self, event: Input.Submitted) -> None:
        option_list = self.query_one("#catalog-list", OptionList)
        if option_list.highlighted is None:
            option_list.highlighted = 0
        option = option_list.highlighted_option
        if option is not None and option.id and option.id != PLACEHOLDER_ID:
            self.dismiss(option.id)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option.id and event.option.id != PLACEHOLDER_ID:
            self.dismiss(event.option.id)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ProcessNamesScreen(ModalScreen[list[str] | None]):
    """Edita los nombres de proceso extra que cuentan como juego."""

    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    CSS = """
    ProcessNamesScreen {
        align: center middle;
        background: #000000 60%;
    }
    #proc-box {
        width: 68;
        max-width: 92%;
        height: auto;
        border: round #4a4a4a;
        background: #141414;
        padding: 1 2;
    }
    #proc-title {
        height: 1;
        color: #9a9a9a;
        text-style: bold;
        margin-bottom: 1;
    }
    #proc-input {
        background: #1c1c1c;
        border: round #3a3a3a;
        color: #e0e0e0;
    }
    #proc-input:focus {
        border: round #6a6a6a;
    }
    #proc-hint {
        height: 1;
        color: #6f6f6f;
        margin-top: 1;
    }
    """

    def __init__(self, current: list[str]) -> None:
        super().__init__()
        self.current = current

    def compose(self) -> ComposeResult:
        with Container(id="proc-box"):
            yield Static("PROCESOS MANUALES PARA EL MODO JUEGO", id="proc-title")
            yield Input(
                value=", ".join(self.current),
                placeholder="cualquier proceso: sober, factorio, obs…",
                id="proc-input",
            )
            yield Static(
                "Separa con comas (comm o binario, sirve para juegos o cualquier app). Enter: guardar   Esc: cancelar",
                id="proc-hint",
            )

    def on_mount(self) -> None:
        field = self.query_one("#proc-input", Input)
        field.focus()
        field.cursor_position = len(field.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        names: list[str] = []
        seen: set[str] = set()
        for part in event.value.split(","):
            name = part.strip()
            if name and name.casefold() not in seen:
                seen.add(name.casefold())
                names.append(name)
        self.dismiss(names)

    def action_cancel(self) -> None:
        self.dismiss(None)


class GameScreen(ModalScreen[None]):
    """Ajustes del modo juego (mantener layout mientras se detecta un juego)."""

    BINDINGS = [Binding("escape", "close", "Cerrar")]

    CSS = """
    GameScreen {
        align: center middle;
        background: #000000 60%;
    }
    #game-box {
        width: 68;
        max-width: 92%;
        height: auto;
        border: round #4a4a4a;
        background: #141414;
        padding: 1 2;
    }
    #game-title {
        height: 1;
        color: #9a9a9a;
        text-style: bold;
        margin-bottom: 1;
    }
    #game-list {
        height: auto;
        max-height: 8;
        background: #141414;
        border: none;
    }
    #game-list > .option-list--option {
        color: #c8c8c8;
        padding: 0 1;
    }
    #game-list > .option-list--option-highlighted {
        background: #303030;
        color: #ffffff;
        text-style: bold;
    }
    #game-hint {
        height: 1;
        color: #6f6f6f;
        margin-top: 1;
    }
    """

    def __init__(self, owner: "KeylayoutApp") -> None:
        super().__init__()
        self.owner = owner

    def compose(self) -> ComposeResult:
        with Container(id="game-box"):
            yield Static("MODO JUEGO", id="game-title")
            yield OptionList(id="game-list", markup=False)
            yield Static("Enter: cambiar   Esc: cerrar", id="game-hint")

    def on_mount(self) -> None:
        self._refresh()
        self.query_one("#game-list", OptionList).focus()

    def _refresh(self, keep: int = 0) -> None:
        cfg = self.owner.config
        option_list = self.query_one("#game-list", OptionList)
        option_list.clear_options()
        option_list.add_option(
            Option(
                f"Modo juego: {'activado' if cfg.game_enabled else 'desactivado'}",
                id="toggle_enabled",
            )
        )
        option_list.add_option(
            Option(
                f"Layout de juego: {cfg.game_layout} — {xkb.description(cfg.game_layout)}",
                id="pick_layout",
            )
        )
        option_list.add_option(
            Option(
                f"Bloquear cambios mientras juega: {'sí' if cfg.game_lock else 'no'}",
                id="toggle_lock",
            )
        )
        option_list.add_option(
            Option(
                f"Restaurar al cerrar el juego: {'sí' if cfg.game_restore else 'no'}",
                id="toggle_restore",
            )
        )
        names = ", ".join(cfg.game_process_names) or "(ninguno)"
        option_list.add_option(
            Option(f"Procesos manuales (cualquier juego/app): {names}", id="edit_processes")
        )
        option_list.highlighted = max(0, min(keep, 4))

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id != "game-list" or not event.option.id:
            return
        action = event.option.id
        if action == "toggle_enabled":
            self.owner.toggle_game_enabled()
            self._refresh(0)
        elif action == "toggle_lock":
            self.owner.toggle_game_lock()
            self._refresh(2)
        elif action == "toggle_restore":
            self.owner.toggle_game_restore()
            self._refresh(3)
        elif action == "pick_layout":
            self.owner.push_screen(CatalogScreen(set()), self._on_layout_picked)
        elif action == "edit_processes":
            self.owner.push_screen(
                ProcessNamesScreen(list(self.owner.config.game_process_names)),
                self._on_process_names,
            )

    def _on_layout_picked(self, spec: str | None) -> None:
        if spec:
            self.owner.set_game_layout(spec)
            self._refresh(1)

    def _on_process_names(self, names: list[str] | None) -> None:
        if names is not None:
            self.owner.set_game_process_names(names)
            self._refresh(4)

    def action_close(self) -> None:
        self.dismiss(None)


class KeylayoutApp(App[None]):
    TITLE = "keylayout"
    SUB_TITLE = ""
    ENABLE_COMMAND_PALETTE = False

    CSS = """
    Screen {
        layout: vertical;
        background: #0f0f0f;
        color: #d6d6d6;
    }
    #topbar {
        height: 1;
        background: #1a1a1a;
        color: #a8a8a8;
        padding: 0 1;
    }
    #topbar .brand {
        color: #ffffff;
        text-style: bold;
    }
    Footer {
        height: 1;
        background: #1a1a1a;
        color: #9c9c9c;
    }
    Footer FooterKey {
        background: #1a1a1a;
    }
    Footer FooterKey .footer-key--key {
        background: #2a2a2a;
        color: #d0d0d0;
        text-style: bold;
    }
    Footer FooterKey .footer-key--description {
        background: #1a1a1a;
        color: #8a8a8a;
    }
    Footer FooterKey.-command-palette {
        display: none;
    }
    #body {
        height: 1fr;
        padding: 0 1;
    }
    .panel {
        width: 1fr;
        height: 1fr;
        margin: 1 0 0 0;
        border: round #3c3c3c;
        background: #121212;
        padding: 0 0;
    }
    .panel:focus-within {
        border: round #6e6e6e;
    }
    .panel-title {
        height: 1;
        color: #8f8f8f;
        text-style: bold;
        padding: 0 1;
        background: #181818;
    }
    .panel-hint {
        height: 1;
        color: #7a7a7a;
        padding: 0 1;
    }
    OptionList {
        height: 1fr;
        background: #121212;
        border: none;
        padding: 0;
        scrollbar-size-vertical: 1;
        scrollbar-color: #3a3a3a;
        scrollbar-background: #141414;
    }
    OptionList > .option-list--option {
        color: #cccccc;
        padding: 0 1;
    }
    OptionList > .option-list--option-highlighted {
        background: #242424;
        color: #c4c4c4;
    }
    OptionList:focus > .option-list--option-highlighted {
        background: #343434;
        color: #ffffff;
        text-style: bold;
    }
    OptionList:focus {
        border: none;
    }
    #status {
        height: 1;
        margin: 0 1;
        padding: 0 1;
        background: #1a1a1a;
        color: #a6a6a6;
    }
    """

    BINDINGS = [
        Binding("a", "assign", "Asignar"),
        Binding("x", "unassign", "Quitar"),
        Binding("n", "add_layout", "Añadir distribución"),
        Binding("d", "remove_layout", "Quitar distribución"),
        Binding("g", "game_settings", "Juego"),
        Binding("r", "refresh", "Recargar"),
        Binding("q", "quit", "Salir"),
    ]

    def __init__(self, config_file: Path | None = None, backend: Backend | None = None) -> None:
        super().__init__()
        self.config_file = config_file or config_path()
        self._injected_backend = backend
        self.config = Config()
        self.backend: Backend | None = None
        self.backend_ok = False
        self.state: LayoutState | None = None
        self.keyboards: list[Keyboard] = []
        #: Distribuciones mostradas (config.enabled_layouts, o las del compositor si aún no hay config).
        self.layouts: list[str] = []
        self.detected_game = None

    # -- carga -----------------------------------------------------------
    def _load_all(self) -> None:
        try:
            self.config = Config.load(self.config_file)
        except Exception as exc:
            self.config = Config()
            self._error(f"No se pudo leer la config: {exc}")
        try:
            self.backend = self._injected_backend or detect_backend(self.config.backend)
            self.backend_ok = self.backend.available()
            self.state = self.backend.state() if self.backend_ok else None
        except BackendError as exc:
            self.backend = None
            self.backend_ok = False
            self.state = None
            self._last_error = str(exc)
        self.layouts = self._compute_layouts()
        try:
            self.detected_game = detect_game(self.config.game_process_names)
        except Exception:
            self.detected_game = None
        self.keyboards = enumerate_keyboards()

    def _compute_layouts(self) -> list[str]:
        if self.config.enabled_layouts:
            return self.config.effective_layouts()
        if self.state:
            inferred = [xkb.code_for_name(n) or n for n in self.state.names]
            if (
                self.config.game_enabled
                and self.config.game_layout not in inferred
                and xkb.is_valid_spec(self.config.game_layout)
            ):
                inferred.append(self.config.game_layout)
            return inferred
        return self.config.effective_layouts() if self.config.game_enabled else []

    def _seed_enabled(self) -> None:
        """Al primer cambio, fija en la config las distribuciones que se estaban mostrando."""
        if not self.config.enabled_layouts:
            self.config.enabled_layouts = list(self.layouts)

    # -- refresco de widgets ----------------------------------------------
    def _refresh_subtitle(self) -> None:
        backend_txt = self.backend.name if self.backend and self.backend_ok else "sin compositor"
        n = len(self.keyboards)
        if self.config.game_enabled:
            game_txt = f"juego: {self.config.game_layout}"
            if self.detected_game is not None:
                game_txt += f" [activo: {self.detected_game.label}]"
        else:
            game_txt = "juego: off"
        text = (
            f" keylayout  ·  {backend_txt}  ·  {n} teclado{'s' if n != 1 else ''}"
            f"  ·  {game_txt}  ·  daemon: {daemon_status()}  ·  v{__version__}"
        )
        self.query_one("#topbar", Static).update(text)

    def _refresh_keyboards(self, keep: int | None = None) -> None:
        widget = self.query_one("#keyboards", OptionList)
        widget.clear_options()
        if not self.keyboards:
            widget.add_option(Option("(sin teclados detectados)", id=PLACEHOLDER_ID, disabled=True))
        else:
            for kb in self.keyboards:
                assigned = self.config.assignments.get(kb.name)
                label = f" {assigned}" if assigned else " sin asignar"
                widget.add_option(Option(f"{kb.name}  →{label}", id=kb.name))
        if keep is not None and self.keyboards:
            widget.highlighted = max(0, min(keep, len(self.keyboards) - 1))
        elif self.keyboards and widget.highlighted is None:
            widget.highlighted = 0

    def _active_code(self) -> str | None:
        if not self.state or self.state.current_name is None:
            return None
        return xkb.code_for_name(self.state.current_name) or self.state.current_name

    def _refresh_layouts(self, keep: int | None = None) -> None:
        widget = self.query_one("#layouts", OptionList)
        widget.clear_options()
        if not self.layouts:
            widget.add_option(Option("(sin distribuciones cargadas)", id=PLACEHOLDER_ID, disabled=True))
        else:
            active = self._active_code()
            for code in self.layouts:
                marker = "●" if code == active else " "
                desc = xkb.description(code)
                widget.add_option(Option(f" {marker} {code:<20} {desc}", id=code))
        if keep is not None and self.layouts:
            widget.highlighted = max(0, min(keep, len(self.layouts) - 1))
        elif self.layouts and widget.highlighted is None:
            widget.highlighted = 0

    def _set_status(self, message: str, error: bool = False) -> None:
        status = self.query_one("#status", Static)
        status.update(escape(message))
        status.styles.color = "#d98c8c" if error else "#a6a6a6"

    def _error(self, message: str) -> None:
        self._set_status(message, error=True)

    # -- acciones sobre el backend ----------------------------------------
    def _apply_enabled_layouts(self) -> str | None:
        """Manda la lista de distribuciones al compositor. Devuelve error o None."""
        if self.backend is None or not self.backend_ok:
            return "compositor no disponible"
        try:
            self.backend.ensure_layouts(self.config.effective_layouts())
            self.state = self.backend.state()
            return None
        except BackendError as exc:
            return str(exc)

    def _save_config(self) -> bool:
        try:
            self.config.save(self.config_file)
            return True
        except OSError as exc:
            self._error(f"No se pudo guardar {self.config_file}: {exc}")
            return False

    # -- selección --------------------------------------------------------
    def _selected_keyboard(self) -> Keyboard | None:
        widget = self.query_one("#keyboards", OptionList)
        idx = widget.highlighted
        if idx is None or idx < 0 or idx >= len(self.keyboards):
            return None
        return self.keyboards[idx]

    def _selected_layout(self) -> str | None:
        widget = self.query_one("#layouts", OptionList)
        idx = widget.highlighted
        if idx is None or not self.layouts or idx < 0 or idx >= len(self.layouts):
            return None
        return self.layouts[idx]

    # -- ciclo de vida ----------------------------------------------------
    def compose(self) -> ComposeResult:
        yield Static("", id="topbar")
        with Horizontal(id="body"):
            with Vertical(classes="panel", id="kb-panel"):
                yield Static("TECLADOS", classes="panel-title")
                yield OptionList(id="keyboards", markup=False)
                yield Static("Enter: pasar a distribuciones", classes="panel-hint")
            with Vertical(classes="panel", id="lay-panel"):
                yield Static("DISTRIBUCIONES", classes="panel-title")
                yield OptionList(id="layouts", markup=False)
                yield Static("n: añadir variante (Dvorak…) · d: quitar", classes="panel-hint")
        yield Static("", id="status")
        yield Footer()

    def on_mount(self) -> None:
        self._load_all()
        self._refresh_keyboards()
        self._refresh_layouts()
        self._refresh_subtitle()
        self.query_one("#keyboards", OptionList).focus()
        if not self.backend_ok:
            detail = getattr(self, "_last_error", "el compositor no está disponible")
            self._set_status(f"Sin compositor: {detail}. Se puede configurar y guardar igual.", error=True)
        elif not self.layouts:
            self._set_status("Sin distribuciones cargadas: pulsa n para añadir una del catálogo XKB.")
        else:
            shown_path = str(self.config_file)
            home = str(Path.home())
            if shown_path.startswith(home):
                shown_path = "~" + shown_path[len(home):]
            n_assigned = len(self.config.assignments)
            self._set_status(
                f"Config: {shown_path} · {n_assigned} de {len(self.keyboards)} teclados asignados"
            )

    # -- eventos de las listas --------------------------------------------
    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id == "keyboards":
            self.query_one("#layouts", OptionList).focus()
        elif event.option_list.id == "layouts":
            self.action_assign()

    # -- acciones ---------------------------------------------------------
    def action_assign(self) -> None:
        kb = self._selected_keyboard()
        layout = self._selected_layout()
        if kb is None:
            self.query_one("#keyboards", OptionList).focus()
            self._error("Selecciona primero un teclado.")
            return
        if layout is None:
            self.query_one("#layouts", OptionList).focus()
            self._error("No hay distribuciones disponibles; pulsa n para añadir una.")
            return
        self._seed_enabled()
        changed_enabled = layout not in self.config.enabled_layouts
        if changed_enabled:
            self.config.enabled_layouts.append(layout)
        self.config.assignments[kb.name] = layout
        if not self._save_config():
            return
        problems: list[str] = []
        if changed_enabled and self.backend_ok:
            err = self._apply_enabled_layouts()
            if err:
                problems.append(err)
        if self.backend_ok and self.backend is not None:
            try:
                self.backend.switch_to(layout)
                self.state = self.backend.state()
            except BackendError as exc:
                problems.append(str(exc))
        self._refresh_keyboards(self.query_one("#keyboards", OptionList).highlighted)
        self._refresh_layouts(self.query_one("#layouts", OptionList).highlighted)
        msg = f"Asignado: {kb.name} → {layout} ({xkb.description(layout)}). Guardado."
        if problems:
            self._set_status(f"{msg} Aviso del compositor: {'; '.join(problems)}", error=True)
        else:
            self._set_status(msg)

    def action_unassign(self) -> None:
        kb = self._selected_keyboard()
        if kb is None:
            self._error("Selecciona un teclado.")
            return
        if kb.name not in self.config.assignments:
            self._set_status(f"{kb.name} no tiene distribución asignada.")
            return
        del self.config.assignments[kb.name]
        if self._save_config():
            self._refresh_keyboards(self.query_one("#keyboards", OptionList).highlighted)
            self._set_status(f"{kb.name} quedó sin asignar (no cambiará la distribución).")

    def action_add_layout(self) -> None:
        existing = set(self.layouts)
        self.push_screen(CatalogScreen(existing), self._on_catalog_picked)

    def _on_catalog_picked(self, code: str | None) -> None:
        if not code:
            return
        self._seed_enabled()
        if code in self.config.enabled_layouts:
            self._set_status(f"{code} ya está en la lista.")
            return
        self.config.enabled_layouts.append(code)
        if not self._save_config():
            return
        err = self._apply_enabled_layouts() if self.backend_ok else "compositor no disponible"
        self.layouts = self._compute_layouts()
        if err:
            self._error(
                f"Añadida {code} ({xkb.description(code)}) a la config, pero el compositor no la cargó: {err}"
            )
        else:
            self._set_status(f"Añadida {code} ({xkb.description(code)}) y cargada en el compositor.")
        self._refresh_layouts(len(self.layouts) - 1)
        self.query_one("#layouts", OptionList).focus()

    def action_remove_layout(self) -> None:
        code = self._selected_layout()
        if code is None:
            self._error("Selecciona una distribución.")
            return
        users = [name for name, assigned in self.config.assignments.items() if assigned == code]
        if users:
            self._error(
                f"{code} está asignada a: {', '.join(users)}. Quítala de esos teclados con x primero."
            )
            return
        if self.config.game_enabled and code == self.config.game_layout:
            self._error(
                f"{code} es el layout del modo juego. Cámbialo con g antes de quitarlo."
            )
            return
        self._seed_enabled()
        self.config.enabled_layouts = [c for c in self.config.enabled_layouts if c != code]
        if not self._save_config():
            return
        err = self._apply_enabled_layouts() if self.backend_ok else None
        self.layouts = self._compute_layouts()
        self._refresh_layouts(self.query_one("#layouts", OptionList).highlighted)
        if err:
            self._error(f"Quitada {code} de la config, pero el compositor avisó: {err}")
        else:
            self._set_status(f"Quitada {code} de las distribuciones cargadas.")

    # -- modo juego -------------------------------------------------------
    def action_game_settings(self) -> None:
        self.push_screen(GameScreen(self))

    def toggle_game_enabled(self) -> None:
        if not self.config.game_enabled:
            self._seed_enabled()
        self.config.game_enabled = not self.config.game_enabled
        self._game_changed(
            "Modo juego activado." if self.config.game_enabled else "Modo juego desactivado."
        )

    def toggle_game_lock(self) -> None:
        self.config.game_lock = not self.config.game_lock
        if self._save_config():
            self._refresh_subtitle()
            self._set_status(
                f"Bloqueo en juego: {'sí' if self.config.game_lock else 'no'}."
            )

    def toggle_game_restore(self) -> None:
        self.config.game_restore = not self.config.game_restore
        if self._save_config():
            self._refresh_subtitle()
            self._set_status(
                f"Restaurar al cerrar el juego: {'sí' if self.config.game_restore else 'no'}."
            )

    def set_game_layout(self, spec: str) -> None:
        spec = xkb.normalize_spec(spec)
        if not spec or not xkb.is_valid_spec(spec):
            self._error(f"Distribución no válida: {spec!r}")
            return
        self._seed_enabled()
        if spec not in self.config.enabled_layouts:
            self.config.enabled_layouts.append(spec)
        self.config.game_layout = spec
        self._game_changed(f"Layout de juego: {spec} — {xkb.description(spec)}.")

    def set_game_process_names(self, names: list[str]) -> None:
        self.config.game_process_names = list(names)
        if not self._save_config():
            return
        try:
            self.detected_game = detect_game(self.config.game_process_names)
        except Exception:
            self.detected_game = None
        self._refresh_subtitle()
        cleaned = self.config.game_process_names
        self._set_status(
            "Procesos de juego: " + (", ".join(cleaned) if cleaned else "(ninguno)")
        )

    def _game_changed(self, message: str) -> None:
        if not self._save_config():
            return
        err = self._apply_enabled_layouts() if self.backend_ok else None
        self.layouts = self._compute_layouts()
        self._refresh_layouts(self.query_one("#layouts", OptionList).highlighted)
        self._refresh_subtitle()
        if err:
            self._error(f"{message} Aviso del compositor: {err}")
        else:
            self._set_status(message)

    def action_refresh(self) -> None:
        kb_idx = self.query_one("#keyboards", OptionList).highlighted
        lay_idx = self.query_one("#layouts", OptionList).highlighted
        self._load_all()
        self._refresh_keyboards(kb_idx)
        self._refresh_layouts(lay_idx)
        self._refresh_subtitle()
        if self.backend_ok:
            self._set_status("Recargado: config, teclados y compositor.")
        else:
            self._error("Recargado. Sin compositor disponible; se puede configurar y guardar igual.")


def run_tui(config_file: Path | None = None) -> None:
    KeylayoutApp(config_file=config_file).run()