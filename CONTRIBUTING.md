# Contribuir / desarrollo

Guía para trabajar en `keylayout` (la del usuario está en [README.md](README.md)).

## Instalación desde fuente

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

## Tests

```fish
.venv/bin/python -m pytest -q
```

- `test_daemon.py`: lógica de cambio por eventos evdev (pulsación, release,
  repeat, modificadores, errores, dry-run) y modo juego (lock/restore/disabled).
- `test_umbriel.py`: backend de Umbriel contra un CLI falso (layouts+variantes,
  ciclado con wrap, verificación de índice, release).
- `test_app.py`: TUI real con `App.run_test()`/`Pilot` (asignar, catálogo,
  modo juego, procesos manuales, sin compositor).
- `test_games.py`: detección de juegos con `/proc` sintético (Steam cgroup/env,
  umu, Epic w/ Wine, procesos manuales).
- `test_config.py`, `test_devices.py`, `test_xkb.py`.

## Arquitectura

```
src/keylayout/
  app.py        TUI (Textual) y modales (catálogo, modo juego, procesos)
  cli.py        entrypoint `keylayout`
  daemon.py     `keylayoutd`: evdev + backend + modo juego
  devices.py    teclados desde /sys/class/input y lectura cruda de /dev/input
  games.py      detección de juegos en /proc
  xkb.py        catálogo XKB (bases + variantes) y specs base(variante)
  config.py     config.toml y normalización
  backends/
    base.py     interfaz Backend
    umbriel.py  backend de Umbriel 1.1.x
```

- **Backend Umbriel**: Umbriel 1.1.0 no tiene IPC para fijar un índice de
  layout (`keyboard-layout-set` está en master, no en estable). Carga las
  distribuciones con `umbriel config set input.keyboard.layout '"latam,us,…"'` e
  `input.keyboard.variant '"dvorak,,…"'` (overrides de runtime: **no tocan los
  archivos del usuario**) y cicla con `umbriel msg keyboard-layout-next` hasta
  el índice objetivo, verificando `keyboard-layouts --json`. Al parar hace
  `config unset`.
- **Modo juego**: `detect_game()` en `games.py` revisa `/proc` cada 2 s:
  - scope `app-steam-app<id>-<pid>.scope` de `steam-launch-wrapper` o
    `SteamAppId`/`SteamGameId`;
  - `GAMEID` + `STORE`/`PROTONPATH` (umu/Proton) o procesos wine/proton colgando
    de `heroic`, `lutris`, `EpicGamesLauncher`, `bottles`, `gog-galaxy`;
  - `process_names` manuales (comm o basename, sin distinguir mayúsculas).
  El daemon guarda el layout previo, aplica `[game].layout`, ignora eventos si
  `lock`, reimpone cada segundo si hace falta, espera 4 s de gracia al
  desaparecer y restaura si `restore`.

## Añadir otro entorno

1. Crea `src/keylayout/backends/<entorno>.py` heredando de `Backend`
   (`available`, `state`, `ensure_layouts`, `switch_to`, opcional `release`).
2. Regístralo en `backends/__init__.py` → `REGISTRY`.
3. `detect_backend("auto")` decide por variables de entorno; en la config se
   puede forzar con `[backend] active = "<nombre>"`.

P. ej. para Sway sería `swaymsg input type:keyboard xkb_switch_layout <n>`;
para X11, `setxkbmap`; para Hyprland, `hyprctl switchxkblayout`.

## Compilar el release

```fish
uv pip install --python .venv/bin/python pyinstaller
scripts/build_release.sh            # versión de pyproject.toml
gh release create v0.1.0 dist/release/keylayout-0.1.0-linux-x86_64.tar.gz dist/release/SHA256SUMS --title v0.1.0 --target main
```

Genera `dist/release/keylayout-<ver>-linux-x86_64.tar.gz` (binarios PyInstaller
onefile de `keylayout` con `--collect-all textual` y `keylayoutd`, más
`systemd/`, README y LICENSE) y `SHA256SUMS`. El instalador remoto
(`install.sh`) descarga ese tarball, verifica el SHA256 e instala binarios y
servicio.

## Capturas y logo

- `scripts/captura.py` genera capturas SVG/PNG de la TUI con un backend falso,
  sin tocar el compositor.
- `scripts/generar_logo.py` regenera los SVG del logo; `assets/logo/LEEME.md`
  documenta concepto, colores, licencia de la fuente (Maple Mono NF, OFL) y
  cómo convertir los SVG a PNG.

## Limitaciones técnicas

- Solo backend Umbriel 1.1.x por ahora.
- Teclados con el mismo nombre exacto comparten asignación.
- `input.keyboard.track_layout` debe ser `global`.
- Solo layouts base y variantes de XKB (sin opciones/modelo por teclado).
- La detección de launchers distintos de Steam es heurística; `process_names`
  es el escape.
