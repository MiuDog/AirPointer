"""Evaluation maths and storage: Fitts' law pointing test (ISO 9241-411 style) and SUS."""
from __future__ import annotations

import csv
import math
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path

import numpy as np

# (distance, width) as fractions of the screen height
CONDITIONS = [(.3, .12), (.3, .06), (.6, .12), (.6, .06), (.6, .035)]
TARGETS_PER_RING = 11                 # odd, so consecutive targets are nearly opposite
DEVICES = {"airpointer": "AirPointer", "mouse": "滑鼠"}


def ring(distance: float, n: int = TARGETS_PER_RING) -> list[tuple[float, float]]:
    """Target centres around (0, 0), in the order they are clicked: across, then across again."""
    order = [(i * (n // 2 + 1)) % n for i in range(n)]
    return [(distance / 2 * math.sin(2 * math.pi * k / n), -distance / 2 * math.cos(2 * math.pi * k / n))
            for k in order]


@dataclass
class Trial:
    participant: str
    device: str
    session: str
    distance: float
    width: float
    from_x: float
    from_y: float
    target_x: float
    target_y: float
    click_x: float
    click_y: float
    time: float
    hit: int


def summarise(trials: list[Trial]) -> dict:
    """Movement time, error rate and throughput (mean of means over conditions)."""
    groups: dict[tuple, list[Trial]] = {}
    for tr in trials:
        groups.setdefault((tr.participant, tr.session, tr.distance, tr.width), []).append(tr)
    rates = []
    for group in groups.values():
        if len(group) < 3:
            continue
        along, travelled = [], []
        for tr in group:
            start, target, click = (np.array(v) for v in ((tr.from_x, tr.from_y), (tr.target_x, tr.target_y),
                                                          (tr.click_x, tr.click_y)))
            axis = (target - start) / max(np.linalg.norm(target - start), 1e-9)
            along.append(float((click - target) @ axis))
            travelled.append(float((click - start) @ axis))
        effective_width = max(4.133 * float(np.std(along, ddof=1)), 1e-4)
        difficulty = math.log2(max(np.mean(travelled), 0) / effective_width + 1)
        rates.append(difficulty / np.mean([tr.time for tr in group]))
    return {"trials": len(trials),
            "time": float(np.mean([tr.time for tr in trials])) if trials else math.nan,
            "error_rate": 1 - float(np.mean([tr.hit for tr in trials])) if trials else math.nan,
            "throughput": float(np.mean(rates)) if rates else math.nan}


SUS_QUESTIONS = [
    "我會想要經常使用這個系統。",
    "我覺得這個系統過於複雜。",
    "我覺得這個系統很容易使用。",
    "我需要有人協助才能使用這個系統。",
    "我覺得這個系統的各項功能整合得很好。",
    "我覺得這個系統有太多不一致的地方。",
    "我想大多數人很快就能學會使用這個系統。",
    "我覺得這個系統使用起來很麻煩。",
    "我使用這個系統時很有信心。",
    "我需要先學會很多東西才能使用這個系統。",
]


def sus_score(answers: list[int]) -> float:
    """Ten answers of 1..5 -> 0..100. Odd items are positive, even items negative."""
    if len(answers) != 10 or not all(1 <= a <= 5 for a in answers):
        raise ValueError("SUS needs ten answers from 1 to 5")
    return 2.5 * sum(a - 1 if i % 2 == 0 else 5 - a for i, a in enumerate(answers))


SCENARIOS = ["站著簡報：開啟簡報，往後翻 5 頁，再回到第 1 頁",
             "瀏覽網頁：開啟一篇文章，捲到最底，再點一個連結",
             "整理檔案：把一個檔案拖進資料夾，再開啟右鍵選單"]


class Results:
    """CSV files in one folder, readable by Excel (UTF-8 with BOM)."""

    def __init__(self, folder: Path):
        self.folder = folder

    def _append(self, name: str, rows: list[dict]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / name
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
            w = csv.DictWriter(f, rows[0].keys())
            if new:
                w.writeheader()
            w.writerows(rows)

    def add_trials(self, trials: list[Trial]) -> None:
        self._append("fitts.csv", [asdict(t) for t in trials])

    def add_sus(self, participant: str, answers: list[int]) -> float:
        score = sus_score(answers)
        self._append("sus.csv", [{"participant": participant, "when": _now(),
                                  **{f"q{i + 1}": a for i, a in enumerate(answers)}, "score": score}])
        return score

    def add_scenario(self, participant: str, task: str, device: str, seconds: float, outcome: str, note: str) -> None:
        self._append("scenarios.csv", [{"participant": participant, "when": _now(), "task": task, "device": device,
                                        "seconds": round(seconds, 1), "outcome": outcome, "note": note}])

    def _read(self, name: str) -> list[dict]:
        try:
            with (self.folder / name).open(newline="", encoding="utf-8-sig") as f:
                return list(csv.DictReader(f))
        except OSError:
            return []

    def trials(self) -> list[Trial]:
        text = {"participant", "device", "session"}
        return [Trial(**{f.name: r[f.name] if f.name in text else int(r["hit"]) if f.name == "hit"
                         else float(r[f.name]) for f in fields(Trial)}) for r in self._read("fitts.csv")]

    def sus_scores(self) -> list[float]:
        return [float(r["score"]) for r in self._read("sus.csv")]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
