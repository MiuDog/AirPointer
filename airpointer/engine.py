"""Per-frame logic: hands in, cursor position and mouse events out. No camera, UI or OS calls."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from . import gestures as g
from .calibration import Calibration
from .config import Config
from .filters import CursorSmoother
from .hands import Hand, RoleAssigner


@dataclass
class Event:
    kind: str                  # down, up, right, scroll, hotkey
    amount: int = 0            # down: click count; scroll: notches, positive is up
    keys: str = ""


@dataclass
class Frame:
    """Result of one camera frame. cursor is normalised to 0..1, or None to leave it alone."""
    cursor: tuple[float, float] | None = None
    events: list[Event] = field(default_factory=list)
    gesture: str = g.NONE
    dragging: bool = False
    locked: bool = False
    main: Hand | None = None
    helper: Hand | None = None


class Engine:
    ANCHOR_DELAY = 0.1         # a pinch is recognised about this long after the fingers start closing
    GAP_RESET = 0.25
    SAME_SPOT = 0.06           # screen heights; a second click this close lands on the first one

    def __init__(self, cfg: Config, calibration: Calibration | None, aspect: float = 16 / 9):
        self.roles = RoleAssigner()
        self.configure(cfg, calibration, aspect)

    def configure(self, cfg: Config, calibration: Calibration | None, aspect: float) -> None:
        """Apply new settings. The caller must release() first if a button may be down."""
        self.cfg, self.calibration = cfg, calibration
        self._scale = np.array([aspect, 1.0])      # normalised -> screen-height units
        self.smoother = CursorSmoother(cfg.smoothing, cfg.dead_zone)
        self.debouncer = g.GestureDebouncer(cfg)
        self._reset_state()

    def _reset_state(self) -> None:
        self.locked = False
        self._button = False
        self._gesture = g.NONE
        self._history: deque = deque(maxlen=30)    # (t, position)
        self._frozen: np.ndarray | None = None
        self._pinch_start = self._last_click = self._last_main = -1e9
        self._last_click_pos: np.ndarray | None = None
        self._scroll_y, self._scroll_rest = None, 0.0

    def release(self) -> list[Event]:
        """Forget all state. Returns the event needed to let go of a held button."""
        events = [Event("up")] if self._button else []
        self._reset_state()
        self.debouncer.reset()
        self.smoother.reset()
        self.roles.reset()
        return events

    def process(self, hands: list[Hand], t: float) -> Frame:
        hands = [h for h in hands if h.score >= self.cfg.min_confidence]
        main, helper = self.roles.assign(hands, self.cfg.dominant_hand, t)
        out = Frame(main=main, helper=helper)

        position = self._point(main, t)
        previous, self._gesture = self._gesture, self.debouncer.update(helper, t)
        if self._gesture != previous:
            self._leave(previous, out, t)
            self._enter(self._gesture, out, t)
        if self._gesture == g.SCROLL and helper is not None:
            if self.debouncer.ending:
                self._scroll_y = None              # opening the fingers must not scroll
            else:
                self._scroll(helper, out)

        holding = self._gesture == g.LEFT and t - self._pinch_start >= self.cfg.hold_time
        if holding:
            self._frozen = None
        shown = self._frozen if self._frozen is not None else position
        if shown is not None and not self.locked:
            x, y = np.clip(shown / self._scale, 0, 1)
            out.cursor = (float(x), float(y))
        out.gesture, out.dragging, out.locked = self._gesture, holding, self.locked
        return out

    # -- pointing -----------------------------------------------------------------------------

    def _point(self, main: Hand | None, t: float) -> np.ndarray | None:
        if main is None or self.calibration is None:
            return None
        if t - self._last_main > self.GAP_RESET:
            self.smoother.reset()
            self._history.clear()
        self._last_main = t
        # Clamp before filtering, so overshooting an edge does not have to be unwound.
        target = np.clip(self.calibration.map(main.pointer(self.cfg.ray_gain)), 0, 1)
        position = self.smoother(target * self._scale, t)
        self._history.append((t, position))
        return position

    def _anchor(self, t: float) -> np.ndarray | None:
        """Where the cursor was when the fingers began to close, before the pinch disturbed it."""
        for when, position in reversed(self._history):
            if when <= t - self.ANCHOR_DELAY:
                return position
        return self._history[0][1] if self._history else None

    # -- gestures -----------------------------------------------------------------------------

    def _enter(self, gesture: str, out: Frame, t: float) -> None:
        if gesture == g.FIST:
            self.locked = not self.locked if self.cfg.fist_toggles else True
        elif self.locked:
            return                                  # locked means no mouse input at all
        elif gesture == g.LEFT:
            anchor, count = self._anchor(t), 1
            near = (anchor is not None and self._last_click_pos is not None
                    and np.linalg.norm(anchor - self._last_click_pos) < self.SAME_SPOT)
            if near and t - self._last_click < self.cfg.double_click_time:
                anchor, count = self._last_click_pos, 2
            self._frozen, self._pinch_start = anchor, t
            # A third quick pinch starts over instead of counting as another double click.
            self._last_click = t if count == 1 else -1e9
            self._last_click_pos = anchor
            self._button = True
            out.events.append(Event("down", amount=count))
        elif gesture == g.RIGHT:
            self._frozen = self._anchor(t)
            out.events.append(Event("right"))
        elif gesture == g.SCROLL:
            self._scroll_y, self._scroll_rest = None, 0.0
            self._frozen = self._anchor(t)          # keep scrolling the same pane
        elif gesture.startswith(g.CUSTOM):
            name = gesture[len(g.CUSTOM):]
            keys = next((c["keys"] for c in self.cfg.custom_gestures if c["name"] == name), "")
            if keys:
                out.events.append(Event("hotkey", keys=keys))

    def _leave(self, gesture: str, out: Frame, t: float) -> None:
        if gesture == g.FIST and not self.cfg.fist_toggles:
            self.locked = False
            self.smoother.reset()
        if self._button:
            self._button = False
            out.events.append(Event("up"))
        self._frozen = None

    def _scroll(self, helper: Hand, out: Frame) -> None:
        if self.locked:
            return
        y = float((helper.xy[8, 1] + helper.xy[12, 1]) / 2)
        if self._scroll_y is not None:
            travel = (self._scroll_y - y) / helper.palm          # positive when the hand rises
            if self.cfg.natural_scroll:
                travel = -travel
            self._scroll_rest += travel * self.cfg.scroll_speed
            notches = int(self._scroll_rest)                     # keep the fraction for later
            if notches:
                self._scroll_rest -= notches
                out.events.append(Event("scroll", amount=notches))
        self._scroll_y = y
