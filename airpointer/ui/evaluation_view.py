"""Evaluation tab, full-screen Fitts' law test, and the SUS questionnaire."""
from __future__ import annotations

import math
import random
import time
from datetime import datetime

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLineEdit,
                             QRadioButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..evaluation import CONDITIONS, DEVICES, SCENARIOS, SUS_QUESTIONS, TARGETS_PER_RING, Trial, ring, summarise
from .theme import INK, LINE, MUTED, ORANGE, PAPER, RED, button, font, label


class FittsView(QWidget):
    finished = pyqtSignal(list)          # trials; empty when cancelled

    def __init__(self, screen, participant: str, device: str, conditions=None):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("AirPointer 指向測試")
        self.setGeometry(screen.geometry())
        self.participant, self.device = participant, device
        self.session = datetime.now().isoformat(timespec="seconds")
        self.conditions = conditions or random.sample(CONDITIONS, len(CONDITIONS))
        self.trials: list[Trial] = []
        self._done = False
        self._missed = False
        self._load(0)

    def _load(self, index: int) -> None:
        self.index, self.step = index, 0
        self.distance, self.target_width = self.conditions[index]
        targets = ring(self.distance)
        self.targets = targets + targets[:1]       # the first click only starts the clock
        self._previous = None
        self.update()

    def _unit(self, pos) -> tuple[float, float]:
        """Widget position -> screen heights from the centre."""
        return (pos.x() - self.width() / 2) / self.height(), (pos.y() - self.height() / 2) / self.height()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._done:
            return
        now, (x, y) = time.perf_counter(), self._unit(e.position())
        tx, ty = self.targets[self.step]
        hit = math.hypot(x - tx, y - ty) <= self.target_width / 2
        self._missed = not hit
        if self.step == 0:
            if not hit:
                self.update()
                return
        else:
            px, py, since = self._previous
            self.trials.append(Trial(self.participant, self.device, self.session, self.distance, self.target_width,
                                     px, py, tx, ty, x, y, now - since, int(hit)))
        self._previous = (x, y, now)
        self.step += 1
        if self.step < len(self.targets):
            self.update()
        elif self.index + 1 < len(self.conditions):
            self._load(self.index + 1)
        else:
            self._end(self.trials)

    # Qt reports a fast second press as a double click; here it is just another press.
    mouseDoubleClickEvent = mousePressEvent

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self._end([])

    def _end(self, trials) -> None:
        if not self._done:
            self._done = True
            self.finished.emit(trials)
            self.close()

    def closeEvent(self, e):
        self._end([])
        super().closeEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(PAPER))
        h = self.height()
        r = self.target_width / 2 * h
        for i, (x, y) in enumerate(self.targets[:-1]):
            current = i == self.step % TARGETS_PER_RING
            p.setPen(QPen(Qt.PenStyle.NoPen) if current else QPen(QColor(LINE), 2))
            p.setBrush(QColor(ORANGE) if current else QColor(PAPER))
            p.drawEllipse(QPointF(self.width() / 2 + x * h, h / 2 + y * h), r, r)
        p.setFont(font(16))
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(0, 24, self.width(), 30), Qt.AlignmentFlag.AlignCenter,
                   f"{DEVICES[self.device]}　第 {self.index + 1} 組，共 {len(self.conditions)} 組"
                   "　　又快又準地點擊橘色圓點　　Esc 取消")
        if self.step == 0 or self._missed:
            p.setPen(QColor(INK if self.step == 0 else RED))
            p.drawText(QRectF(0, 56, self.width(), 30), Qt.AlignmentFlag.AlignCenter,
                       "點擊橘色圓點開始計時" if self.step == 0 else "剛才沒點中，請繼續下一個")


class SusDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("SUS 易用性問卷")
        self.resize(760, 640)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(14)
        grid.setColumnStretch(0, 1)
        for c, text in ((1, "非常不同意"), (5, "非常同意")):
            grid.addWidget(label(text, "muted", wrap=False), 0, c, Qt.AlignmentFlag.AlignCenter)
        self._groups = []
        for i, question in enumerate(SUS_QUESTIONS):
            grid.addWidget(label(f"{i + 1}. {question}"), i + 1, 0)
            group = QButtonGroup(self)
            for v in range(1, 6):
                b = QRadioButton(str(v))
                b.setAccessibleName(f"第 {i + 1} 題，{v} 分")
                group.addButton(b, v)
                grid.addWidget(b, i + 1, v, Qt.AlignmentFlag.AlignCenter)
            group.idClicked.connect(self._check)
            self._groups.append(group)
        self._save = button("儲存問卷", self.accept, "primary")
        self._save.setEnabled(False)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button("取消", self.reject))
        row.addWidget(self._save)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.addWidget(label("請依照剛才使用 AirPointer 的感受作答", "title"))
        layout.addLayout(grid, 1)
        layout.addLayout(row)

    def _check(self, *_):
        self._save.setEnabled(all(g.checkedId() > 0 for g in self._groups))

    @property
    def answers(self) -> list[int]:
        return [g.checkedId() for g in self._groups]


class EvaluationTab(QWidget):
    run_test = pyqtSignal(str, str)      # participant, device

    def __init__(self, results):
        super().__init__()
        self.results = results
        self._started: float | None = None
        self.participant = QLineEdit("P01")
        self.participant.setMaximumWidth(140)
        self.participant.setAccessibleName("受測者編號")
        self.message = label("", "muted")

        self.table = QTableWidget(2, 4)
        self.table.setHorizontalHeaderLabels(["移動時間", "錯誤率", "吞吐量", "點擊次數"])
        self.table.setVerticalHeaderLabels(list(DEVICES.values()))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setFixedHeight(120)
        self.sus = label("", wrap=False)

        self.task = QComboBox()
        self.task.addItems(SCENARIOS)
        self.task.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.device = QComboBox()
        for key, name in DEVICES.items():
            self.device.addItem(name, key)
        self.note = QLineEdit()
        self.note.setPlaceholderText("受測者的意見或觀察")
        self.start = button("開始計時", self._start)
        self.outcomes = [button(text, lambda t=text: self._stop(t)) for text in ("完成", "需協助", "失敗")]

        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(4, 18, 16, 18)
        box.setSpacing(12)
        box.addLayout(_row(label("受測者編號", wrap=False), self.participant))
        box.addWidget(self.message)
        box.addWidget(label("1. 指向測試（Fitts’ Law）", "section"))
        box.addWidget(label("同一位受測者兩種裝置都要測，先後順序請輪流對調。", "muted"))
        box.addLayout(_row(button("測試 AirPointer", lambda: self._run("airpointer"), "primary"),
                           button("測試滑鼠", lambda: self._run("mouse"))))
        box.addWidget(self.table)
        box.addSpacing(6)
        box.addWidget(label("2. SUS 問卷", "section"))
        box.addLayout(_row(button("填寫問卷", self._sus), self.sus))
        box.addSpacing(6)
        box.addWidget(label("3. 情境任務", "section"))
        box.addWidget(self.task)
        box.addLayout(_row(self.device, self.start))
        box.addWidget(self.note)
        box.addLayout(_row(*self.outcomes))
        box.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self._timer = QTimer(self, interval=100, timeout=self._tick)
        self._set_timing(False)
        self.refresh()

    def _who(self) -> str:
        """Participant id, or an empty string after asking for one."""
        who = self.participant.text().strip()
        if not who:
            self.message.setText("請先填寫受測者編號。")
        return who

    def _run(self, device: str) -> None:
        if who := self._who():
            self.run_test.emit(who, device)

    def _sus(self) -> None:
        if not (who := self._who()):
            return
        dialog = SusDialog(self)
        if dialog.exec():
            score = self.results.add_sus(who, dialog.answers)
            self.message.setText(f"已儲存 {who} 的問卷，SUS 分數 {score:.1f}。")
            self.refresh()

    def _set_timing(self, on: bool) -> None:
        for w in (self.participant, self.start, self.task, self.device):
            w.setEnabled(not on)
        for b in self.outcomes:
            b.setEnabled(on)

    def _start(self) -> None:
        if self._who():
            self._started = time.perf_counter()
            self._set_timing(True)
            self._timer.start()

    def _tick(self) -> None:
        self.message.setText(f"計時中 {time.perf_counter() - self._started:.1f} 秒")

    def _stop(self, outcome: str) -> None:
        seconds = time.perf_counter() - self._started
        self._timer.stop()
        self._set_timing(False)
        self.results.add_scenario(self.participant.text().strip(), self.task.currentText(),
                                  self.device.currentData(), seconds, outcome, self.note.text().strip())
        self.note.clear()
        self.message.setText(f"已記錄：{outcome}，{seconds:.1f} 秒。")

    def refresh(self) -> None:
        trials = self.results.trials()
        for row, device in enumerate(DEVICES):
            s = summarise([t for t in trials if t.device == device])
            cells = ["尚無資料", "", "", ""] if not s["trials"] else [
                f"{s['time']:.2f} 秒", f"{s['error_rate']:.0%}", f"{s['throughput']:.2f} bit/s", str(s["trials"])]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)
        scores = self.results.sus_scores()
        self.sus.setText(f"{len(scores)} 份，平均 {sum(scores) / len(scores):.1f} 分" if scores else "尚無問卷")


def _row(*widgets) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    for w in widgets:
        row.addWidget(w)
    row.addStretch()
    return row
