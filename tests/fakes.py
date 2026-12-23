from __future__ import annotations

from typing import Sequence

from keylayout import xkb
from keylayout.backends.base import Backend, LayoutState


class FakeBackend(Backend):
    name = "fake"

    def __init__(self, layouts: Sequence[str] = ("latam", "us")) -> None:
        self.layouts = list(layouts)
        self.current_index = 0
        self.switches: list[str] = []
        self.ensured: list[list[str]] = []
        self.fail_next: str | None = None

    def available(self) -> bool:
        return True

    def state(self) -> LayoutState:
        return LayoutState(names=[xkb.description(c) for c in self.layouts], current_index=self.current_index)

    def ensure_layouts(self, codes: Sequence[str]) -> None:
        if self.fail_next:
            exc, self.fail_next = self.fail_next, None
            from keylayout.backends import BackendError

            raise BackendError(exc)
        self.layouts = list(codes)
        self.ensured.append(list(codes))
        if self.current_index >= len(self.layouts):
            self.current_index = 0

    def switch_to(self, code: str) -> bool:
        if code not in self.layouts:
            from keylayout.backends import BackendError

            raise BackendError(f"layout {code} not loaded")
        idx = self.layouts.index(code)
        self.switches.append(code)
        if idx == self.current_index:
            return False
        self.current_index = idx
        return True
