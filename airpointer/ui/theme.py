"""Colours and widgets shared by every screen.

Orange always means the pointing hand and blue the gesturing hand, as in the proposal slides.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QScreen
from PyQt6.QtWidgets import QLabel, QPushButton

from .. import gestures as g
from ..hands import BONES, INDEX_TIP

PAPER, CARD, INK, MUTED, LINE = "#F6F4F0", "#FFFDF9", "#12182B", "#5A6276", "#DCD8D0"
ORANGE, ORANGE_DARK, BLUE, RED = "#FF7A3D", "#B8431A", "#2F6BD8", "#B3261E"
FONT = "Microsoft JhengHei UI" if sys.platform == "win32" else "PingFang TC"

GESTURE_NAMES = {g.NONE: "待命", g.LEFT: "左鍵", g.RIGHT: "右鍵", g.SCROLL: "滾動", g.FIST: "鎖定"}

STYLE = f"""
* {{ font-family: "{FONT}"; font-size: 14px; color: {INK}; }}
QMainWindow, QDialog, QWidget#page {{ background: {PAPER}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QLabel[role="title"] {{ font-size: 20px; font-weight: 700; }}
QLabel[role="section"] {{ font-size: 15px; font-weight: 700; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="error"] {{ color: {RED}; }}
QPushButton {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 6px; padding: 8px 16px; }}
QPushButton:hover {{ border-color: {INK}; }}
QPushButton:focus {{ border: 2px solid {BLUE}; padding: 7px 15px; }}
QPushButton:disabled {{ color: #A5A8B0; background: {PAPER}; }}
QPushButton[role="primary"] {{ background: {INK}; color: white; border-color: {INK}; font-weight: 700; }}
QPushButton[role="primary"]:hover {{ background: #2A3350; }}
QPushButton[role="primary"]:disabled {{ background: #B9BBC3; border-color: #B9BBC3; color: white; }}
QTabWidget::pane {{ border: none; border-top: 1px solid {LINE}; }}
QTabBar::tab {{ padding: 10px 18px; color: {MUTED}; border-bottom: 3px solid transparent; }}
QTabBar::tab:selected {{ color: {INK}; font-weight: 700; border-bottom-color: {ORANGE}; }}
QLineEdit, QComboBox, QPlainTextEdit {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 6px; padding: 6px 8px; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {BLUE}; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{(Path(__file__).parent / "chevron.svg").as_posix()}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {CARD}; selection-background-color: {LINE}; selection-color: {INK}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; border: none; }}
QScrollBar::handle:vertical {{ background: #C4C0B8; border-radius: 4px; min-height: 32px; margin: 0 1px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QTableCornerButton::section {{ background: {PAPER}; border: none; border-bottom: 1px solid {LINE}; }}
QTableWidget {{ background: {CARD}; border: 1px solid {LINE}; gridline-color: {LINE}; }}
QHeaderView::section {{ background: {PAPER}; border: none; border-bottom: 1px solid {LINE}; padding: 8px; color: {MUTED}; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {INK}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px; background: {INK}; }}
QSlider::handle:horizontal:focus {{ background: {BLUE}; }}
"""


def apply(app) -> None:
    """Style the application. The design is light only, so system dark mode must not leak in."""
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyleSheet(STYLE)


def font(size: int, bold: bool = False) -> QFont:
    f = QFont(FONT)
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def label(text: str = "", role: str = "", wrap: bool = True) -> QLabel:
    w = QLabel(text)
    w.setProperty("role", role)
    w.setWordWrap(wrap)
    return w


def button(text: str, action=None, role: str = "") -> QPushButton:
    w = QPushButton(text)
    w.setProperty("role", role)
    if action:
        w.clicked.connect(lambda: action())
    return w


def gesture_name(gesture: str, dragging: bool = False) -> str:
    if dragging:
        return "拖曳"
    if gesture.startswith(g.CUSTOM):
        return gesture[len(g.CUSTOM):]
    return GESTURE_NAMES[gesture]


def screens() -> list[QScreen]:
    return QGuiApplication.screens()


def screen_rect(screen: QScreen) -> tuple[int, int, int, int]:
    """Screen rectangle in the coordinates the OS mouse API uses."""
    r = screen.geometry()
    # Windows places the cursor in physical pixels, macOS in points. Qt reports sizes in
    # scaled units but keeps each screen's origin in native ones.
    k = screen.devicePixelRatio() if sys.platform == "win32" else 1.0
    return r.x(), r.y(), round(r.width() * k), round(r.height() * k)


def draw_camera(p: QPainter, area: QRectF, snap, radius: float = 10) -> None:
    """The whole camera image fitted into the area, with both hand skeletons on top."""
    h, w = snap.image.shape[:2]
    image = QImage(snap.image.data, w, h, snap.image.strides[0], QImage.Format.Format_BGR888)
    k = min(area.width() / w, area.height() / h)
    left, top = area.center().x() - w * k / 2, area.center().y() - h * k / 2
    dot = max(1.0, h * k / 160)            # marks shrink with the picture, down to thumbnails
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(left, top, w * k, h * k), radius, radius)
    p.setClipPath(clip)
    p.drawImage(QRectF(left, top, w * k, h * k), image)
    for hand, colour in ((snap.frame.helper, BLUE), (snap.frame.main, ORANGE)):
        if hand is None:
            continue
        pts = [QPointF(left + x * h * k, top + y * h * k) for x, y in hand.xy]
        p.setPen(QPen(QColor(colour), 1.2 * dot, cap=Qt.PenCapStyle.RoundCap))
        for a, b in BONES:
            p.drawLine(pts[a], pts[b])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        for q in pts:
            p.drawEllipse(q, dot, dot)
        if hand is snap.frame.main:
            p.setPen(QPen(QColor("white"), .8 * dot))
            p.setBrush(QColor(ORANGE))
            p.drawEllipse(pts[INDEX_TIP], 3.2 * dot, 3.2 * dot)
    p.restore()
