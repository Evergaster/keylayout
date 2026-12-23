#!/bin/sh
# Instalador remoto de keylayout (binarios autocontenidos, sin Python).
#
# Uso:
#   curl -fsSL https://raw.githubusercontent.com/Evergaster/keylayout/main/install.sh | sh
#
# Variables opcionales:
#   KEYLAYOUT_VERSION=0.1.0     versión a instalar (tag v<version> en GitHub)
#   KEYLAYOUT_PREFIX=$HOME/.local/bin   dónde instalar los binarios
#   KEYLAYOUT_NO_SYSTEMD=1      no tocar systemd (solo copia los binarios)
set -eu

REPO="Evergaster/keylayout"
VERSION="${KEYLAYOUT_VERSION:-0.1.0}"
PREFIX="${KEYLAYOUT_PREFIX:-$HOME/.local/bin}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
UNIT_DIR="$CONFIG_HOME/systemd/user"
NO_SYSTEMD="${KEYLAYOUT_NO_SYSTEMD:-0}"
USER_NAME="$(id -un)"

if [ "$(uname -s)" != "Linux" ]; then
  echo "keylayout solo soporta Linux por ahora." >&2
  exit 1
fi

ARCH="$(uname -m)"
case "$ARCH" in
  x86_64|amd64) ARCH="x86_64" ;;
  *)
    echo "Arquitectura no soportada: $ARCH (solo x86_64 por ahora)." >&2
    exit 1
    ;;
esac

FILE="keylayout-${VERSION}-linux-${ARCH}.tar.gz"
BASE_URL="https://github.com/${REPO}/releases/download/v${VERSION}"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT INT TERM

download() {
  url="$1"
  dest="$2"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$url" -o "$dest"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$dest" "$url"
  else
    echo "Necesitas curl o wget para descargar el release." >&2
    exit 1
  fi
}

echo "Descargando keylayout v${VERSION} (${ARCH})…"
download "${BASE_URL}/${FILE}" "${TMP}/${FILE}"
download "${BASE_URL}/SHA256SUMS" "${TMP}/SHA256SUMS"

EXPECTED="$(awk -v f="$FILE" '$2 == f { print $1 }' "${TMP}/SHA256SUMS")"
if [ -z "$EXPECTED" ]; then
  echo "No se encontró el checksum de ${FILE} en SHA256SUMS." >&2
  exit 1
fi
ACTUAL="$(sha256sum "${TMP}/${FILE}" | awk '{ print $1 }')"
if [ "$ACTUAL" != "$EXPECTED" ]; then
  echo "ERROR: el checksum no coincide (posible descarga corrupta)." >&2
  echo "  esperado: $EXPECTED" >&2
  echo "  obtenido: $ACTUAL" >&2
  exit 1
fi
echo "Checksum SHA256 OK."

tar -xzf "${TMP}/${FILE}" -C "$TMP"
SRC="${TMP}/keylayout-${VERSION}-linux-${ARCH}"

mkdir -p "$PREFIX"
install -m 755 "${SRC}/keylayout" "${PREFIX}/keylayout"
install -m 755 "${SRC}/keylayoutd" "${PREFIX}/keylayoutd"

if [ "$NO_SYSTEMD" != "1" ] && command -v systemctl >/dev/null 2>&1; then
  mkdir -p "$UNIT_DIR"
  install -m 644 "${SRC}/systemd/keylayoutd.service" "${UNIT_DIR}/keylayoutd.service"
  if [ "$PREFIX" != "$HOME/.local/bin" ]; then
    sed -i "s|%h/.local/bin/keylayoutd|${PREFIX}/keylayoutd|" "${UNIT_DIR}/keylayoutd.service"
  fi
  systemctl --user daemon-reload 2>/dev/null || true
  if systemctl --user enable --now keylayoutd >/dev/null 2>&1; then
    echo "Daemon activado como servicio de usuario (keylayoutd)."
  else
    echo "Aviso: no se pudo activar keylayoutd con systemctl --user." >&2
    echo "Actívalo a mano: systemctl --user enable --now keylayoutd" >&2
  fi
else
  echo "Saltando systemd (KEYLAYOUT_NO_SYSTEMD=1 o sin systemctl)."
  echo "Para activar el daemon a mano copia systemd/keylayoutd.service a ${UNIT_DIR}/"
  echo "y ejecuta: systemctl --user daemon-reload && systemctl --user enable --now keylayoutd"
fi

if ! id -nG "$USER_NAME" 2>/dev/null | tr ' ' '\n' | grep -qx input; then
  echo
  echo "AVISO: '$USER_NAME' no está en el grupo 'input' (necesario para leer los teclados)."
  echo "Ejecuta: sudo usermod -aG input $USER_NAME"
  echo "y vuelve a iniciar sesión."
fi

case ":${PATH:-}:" in
  *":${PREFIX}:"*) ;;
  *)
    echo
    echo "AVISO: ${PREFIX} no está en tu PATH."
    echo "Añádelo a tu shell, p. ej.: set -U fish_user_paths ${PREFIX} \$fish_user_paths"
    ;;
esac

echo
echo "keylayout v${VERSION} instalado en ${PREFIX}"
echo "  TUI:    keylayout"
echo "  Daemon: systemctl --user status keylayoutd"
echo "  Logs:   journalctl --user -u keylayoutd -f"
