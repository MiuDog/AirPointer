"""Hand geometry, and deciding which detected hand points and which one gestures."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np

WRIST, THUMB_TIP = 0, 4
INDEX_MCP, INDEX_TIP = 5, 8
MIDDLE_MCP, MIDDLE_TIP = 9, 12
PINKY_MCP = 17
FINGERS = {"index": (5, 6, 8), "middle": (9, 10, 12), "ring": (13, 14, 16), "pinky": (17, 18, 20)}
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
         (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]


@dataclass
class Hand:
    """One detected hand in the mirrored image.

    xy is 21x2 with y in 0..1 and x in 0..(width/height), so distances are isotropic.
    side is the user's real hand, "Left" or "Right".
    """
    xy: np.ndarray
    side: str
    score: float

    def dist(self, a: int, b: int) -> float:
        return float(np.linalg.norm(self.xy[a] - self.xy[b]))

    @cached_property
    def palm(self) -> float:
        """Palm size. The larger of length and width, so tilting the hand matters less."""
        return max(self.dist(WRIST, MIDDLE_MCP), 1.3 * self.dist(INDEX_MCP, PINKY_MCP), 1e-6)

    def pinch(self, tip: int) -> float:
        return self.dist(THUMB_TIP, tip) / self.palm

    def reach(self, finger: str) -> float:
        """Wrist-to-tip over wrist-to-knuckle: about 1.8 straight, below 1 when curled."""
        mcp, _, tip = FINGERS[finger]
        return self.dist(tip, WRIST) / max(self.dist(mcp, WRIST), 1e-6)

    def pointer(self, ray_gain: float = 0.0) -> np.ndarray:
        """The point that drives the cursor: the fingertip, optionally pushed along the finger."""
        tip = self.xy[INDEX_TIP]
        return tip + ray_gain * (tip - self.xy[INDEX_MCP])

    def shape(self) -> np.ndarray:
        """Position- and size-independent landmarks, for custom gesture templates."""
        return (self.xy - self.xy[WRIST]) / self.palm


@dataclass
class _Track:
    position: np.ndarray
    right: float               # running belief that this is the user's right hand, 0..1
    seen: float


class RoleAssigner:
    """Splits hands into (pointing, gesturing).

    A single mislabelled frame would throw the cursor across the screen and could click
    there. As a safeguard each hand is followed by position, and its left/right label is
    averaged over about ten frames.
    """

    MAX_JUMP = 0.25
    FORGET_AFTER = 0.5
    RATE = 0.15

    def __init__(self):
        self._tracks: list[_Track] = []

    def reset(self) -> None:
        self._tracks.clear()

    def _match(self, hands: list[Hand]) -> list[_Track]:
        free, out = list(self._tracks), [None] * len(hands)
        pairs = sorted(((float(np.linalg.norm(h.xy[MIDDLE_MCP] - tr.position)), i, tr)
                        for i, h in enumerate(hands) for tr in free), key=lambda p: p[0])
        for d, i, tr in pairs:
            if d < self.MAX_JUMP and out[i] is None and any(tr is f for f in free):
                out[i] = tr
                free = [f for f in free if f is not tr]
        return out

    def assign(self, hands: list[Hand], dominant: str, t: float) -> tuple[Hand | None, Hand | None]:
        self._tracks = [tr for tr in self._tracks if t - tr.seen < self.FORGET_AFTER]
        hands = sorted(hands, key=lambda h: -h.score)[:2]
        tracks = self._match(hands)
        for i, h in enumerate(hands):
            belief = h.score if h.side == "Right" else 1 - h.score
            centre = h.xy[MIDDLE_MCP]
            if tracks[i] is None:
                tracks[i] = _Track(centre, belief, t)
                self._tracks.append(tracks[i])
            else:
                tr = tracks[i]
                tr.position, tr.seen = centre, t
                tr.right += self.RATE * (belief - tr.right)
        want = [tr.right if dominant == "Right" else 1 - tr.right for tr in tracks]
        if not hands:
            return None, None
        if len(hands) == 1:
            return (hands[0], None) if want[0] >= 0.5 else (None, hands[0])
        main = 0 if want[0] >= want[1] else 1
        return hands[main], hands[1 - main]
