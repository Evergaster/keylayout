# Logo de keylayout

## Concepto

Una **tecla** (cuadrado redondeado) con una **tilde recortada**: la misma tecla con
dos lecturas. La tilde es a la vez el acento de la Ñ (latam/es) y la onda de
cambio entre estados; el recorte real (evenodd) deja ver el fondo, así que el
símbolo funciona en cualquier color y a un color.

## Archivos

| Archivo | Uso |
|---|---|
| `logo-light.svg` / `logo-dark.svg` | Lockup horizontal (símbolo + wordmark) para el README: `-light` = tinta oscura sobre fondo claro, `-dark` = tinta clara sobre fondo oscuro. |
| `logo-light.png` / `logo-dark.png` | Mismo lockup a 1200 px de ancho, fondo transparente. |
| `symbol.svg` / `symbol.png` | Símbolo solo (256 / 512 px), tinta `#111111`. |
| `icon-background-light.svg` / `-dark.svg` | **Icono para segundo plano** (bandeja/barra/daemon): solo el símbolo en un color, sin wordmark ni fondo. `-light` para paneles claros, `-dark` para paneles oscuros. |
| `icon-small-light.svg` / `-dark.svg` | Corte para 16/22/24 px: la tecla va más llena y la onda mide 36 px de grosor (en vez de 28) para no cerrarse al reducir. |
| `iconos/icon-background-{light,dark}-{16,22,24,32,48,64,128,256}.png` | Set PNG del icono de fondo; 16–24 px salen del corte `icon-small`, 32–256 px del maestro. |
| `conceptos/` | Exploración previa (tres direcciones iniciales y pruebas). No se usa en el README. |

## Color y tipografía

- Tinta clara: `#111111` (versiones `-light`, para fondos claros).
- Tinta oscura: `#EDEDED` (versiones `-dark`, para fondos oscuros).
- Un solo color por versión, sin degradados ni sombras; el fondo es transparente.
- Wordmark: **Maple Mono NF Bold** (SIL Open Font License 1.1), convertido a
  contornos (`<path>`, sin `<text>`); no se requiere la fuente para usar los SVG.
- Tamaño mínimo recomendado: 16 px para el icono de fondo (usar `icon-small`),
  24 px para el wordmark.

## Regenerar

```fish
cd ~/Proyectos/keylayout
.venv/bin/python scripts/generar_logo.py
# PNGs (requiere rsvg-convert):
RSVG=~/.hermes/cache/scratch/rsvg/usr/bin/rsvg-convert
for theme in light dark; do
  for s in 16 22 24; do $RSVG -w $s -h $s -o assets/logo/iconos/icon-background-$theme-$s.png assets/logo/icon-small-$theme.svg; end
  for s in 32 48 64 128 256; do $RSVG -w $s -h $s -o assets/logo/iconos/icon-background-$theme-$s.png assets/logo/icon-background-$theme.svg; end
  $RSVG -w 1200 -o assets/logo/logo-$theme.png assets/logo/logo-$theme.svg
end
```

Uso en el README:

```html
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/logo/logo-light.svg">
    <img src="assets/logo/logo-light.svg" alt="keylayout" width="420">
  </picture>
</p>
```
