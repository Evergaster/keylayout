<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/logo/logo-light.svg">
    <img src="assets/logo/logo-light.svg" alt="keylayout" width="420">
  </picture>
</p>

# keylayout

**Una distribución de teclado para cada teclado físico.** Si tienes el portátil en
Dvorak y el teclado externo en latinoamericano, `keylayout` cambia la
distribución sola según cuál estés escribiendo. También mantiene un layout fijo
mientras juegas y lo restaura al salir.

Funciona en Linux con Wayland y los compositores **Umbriel 1.1.x** y **labwc**
(por ahora; la arquitectura está lista para otros entornos).

## Capturas

![TUI de keylayout](capturas/keylayout-tui.png)

![Catálogo XKB con variantes](capturas/keylayout-catalogo.png)

![Modo juego](capturas/keylayout-modo-juego.png)

## Qué hace

- Lista tus teclados reales y te deja asignarles una distribución o variante
  (latam, us, Dvorak, Colemak, Workman, nodeadkeys, etc.).
- Al escribir en un teclado cambia a su distribución automáticamente.
- **Modo juego**: detecta juegos de Steam, Heroic/umu, Lutris, Epic, GOG y
  cualquier proceso que añadas a mano (`sober`, `factorio`, `obs`…), mantiene un
  layout fijo y lo restaura al cerrar.
- No toca los archivos de configuración del compositor: en Umbriel usa ajustes
  de runtime y en labwc un override aparte (`environment.d/90-keylayout.env`),
  que quita al detenerse.

## Requisitos

- Linux **x86_64** con glibc.
- Sesión Wayland con **Umbriel 1.1.x** (comando `umbriel` disponible) o
  **labwc** (probado en 0.20.x; necesita el proceso `labwc` de la sesión).
- Tu usuario en el grupo `input` para leer los teclados
  (comprueba con `id -nG`; si no aparece: `sudo usermod -aG input $USER` y vuelve
  a iniciar sesión).

## Instalación

### Script remoto (recomendado)

No necesita Python ni el repositorio: descarga los binarios del
[release v0.2.0](https://github.com/Evergaster/keylayout/releases/tag/v0.2.0).

```fish
curl -fsSL https://raw.githubusercontent.com/Evergaster/keylayout/main/install.sh | sh
```

El instalador verifica el SHA256, instala `keylayout` y `keylayoutd` en
`~/.local/bin`, coloca el servicio de usuario en `~/.config/systemd/user/` y
activa `keylayoutd`. Si algo falta (grupo `input`, PATH) te lo avisa.

Variables opcionales: `KEYLAYOUT_VERSION=0.2.0`, `KEYLAYOUT_PREFIX=/ruta/bin`,
`KEYLAYOUT_NO_SYSTEMD=1`.

### Manual

1. Descarga del [release v0.2.0](https://github.com/Evergaster/keylayout/releases/tag/v0.2.0)
   `keylayout-0.2.0-linux-x86_64.tar.gz` y `SHA256SUMS`.
2. Verifica y extrae:
   ```fish
   sha256sum -c SHA256SUMS
   tar -xzf keylayout-0.2.0-linux-x86_64.tar.gz
   ```
3. Instala binarios y servicio:
   ```fish
   mkdir -p ~/.local/bin ~/.config/systemd/user
   install -m 755 keylayout-0.2.0-linux-x86_64/keylayout ~/.local/bin/keylayout
   install -m 755 keylayout-0.2.0-linux-x86_64/keylayoutd ~/.local/bin/keylayoutd
   install -m 644 keylayout-0.2.0-linux-x86_64/systemd/keylayoutd.service ~/.config/systemd/user/keylayoutd.service
   systemctl --user daemon-reload
   systemctl --user enable --now keylayoutd
   ```

Si instalas el binario en otra ruta, edita `ExecStart=` del servicio.

## Uso

### TUI

```fish
keylayout
```

| Tecla | Acción |
|---|---|
| ↑/↓ | moverte en la lista |
| Enter | en TECLADOS pasa a DISTRIBUCIONES; en DISTRIBUCIONES asigna |
| a | asigna la distribución seleccionada al teclado seleccionado |
| x | quita la asignación del teclado |
| n | abre el catálogo XKB (filtra por nombre o código; incluye variantes como `latam(dvorak)`) |
| d | quita la distribución seleccionada (si no está asignada) |
| g | ajustes del modo juego: activar, layout, bloqueo, restauración y procesos manuales |
| r | recarga config, teclados y estado del compositor |
| q | salir |

Al asignar se guarda la configuración y se aplica de inmediato. La barra
superior muestra el backend, el número de teclados, el layout de juego y si el
daemon está activo.

### Daemon

El daemon `keylayoutd` se inicia con tu sesión (servicio de usuario) y queda en
segundo plano. Para revisarlo:

```fish
systemctl --user status keylayoutd
journalctl --user -u keylayoutd -f
keylayoutd --print-devices
```

## Configuración

Todo se edita desde la TUI. El archivo es `~/.config/keylayout/config.toml`:

```toml
[backend]
active = "auto"            # auto | umbriel | labwc

[daemon]
ignore_modifiers = true    # Alt+Shift manual no dispara cambio de teclado

[layouts]
enabled = ["latam", "latam(dvorak)"]  # distribuciones cargadas (base o base(variante))

[keyboards]
"AT Translated Set 2 keyboard" = "latam(dvorak)"
"BY Tech Gaming Keyboard" = "latam"

[game]
enabled = true
layout = "latam"          # layout fijo mientras hay un juego (p. ej. "us")
lock = true               # ignora cambios por teclado y reimpone el layout
restore = true            # vuelve al layout anterior al cerrar el juego
process_names = [         # procesos manuales (juegos o apps)
    "sober",
]
```

Las distribuciones se escriben como `base` o `base(variante)`: `latam`,
`us`, `latam(dvorak)`, `us(colemak)`, `es(nodeadkeys)`…

## Modo juego

Actívalo o ajústalo con `g` en la TUI. Al detectar un juego:

1. Guarda el layout activo y cambia a `[game].layout`.
2. Mientras juegas, si `lock = true`, ignora los cambios hechos con los teclados
   y reimpone el layout del juego si se cambió con Alt+Shift.
3. Al cerrar el juego espera 4 s y, si `restore = true`, vuelve al layout
   anterior.

Detección:

- **Steam**: automática (scope del juego o `SteamAppId`).
- **Heroic / Lutris / Epic / GOG**: automática cuando se lanzan con umu/Proton o
  cuelgan de esos lanzadores.
- **Cualquier juego o app**: añádela en `g` → «Procesos manuales» separando por
  comas, p. ej. `sober, factorio, obs`. Coincide con el nombre de proceso o del
  binario, sin distinguir mayúsculas.

En el journal verás `juego detectado: …`, `layout de juego aplicado: …`,
`juego cerrado: …` y `layout restaurado: …`.

## Problemas comunes

- **No cambia el layout al escribir en otro teclado**: comprueba que el teclado
  tiene una distribución asignada (TUI), que `keylayoutd` está activo
  (`systemctl --user status keylayoutd`) y que tu usuario está en `input`.
- **Un juego no se detecta**: mientras corre, `ps -eo comm,args | grep -i nombre`
  y añade a «Procesos manuales» lo que salga en `COMM`.
- **La primera tecla en el otro teclado sale con el layout anterior**: es
  normal; el cambio se aplica tras leer la pulsación; las siguientes ya salen
  bien.
- **Umbriel ignora el layout**: debe tener `input.keyboard.track_layout = "global"`
  (es el valor por defecto).
- **En labwc todos los teclados comparten la distribución**: labwc/wlroots usan
  un solo keymap (grupo de teclados), así que keylayout solo cambia la
  distribución global según el teclado que escribe; no hay una por teclado a la
  vez. El cambio se aplica releyendo `~/.config/labwc/environment.d/90-keylayout.env`
  y mandando SIGHUP (`labwc --reconfigure`), o sea que labwc recarga su config
  (rc.xml, tema) en cada cambio de teclado. La distribución activa se deduce del
  archivo: si cambias de layout con un atajo de labwc (`XKB_DEFAULT_OPTIONS=grp:…`)
  keylayout no se entera hasta la siguiente tecla.
- **Dos teclados con el mismo nombre exacto** comparten asignación.

## Desinstalar

```fish
systemctl --user disable --now keylayoutd
rm -f ~/.config/systemd/user/keylayoutd.service
systemctl --user daemon-reload
rm -f ~/.local/bin/keylayout ~/.local/bin/keylayoutd
rm -rf ~/.config/keylayout
```

## Desarrollo

Instalación desde fuente, tests, cómo añadir otros compositores, arquitectura
interna y cómo compilar el release: [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencia

MIT — ver [LICENSE](LICENSE).
