"""Turns the gesturing hand's landmarks into a debounced gesture."""
from __future__ import annotations

import numpy as np

from .config import Config
from .hands import INDEX_TIP, MIDDLE_TIP, THUMB_TIP, Hand

NONE, LEFT, RIGHT, SCROLL, FIST = "none", "left", "right", "scroll", "fist"
CUSTOM = "custom:"           # followed by the gesture name

FOLDED, CURLED, STRAIGHT = 1.0, 1.15, 1.5
RELEASE_RATIO = 1.45         # a pinch opens at a wider distance than it closes, so it cannot flicker


def classify(hand: Hand, cfg: Config, current: str = NONE, custom: bool = True) -> str:
    """Gesture shown in a single frame. `current` is the active gesture, for hysteresis."""
    reach = {f: hand.reach(f) for f in ("index", "middle", "ring", "pinky")}

    # Fist first: there the thumb also lies close to the index and middle fingertips.
    thumb_in = min(hand.dist(THUMB_TIP, 6), hand.dist(THUMB_TIP, 10)) / hand.palm < 0.6
    if thumb_in and all(r < CURLED for r in reach.values()):
        return FIST

    # A thumb resting on a finger folded into the palm is not a pinch.
    folded = float("inf")
    pinches = {LEFT: hand.pinch(INDEX_TIP) if reach["index"] > FOLDED else folded,
               RIGHT: hand.pinch(MIDDLE_TIP) if reach["middle"] > FOLDED else folded}
    if current in pinches and pinches[current] < cfg.pinch_threshold * RELEASE_RATIO:
        return current
    nearest = min(pinches, key=pinches.get)
    if pinches[nearest] < cfg.pinch_threshold:
        return nearest

    together = hand.dist(INDEX_TIP, MIDDLE_TIP) / hand.palm < 0.5
    if (together and reach["index"] > STRAIGHT and reach["middle"] > STRAIGHT
            and reach["ring"] < 1.3 and reach["pinky"] < 1.3):
        return SCROLL

    if custom and cfg.custom_gestures:
        shape = hand.shape()
        score, name = min((template_distance(shape, g["template"]), g["name"]) for g in cfg.custom_gestures)
        if score < cfg.custom_threshold:
            return CUSTOM + name
    return NONE


def template_distance(shape: np.ndarray, template) -> float:
    """Mean landmark distance in palm lengths."""
    return float(np.mean(np.linalg.norm(shape - np.asarray(template), axis=1)))


def make_template(hands: list[Hand], cfg: Config) -> list:
    """Average recorded frames into a template. Raises ValueError with a reason code."""
    if len(hands) < 5:
        raise ValueError("too_few")
    shapes = np.array([h.shape() for h in hands])
    template = np.median(shapes, axis=0)
    if np.mean([template_distance(s, template) for s in shapes]) > cfg.custom_threshold / 2:
        raise ValueError("unsteady")
    built_in = sum(classify(h, cfg, custom=False) != NONE for h in hands)
    if built_in > len(hands) / 4:
        raise ValueError("built_in")
    if any(template_distance(template, g["template"]) < cfg.custom_threshold for g in cfg.custom_gestures):
        raise ValueError("duplicate")
    return template.round(4).tolist()


class GestureDebouncer:
    """A gesture starts after `enter_frames` matching frames and ends after `exit_frames` others.

    When the hand disappears mid-gesture the gesture survives for `lost_grace` seconds, so a
    dropped detection does not let go of something being dragged.
    """

    def __init__(self, cfg: Config, lost_grace: float = 0.3):
        self.cfg, self.lost_grace = cfg, lost_grace
        self.reset()

    def reset(self) -> None:
        self.current = NONE
        self._candidate, self._count, self._miss = NONE, 0, 0
        self._seen = -1e9
        self._blocked: dict[str, float] = {}

    @property
    def ending(self) -> bool:
        """The last frame no longer showed the current gesture: the fingers may be relaxing."""
        return self._miss > 0

    def update(self, hand: Hand | None, t: float) -> str:
        if hand is None:
            self._candidate, self._count = NONE, 0
            if t - self._seen > self.lost_grace:
                self._end(t)
            return self.current
        self._seen = t
        raw = classify(hand, self.cfg, self.current)
        if raw == self.current:
            self._candidate, self._count, self._miss = NONE, 0, 0
            return self.current
        self._count = self._count + 1 if raw == self._candidate else 1
        self._candidate = raw
        if self.current != NONE:
            self._miss += 1
            if self._miss >= self.cfg.exit_frames:
                self._end(t)
        elif raw != NONE and self._count >= self.cfg.enter_frames and t >= self._blocked.get(raw, -1e9):
            self.current, self._miss = raw, 0
        return self.current

    def _end(self, t: float) -> None:
        # Left pinches stay quick to repeat, otherwise double clicks would be impossible.
        if self.current == RIGHT or self.current.startswith(CUSTOM):
            self._blocked[self.current] = t + self.cfg.cooldown
        self.current, self._miss = NONE, 0
