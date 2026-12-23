"""Teclados físicos vía /sys/class/input + lectura cruda de evdev (sin dependencias C)."""

from __future__ import annotations

import glob
import os
import selectors
import struct
from dataclasses import dataclass, field

EV_KEY = 1

# Códigos de teclas modificadoras puras: pulsarlas solas no dispara cambio de layout.
MODIFIER_KEYCODES = frozenset({
    29,   # KEY_LEFTCTRL
    42,   # KEY_LEFTSHIFT
    54,   # KEY_RIGHTSHIFT
    56,   # KEY_LEFTALT
    97,   # KEY_RIGHTCTRL
    100,  # KEY_RIGHTALT
    125,  # KEY_LEFTMETA
    126,  # KEY_RIGHTMETA
})

# Teclas que debe tener un dispositivo para considerarlo teclado de escritura.
_REQUIRED_KEYS = (30, 44, 57, 28)  # A, Z, SPACE, ENTER

# struct input_event (x86_64): timeval(16) + type(H) + code(H) + value(i) = 24 bytes
EVENT_STRUCT = struct.Struct("<qqHHi")
EVENT_SIZE = EVENT_STRUCT.size


@dataclass(frozen=True)
class Keyboard:
    name: str
    event_paths: tuple[str, ...]
    vendor: str = ""
    product: str = ""
    phys: str = ""

    @property
    def id(self) -> str:
        return self.name


def _read_text(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return None


def _capability_words(path: str) -> list[int]:
    text = _read_text(path)
    if not text:
        return []
    words: list[int] = []
    for part in text.split():
        try:
            words.append(int(part, 16))
        except ValueError:
            pass
    return words


def _has_key(words: list[int], keycode: int) -> bool:
    # sysfs imprime la máscara de mayor a menor palabra; el bit 0..63 es la última.
    if not words:
        return False
    word_index = len(words) - 1 - (keycode // 64)
    if word_index < 0:
        return False
    return bool((words[word_index] >> (keycode % 64)) & 1)


def _is_virtual(device_path: str) -> bool:
    real = os.path.realpath(device_path)
    return real.startswith("/sys/devices/virtual/")


def enumerate_keyboards(include_virtual: bool = False) -> list[Keyboard]:
    """Teclados con teclas de escritura, agrupados por nombre exacto de dispositivo.

    Varias interfaces del mismo teclado (p. ej. la del teclado y la de controles
    multimedia) comparten nombre y se agrupan en un solo Keyboard con todos sus
    nodos /dev/input/event*.
    """
    entries: dict[str, Keyboard] = {}
    paths = sorted(
        glob.glob("/sys/class/input/event*"),
        key=lambda p: int(p.rsplit("event", 1)[-1]) if p.rsplit("event", 1)[-1].isdigit() else 0,
    )
    for sys_path in paths:
        device_dir = os.path.join(sys_path, "device")
        name = _read_text(os.path.join(device_dir, "name"))
        if not name:
            continue
        if not include_virtual and _is_virtual(device_dir):
            continue
        words = _capability_words(os.path.join(device_dir, "capabilities", "key"))
        if not all(_has_key(words, k) for k in _REQUIRED_KEYS):
            continue
        event_node = f"/dev/input/{os.path.basename(sys_path)}"
        vendor = _read_text(os.path.join(device_dir, "id", "vendor")) or ""
        product = _read_text(os.path.join(device_dir, "id", "product")) or ""
        phys = _read_text(os.path.join(device_dir, "phys")) or ""
        if name in entries:
            prev = entries[name]
            entries[name] = Keyboard(
                name=name,
                event_paths=(*prev.event_paths, event_node),
                vendor=prev.vendor or vendor,
                product=prev.product or product,
                phys=prev.phys or phys,
            )
        else:
            entries[name] = Keyboard(
                name=name,
                event_paths=(event_node,),
                vendor=vendor,
                product=product,
                phys=phys,
            )
    return sorted(entries.values(), key=lambda k: k.name.casefold())


def decode_events(data: bytes) -> list[tuple[int, int, int]]:
    """bytes crudos de un /dev/input/eventX -> [(type, code, value), …]."""
    events: list[tuple[int, int, int]] = []
    for offset in range(0, len(data) - EVENT_SIZE + 1, EVENT_SIZE):
        _sec, _usec, ev_type, code, value = EVENT_STRUCT.unpack_from(data, offset)
        events.append((ev_type, code, value))
    return events


@dataclass
class _OpenDevice:
    path: str
    name: str
    fd: int


@dataclass
class EventReader:
    """Abre los nodos evdev de los teclados y entrega sus eventos listos."""

    selector: selectors.BaseSelector = field(default_factory=selectors.DefaultSelector)
    devices: dict[str, _OpenDevice] = field(default_factory=dict)  # fd str -> device

    def sync(self, keyboards: list[Keyboard]) -> None:
        """Abre nodos nuevos y cierra los que ya no existen."""
        wanted: dict[str, str] = {}
        for kb in keyboards:
            for path in kb.event_paths:
                wanted[path] = kb.name
        # cerrar los que desaparecieron
        for path, dev in list(self.devices.items()):
            if path not in wanted:
                self._close(dev)
                self.devices.pop(path, None)
        # abrir los nuevos
        for path, name in wanted.items():
            if path in self.devices:
                self.devices[path].name = name
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError:
                continue
            dev = _OpenDevice(path=path, name=name, fd=fd)
            try:
                self.selector.register(fd, selectors.EVENT_READ, dev)
            except (OSError, ValueError):
                os.close(fd)
                continue
            self.devices[path] = dev

    def _close(self, dev: _OpenDevice) -> None:
        try:
            self.selector.unregister(dev.fd)
        except (KeyError, ValueError):
            pass
        try:
            os.close(dev.fd)
        except OSError:
            pass

    def read_ready(self, timeout: float = 1.0) -> list[tuple[str, int, int, int]]:
        """Espera hasta `timeout` y devuelve [(nombre, type, code, value), …]."""
        out: list[tuple[str, int, int, int]] = []
        for key, _mask in self.selector.select(timeout):
            dev: _OpenDevice = key.data
            try:
                data = os.read(dev.fd, EVENT_SIZE * 64)
            except BlockingIOError:
                continue
            except OSError:
                # dispositivo desconectado: se cerrará en el siguiente sync()
                continue
            if not data:
                continue
            for ev_type, code, value in decode_events(data):
                out.append((dev.name, ev_type, code, value))
        return out

    def close(self) -> None:
        for dev in self.devices.values():
            self._close(dev)
        self.devices.clear()
        try:
            self.selector.close()
        except Exception:
            pass
