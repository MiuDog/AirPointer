"""Sends engine results to the operating system's mouse and keyboard."""
from __future__ import annotations

import sys
import time

from .engine import Frame

MODIFIERS = ("ctrl", "alt", "shift", "cmd")


def double_click_time() -> float:
    """How close two presses must be for the OS to call them a double click."""
    if sys.platform == "win32":
        import ctypes
        return ctypes.windll.user32.GetDoubleClickTime() / 1000
    return 0.5


def parse_keys(text: str) -> list:
    """'ctrl+shift+t' -> pynput keys. Raises ValueError for anything unknown."""
    from pynput.keyboard import Key, KeyCode
    names = {"win": "cmd", "meta": "cmd", "super": "cmd", "return": "enter", "escape": "esc", "del": "delete",
             "pgup": "page_up", "pgdown": "page_down", "control": "ctrl"}
    keys = []
    for part in text.lower().replace(" ", "").split("+"):
        part = names.get(part, part)
        if len(part) == 1:
            keys.append(KeyCode.from_char(part))
        elif part and hasattr(Key, part):
            keys.append(getattr(Key, part))
        else:
            raise ValueError(part)
    return keys


class SystemMouse:
    """Maps normalised positions onto one screen. rect is (left, top, width, height) in OS pixels."""

    YIELD_FOR = 1.0
    TOLERANCE = 4

    def __init__(self, rect: tuple[int, int, int, int], yield_to_mouse: bool = True):
        from pynput import keyboard, mouse
        self._mouse, self._keyboard = mouse.Controller(), keyboard.Controller()
        self._button = mouse.Button
        self.rect, self.yield_to_mouse = rect, yield_to_mouse
        self._placed: tuple[int, int] | None = None
        self._yield_until = 0.0
        self._down, self._last_down = False, 0.0

    @property
    def yielding(self) -> bool:
        return time.monotonic() < self._yield_until

    def apply(self, frame: Frame) -> None:
        # Releases come first: moving before letting go would turn every click into a tiny drag.
        for event in frame.events:
            if event.kind == "up":
                self.release()
        if self.yield_to_mouse and self._moved_by_user():
            self._yield_until = time.monotonic() + self.YIELD_FOR
            self.release()
        if self.yielding:
            self._placed = self._mouse.position        # keep watching, so continued use extends it
            return
        if frame.cursor is not None:
            left, top, width, height = self.rect
            self._mouse.position = (left + round(frame.cursor[0] * (width - 1)),
                                    top + round(frame.cursor[1] * (height - 1)))
            self._placed = self._mouse.position        # read back: the OS may round or clamp
        for event in frame.events:
            if event.kind == "down":
                self._press(event.amount)
            elif event.kind == "right":
                self._mouse.click(self._button.right)
            elif event.kind == "scroll":
                self._mouse.scroll(0, event.amount)
            elif event.kind == "hotkey":
                self._hotkey(event.keys)

    def _moved_by_user(self) -> bool:
        if self._placed is None:
            return False
        x, y = self._mouse.position
        return max(abs(x - self._placed[0]), abs(y - self._placed[1])) > self.TOLERANCE

    def _press(self, count: int) -> None:
        now = time.monotonic()
        # Two pinches can be slower than the OS allows. Then add the missing click ourselves.
        if count == 2 and now - self._last_down > double_click_time() * 0.95:
            self._mouse.click(self._button.left)
        self._mouse.press(self._button.left)
        self._down, self._last_down = True, now

    def _hotkey(self, text: str) -> None:
        try:
            keys = parse_keys(text)
        except ValueError:
            return
        pressed = []
        try:
            for key in keys:
                self._keyboard.press(key)
                pressed.append(key)
        finally:
            for key in reversed(pressed):
                self._keyboard.release(key)

    def release(self) -> None:
        if self._down:
            self._down = False
            self._mouse.release(self._button.left)

    def forget_position(self) -> None:
        """Call when control starts, so earlier mouse movement does not count as an override."""
        self._placed, self._yield_until = None, 0.0


class NullMouse:
    """Dry run: records what would have been sent."""

    yielding = False

    def __init__(self, *_):
        self.log: list = []

    def apply(self, frame: Frame) -> None:
        self.log += [(e.kind, e.amount or e.keys) for e in frame.events]

    def release(self) -> None:
        pass

    def forget_position(self) -> None:
        pass
