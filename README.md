<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/logo/logo-light.svg">
    <img src="assets/logo/logo-light.svg" alt="keylayout" width="420">
  </picture>
</p>

# keylayout

Distribución de teclado **por teclado físico**: cada teclado tiene su layout y la
distribución cambia sola según cuál estés usando. Incluye una TUI (Textual) para
configurarlo y un daemon (`keylayoutd`) que escucha los eventos de teclado.

Primer backend: **Umbriel 1.1.0** (compositor Wayland). La arquitectura deja un
`Backend` abstracto para añadir después Sway, Hyprland, GNOME, KDE, X11…

## Cómo funciona

- La TUI (`keylayout`) lista los teclados físicos detectados en
  `/dev/input/event*` (vía `/sys/class/input`, sin dependencias C) y las
  distribuciones/variantes disponibles (catálogo XKB completo: Dvorak, Colemak,
  Workman, nodeadkeys, intl… con `n`, filtrando por nombre o código).
- Asignas un layout XKB a cada teclado y se guarda en
  `~/.config/keylayout/config.toml`.
- El daemon lee los eventos `EV_KEY` de los teclados (solo pulsaciones
  iniciales; ignora soltar, autorrepetición y modificadores puros como Alt+Shift)
  y, en cuanto escribes en un teclado, pide al compositor su layout.
- **Modo juego**: mientras detecta un juego (Steam, Heroic/umu, Lutris, Epic,
  GOG o procesos configurados) mantiene un layout fijo (`[game].layout`, por
  defecto `latam`), ignora los cambios por teclado y restaura el layout anterior
  al cerrarse (ver [Modo juego](#modo-juego)).
- En Umbriel 1.1.0 la única acción IPC de layout es `keyboard-layout-next`
  (`keyboard-layout-set` aún no existe en estable), así que el backend carga las
  distribuciones con `umbriel config set input.keyboard.layout '"latam,us,…"'` y
  `input.keyboard.variant '"dvorak,,…"'` (overrides de runtime: **no tocan los
  archivos del usuario**) y cicla con `keyboard-layout-next` hasta el índice
  objetivo, verificando el resultado. Al apagar el daemon los quita (`config unset`).

## Uso

```fish
keylayout                 # TUI (q para salir)
keylayoutd --print-devices
journalctl --user -u keylayoutd -f
```

TUI:

| Tecla | Acción |
|---|---|
| ↑/↓ | moverte en la lista |
| Enter | en TECLADOS pasa a DISTRIBUCIONES; en DISTRIBUCIONES asigna |
| a | asigna la distribución seleccionada al teclado seleccionado |
| x | quita la asignación del teclado |
| n | abre el catálogo XKB (filtrable, incluye variantes como `latam(dvorak)`) |
| d | quita la distribución seleccionada (si no está asignada) |
| g | ajustes del modo juego: activar, layout, bloqueo, restauración y procesos manuales |
| r | recarga config, teclados y estado del compositor |
| q | salir |

Al asignar se guarda la config y se aplica ya en el compositor.

## Capturas

![TUI de keylayout](capturas/keylayout-tui.png)

![Catálogo XKB con variantes](capturas/keylayout-catalogo.png)

![Modo juego](capturas/keylayout-modo-juego.png)

## Archivos

- `~/.config/keylayout/config.toml` — configuración (se edita desde la TUI):
  ```toml
  [backend]
  active = "auto"            # auto | umbriel

  [daemon]
  ignore_modifiers = true    # Alt+Shift manual no dispara cambio

  [layouts]
  enabled = ["latam", "latam(dvorak)"]  # specs XKB: base o base(variante)

  [keyboards]
  "AT Translated Set 2 keyboard" = "latam(dvorak)"
  "BY Tech Gaming Keyboard" = "latam"

  [game]
  enabled = true
  layout = "latam"          # layout fijo mientras hay un juego (p. ej. "us")
  lock = true               # ignora cambios por teclado y reimpone el layout
  restore = true            # vuelve al layout anterior al cerrar el juego
  process_names = []        # procesos manuales (juegos o apps): ["sober", "factorio"]
  ```
- `systemd/keylayoutd.service` — servicio de usuario (se instala en
  `~/.config/systemd/user/keylayoutd.service`, `WantedBy=default.target`).
- `scripts/captura.py` — genera las capturas SVG/PNG de la TUI sin tocar el
  compositor (backend falso).

## Requisitos

- Python ≥ 3.11 (venv en `.venv`, creado con `uv`), `textual`, `tomli-w`.
- Usuario en el grupo `input` para leer `/dev/input/event*`
  (`id` debe mostrar `input`; si no: `sudo usermod -aG input $USER` y re-login).
- Binario `umbriel` en PATH y sesión de Umbriel viva (el daemon tolera arrancar
  antes que el compositor: reintenta cada 2 s y se reconecta si cae).

## Instalación

Binarios autocontenidos para **Linux x86_64** (no requieren Python ni el
repositorio): [release v0.1.0](https://github.com/Evergaster/keylayout/releases/tag/v0.1.0).

### Script remoto (recomendado)

```fish
curl -fsSL https://raw.githubusercontent.com/Evergaster/keylayout/main/install.sh | sh
```

Descarga el tarball de la release, verifica su SHA256, instala `keylayout` y
`keylayoutd` en `~/.local/bin`, coloca `keylayoutd.service` en
`~/.config/systemd/user/` y activa el daemon. Avisa si tu usuario no está en el
grupo `input`. Variables opcionales: `KEYLAYOUT_VERSION=0.1.0`,
`KEYLAYOUT_PREFIX=/ruta/bin`, `KEYLAYOUT_NO_SYSTEMD=1`.

### Manual

1. Descarga del [release](https://github.com/Evergaster/keylayout/releases/tag/v0.1.0)
   `keylayout-0.1.0-linux-x86_64.tar.gz` y `SHA256SUMS`.
2. Verifica y extrae:
   ```fish
   sha256sum -c SHA256SUMS
   tar -xzf keylayout-0.1.0-linux-x86_64.tar.gz
   ```
3. Instala binarios y servicio:
   ```fish
   mkdir -p ~/.local/bin ~/.config/systemd/user
   install -m 755 keylayout-0.1.0-linux-x86_64/keylayout ~/.local/bin/keylayout
   install -m 755 keylayout-0.1.0-linux-x86_64/keylayoutd ~/.local/bin/keylayoutd
   install -m 644 keylayout-0.1.0-linux-x86_64/systemd/keylayoutd.service ~/.config/systemd/user/keylayoutd.service
   systemctl --user daemon-reload
   systemctl --user enable --now keylayoutd
   ```
4. Si `id -nG` no muestra `input`: `sudo usermod -aG input $USER` y vuelve a
   iniciar sesión.

### Desde fuente (desarrollo)

```fish
git clone https://github.com/Evergaster/keylayout.git
cd keylayout
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e .
mkdir -p ~/.local/bin
ln -sf "$PWD/.venv/bin/keylayout"  ~/.local/bin/keylayout
ln -sf "$PWD/.venv/bin/keylayoutd" ~/.local/bin/keylayoutd
install -Dm644 systemd/keylayoutd.service ~/.config/systemd/user/keylayoutd.service
systemctl --user daemon-reload
systemctl --user enable --now keylayoutd
```

### Compilar el release

```fish
uv pip install --python .venv/bin/python pyinstaller
scripts/build_release.sh            # versión de pyproject.toml
gh release create v0.1.0 dist/release/keylayout-0.1.0-linux-x86_64.tar.gz dist/release/SHA256SUMS --title v0.1.0 --target main
```

Genera `dist/release/keylayout-<ver>-linux-x86_64.tar.gz` (binarios PyInstaller
onefile + `systemd/` + README + LICENSE) y `SHA256SUMS`.

## Tests

```fish
.venv/bin/python -m pytest -q
```

- `test_daemon.py`: lógica de cambio por eventos evdev (pulsación, release,
  repeat, modificadores, errores, dry-run) con backend falso.
- `test_umbriel.py`: backend de Umbriel contra un CLI falso (ensure_layouts,
  ciclado con wrap, verificación de índice, release).
- `test_app.py`: TUI real con `App.run_test()` y `Pilot` (asignar, Enter,
  catálogo, quitar, sin compositor).
- `test_config.py`, `test_devices.py`, `test_xkb.py`.

## Añadir otro entorno

1. Crea `src/keylayout/backends/<entorno>.py` heredando de `Backend`
   (`available`, `state`, `ensure_layouts`, `switch_to`, opcional `release`).
2. Regístralo en `backends/__init__.py` → `REGISTRY`.
3. `detect_backend("auto")` decide por variables de entorno; en la config se
   puede forzar con `[backend] active = "<nombre>"`.

P. ej. para Sway sería `swaymsg input type:keyboard xkb_switch_layout <n>`;
para X11, `setxkbmap`; para Hyprland, `hyprctl switchxkblayout`.

## Modo juego

El daemon revisa `/proc` cada 2 s y detecta un juego por cualquiera de estas vías:

- **Steam**: scope `app-steam-app<appid>-<pid>.scope` que crea `steam-launch-wrapper`,
  o variables `SteamAppId`/`SteamGameId` en un proceso que no es del cliente.
- **Heroic / Lutris / Epic / GOG (umu)**: variables `GAMEID` + `STORE`/`PROTONPATH`
  (los juegos lanzados con umu/Proton), o procesos `wine`/`proton`/`umu-run`
  colgando de `heroic`, `lutris`, `EpicGamesLauncher`, `bottles`, `gog-galaxy`…
- **Procesos manuales (cualquiera)**: lista configurable `process_names`; sirve
  para juegos nativos o cualquier app que el usuario quiera (coincide con `comm`
  o basename del ejecutable, sin distinguir mayúsculas). Se edita desde la TUI
  con `g` → «Procesos manuales», p. ej. `sober, factorio, obs`.

Comportamiento:

1. Al detectar juego guarda el layout activo y cambia a `[game].layout`
   (se añade solo a las distribuciones cargadas aunque no esté en `[layouts]`).
2. Mientras dura, si `lock = true`, ignora los eventos de los teclados y
   reimpone `[game].layout` cada segundo si se cambió con Alt+Shift u otra vía.
3. Cuando el juego desaparece espera 4 s de gracia (transiciones de procesos) y,
   si `restore = true`, vuelve al layout que había antes.
4. En la TUI, `g` abre los ajustes del modo juego (incluye editar la lista de
   procesos manuales: cualquier juego o app, p. ej. `sober, factorio, obs`) y la
   barra superior muestra
   `juego: <layout>` (y `[activo: <juego>]` si hay uno corriendo).
5. Registro en journal: `juego detectado: …`, `layout de juego aplicado: …`,
   `juego cerrado: …`, `layout restaurado: …`.

## Logo

El logo y el icono de segundo plano (bandeja/daemon) están en `assets/logo/`:
`logo-light.svg` / `logo-dark.svg` para el README, `icon-background-light.svg` /
`icon-background-dark.svg` en un color, y el set PNG de 16–256 px en
`assets/logo/iconos/`. Detalle, concepto y cómo regenerarlos: `assets/logo/LEEME.md`.

## Limitaciones conocidas

- La primera tecla pulsada en el otro teclado puede salir con el layout
  anterior (el cambio se aplica tras leer el evento y hablar por IPC); las
  siguientes ya salen bien.
- Backend disponible: solo Umbriel 1.1.x (la interfaz `Backend` está lista para
  añadir otros).
- Teclados con el mismo nombre exacto comparten asignación.
- `input.keyboard.track_layout` de Umbriel debe ser `global` (por defecto).
- La detección de juegos de launchers distintos de Steam es heurística
  (variables umu/Proton o árbol de procesos); si un juego no se detecta, añade su
  proceso a `[game].process_names`.
