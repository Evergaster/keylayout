#!/usr/bin/env bash
# Construye los binarios autocontenidos (PyInstaller) y el tarball del release.
# Uso: scripts/build_release.sh [version]
# Requiere PyInstaller en el venv: uv pip install --python .venv/bin/python pyinstaller
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-.venv/bin/python}"
VERSION="${1:-$(sed -n 's/^version = "\([^"]*\)".*/\1/p' pyproject.toml | head -1)}"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64|amd64) ARCH=x86_64 ;;
  *) echo "Arquitectura no soportada para empaquetar: $ARCH" >&2; exit 1 ;;
esac

if ! "$PY" -m PyInstaller --version >/dev/null 2>&1; then
  echo "ERROR: falta PyInstaller: uv pip install --python $PY pyinstaller" >&2
  exit 1
fi

echo "Construyendo keylayout $VERSION…"
rm -rf build/pyinstaller dist/bin dist/release
mkdir -p build/pyinstaller

"$PY" -m PyInstaller --noconfirm --clean --onefile --log-level WARN \
  --name keylayout --paths src --collect-all textual \
  --distpath dist/bin --workpath build/pyinstaller/keylayout \
  --specpath build/pyinstaller packaging/keylayout_main.py

"$PY" -m PyInstaller --noconfirm --clean --onefile --log-level WARN \
  --name keylayoutd --paths src \
  --distpath dist/bin --workpath build/pyinstaller/keylayoutd \
  --specpath build/pyinstaller packaging/keylayoutd_main.py

NAME="keylayout-${VERSION}-linux-${ARCH}"
STAGE="dist/release/$NAME"
mkdir -p "$STAGE/systemd"
install -m 755 dist/bin/keylayout dist/bin/keylayoutd "$STAGE/"
install -m 644 systemd/keylayoutd.service "$STAGE/systemd/"
install -m 644 README.md LICENSE "$STAGE/"
tar -C dist/release -czf "dist/release/$NAME.tar.gz" "$NAME"
(cd dist/release && sha256sum "$NAME.tar.gz" > SHA256SUMS)

ls -lh "dist/release/$NAME.tar.gz" dist/release/SHA256SUMS
