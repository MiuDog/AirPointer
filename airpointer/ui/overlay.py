"""Small click-through badge beside the cursor: the feedback a physical button would give."""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QRectF, Qt
from PyQt6.QtGui import QColor, QCursor, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from .. import gestures as g
from .theme import BLUE, INK, ORANGE, font, gesture_name


class Overlay(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(190, 60)
        self._text, self._colour, self._filled = "", ORANGE, False

    def refresh(self, snap) -> None:
        if snap is None or not snap.active:
            self.hide()
            return
        f = snap.frame
        if snap.yielding:
            state = ("實體滑鼠優先", INK, False)
        elif f.locked:
            state = ("已鎖定", INK, True)
        elif f.main is None:
            state = ("看不到主手", INK, False)
        elif f.gesture != g.NONE:
            state = (gesture_name(f.gesture, f.dragging), BLUE, True)
        else:
            state = ("", ORANGE, False)
        if state != (self._text, self._colour, self._filled):
            self._text, self._colour, self._filled = state
            self.update()
        self.move(QCursor.pos() - QPoint(30, 30))
        if not self.isVisible():
            self.show()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(self._colour), 4 if self._filled else 2))
        p.drawEllipse(QRectF(12, 12, 36, 36))
        if self._text:
            p.setFont(font(13, True))
            width = p.fontMetrics().horizontalAdvance(self._text) + 20
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self._colour))
            p.drawRoundedRect(QRectF(56, 17, width, 26), 13, 13)
            p.setPen(QColor("white"))
            p.drawText(QRectF(56, 17, width, 26), Qt.AlignmentFlag.AlignCenter, self._text)
