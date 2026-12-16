"""Records a custom gesture from the gesturing hand and ties it to a keyboard shortcut."""
from __future__ import annotations

import time

from PyQt6.QtCore import QRectF, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QComboBox, QDialog, QFormLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..gestures import make_template
from ..mouse import parse_keys
from .theme import LINE, button, draw_camera, label

SHORTCUTS = [("複製", "ctrl+c"), ("貼上", "ctrl+v"), ("復原", "ctrl+z"), ("切換視窗", "alt+tab"),
             ("下一頁", "page_down"), ("上一頁", "page_up"), ("播放或暫停", "media_play_pause")]
PROBLEMS = {
    "too_few": "沒有看到副手。請把副手放進畫面，再錄一次。",
    "unsteady": "手勢晃動太大。請固定姿勢，再錄一次。",
    "built_in": "這個手勢和內建手勢太像。請換一個姿勢。",
    "duplicate": "這個手勢和已有的自訂手勢太像。請換一個姿勢。",
}


class Preview(QWidget):
    def __init__(self, get_snapshot):
        super().__init__()
        self._get = get_snapshot
        self.setMinimumSize(480, 270)
        self._timer = QTimer(self, interval=33, timeout=self.update)
        self._timer.start()

    def paintEvent(self, _):
        p = QPainter(self)
        snap = self._get()
        area = QRectF(self.rect())
        if snap is None:
            p.fillRect(area, QColor(LINE))
        else:
            draw_camera(p, area, snap)


class GestureDialog(QDialog):
    COUNTDOWN, RECORD = 3.0, 1.5

    def __init__(self, worker, cfg, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新增自訂手勢")
        self.worker, self.cfg = worker, cfg
        self.template = None
        self.name = QLineEdit()
        self.name.setPlaceholderText("例如：三指")
        self.keys = QComboBox()
        self.keys.setEditable(True)
        for text, keys in SHORTCUTS:
            self.keys.addItem(f"{text}　{keys}", keys)
        self.status = label("錄製時請用副手擺好姿勢，維持不動約一秒半。", "muted")
        self.record = button("開始錄製", self._begin)
        self.save = button("儲存手勢", self._save, "primary")
        self.save.setEnabled(False)
        form = QFormLayout()
        form.addRow("名稱", self.name)
        form.addRow("快捷鍵", self.keys)
        row = QHBoxLayout()
        row.addWidget(self.record)
        row.addStretch()
        row.addWidget(button("取消", self.reject))
        row.addWidget(self.save)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)
        layout.addWidget(Preview(lambda: worker.latest), 1)
        layout.addWidget(self.status)
        layout.addLayout(form)
        layout.addLayout(row)
        self._timer = QTimer(self, interval=16, timeout=self._tick)

    def _begin(self) -> None:
        self.template, self._hands, self._last = None, [], 0
        self._began = time.perf_counter()
        self.record.setEnabled(False)
        self.save.setEnabled(False)
        self._timer.start()

    def _tick(self) -> None:
        elapsed = time.perf_counter() - self._began
        snap = self.worker.latest
        if elapsed < self.COUNTDOWN:
            self.status.setText(f"擺好姿勢，{int(self.COUNTDOWN - elapsed) + 1} 秒後開始錄製")
        elif elapsed < self.COUNTDOWN + self.RECORD:
            self.status.setText("錄製中，請保持不動")
            if snap and snap.number != self._last and snap.frame.helper:
                self._last = snap.number
                self._hands.append(snap.frame.helper)
        else:
            self._timer.stop()
            self.record.setEnabled(True)
            self.record.setText("重新錄製")
            try:
                self.template = make_template(self._hands, self.cfg)
                self.status.setText("錄好了。填好名稱和快捷鍵就能儲存。")
                self.save.setEnabled(True)
            except ValueError as e:
                self.status.setText(PROBLEMS[str(e)])

    def _save(self) -> None:
        name = self.name.text().strip()
        index = self.keys.findText(self.keys.currentText())
        keys = self.keys.itemData(index) if index >= 0 else self.keys.currentText().strip()
        if not name:
            self.status.setText("請填寫手勢名稱。")
        elif any(c["name"] == name for c in self.cfg.custom_gestures):
            self.status.setText("已經有同名的手勢，請換一個名稱。")
        else:
            try:
                parse_keys(keys)
            except ValueError:
                self.status.setText("看不懂這組快捷鍵。請用 ctrl+shift+t 這樣的格式。")
                return
            self.result_gesture = {"name": name, "keys": keys, "template": self.template}
            self.accept()
