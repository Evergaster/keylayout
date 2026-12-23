import struct

from keylayout.devices import (
    EVENT_SIZE,
    EVENT_STRUCT,
    MODIFIER_KEYCODES,
    _has_key,
    decode_events,
    enumerate_keyboards,
)


def test_decode_events():
    raw = EVENT_STRUCT.pack(0, 0, 1, 30, 1) + EVENT_STRUCT.pack(0, 0, 1, 30, 0)
    assert len(raw) == EVENT_SIZE * 2
    assert decode_events(raw) == [(1, 30, 1), (1, 30, 0)]


def test_decode_events_ignores_partial_tail():
    raw = EVENT_STRUCT.pack(1, 2, 4, 4, 0) + b"\x00\x01\x02"
    assert decode_events(raw) == [(4, 4, 0)]


def test_has_key_bit_ordering():
    # palabras sysfs de mayor a menor: bit 30 vive en la última palabra
    assert _has_key([0, 1 << 30], 30) is True
    assert _has_key([0, 1 << 30], 31) is False
    assert _has_key([1 << 1, 0], 64 + 1) is True
    assert _has_key([], 30) is False


def test_modifiers_include_alt_shift():
    assert {42, 54, 56, 100, 29, 97, 125, 126}.issubset(MODIFIER_KEYCODES)


def test_enumerate_keyboards_real_system_has_unique_names():
    keyboards = enumerate_keyboards()
    names = [k.name for k in keyboards]
    assert len(names) == len(set(names))
    for kb in keyboards:
        assert kb.event_paths
        assert all(p.startswith("/dev/input/event") for p in kb.event_paths)
