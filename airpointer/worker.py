"""Background loop: camera -> hands -> engine -> mouse. The UI polls `latest`."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import numpy as np

from .calibration import Calibration
from .config import Config
from .engine import Engine, Frame
from .tracker import SourceError

log = logging.getLogger(__name__)


@dataclass
class Snapshot:
    number: int
    time: float
    image: np.ndarray
    frame: Frame
    fps: float
    active: bool
    yielding: bool

    @property
    def aspect(self) -> float:
        return self.image.shape[1] / self.image.shape[0]


class Worker:
    """Owns the source and engine. Everything public may be called from the UI thread."""

    def __init__(self, open_source, mouse, cfg: Config, calibration: Calibration | None, screen_aspect: float):
        self._open_source, self.mouse = open_source, mouse
        self._lock = threading.Lock()
        self._engine = Engine(cfg, calibration, screen_aspect)
        self._active = False
        self._stop = threading.Event()
        self.latest: Snapshot | None = None
        self.error: str | None = None
        self._thread = threading.Thread(target=self._run, name="airpointer", daemon=True)

    def start(self) -> None:
        self._thread.start()

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    @property
    def active(self) -> bool:
        return self._active

    def set_active(self, on: bool) -> None:
        with self._lock:
            on = on and self._engine.calibration is not None
            if on != self._active:
                self._let_go()
                self.mouse.forget_position()
                self._active = on

    def configure(self, cfg: Config, calibration: Calibration | None, screen_aspect: float) -> None:
        with self._lock:
            self._let_go()
            self._engine.configure(cfg, calibration, screen_aspect)
            self._active = self._active and calibration is not None

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3)

    def _let_go(self) -> None:
        self._engine.release()
        self.mouse.release()

    def _run(self) -> None:
        source = None
        try:
            source = self._open_source()
            number, fps, last = 0, 0.0, time.perf_counter()
            while not self._stop.is_set():
                image, hands, t = source.read()
                with self._lock:
                    frame = self._engine.process(hands, t)
                    if self._active:
                        self.mouse.apply(frame)
                    active = self._active
                now = time.perf_counter()
                rate = 1 / max(now - last, 1e-6)
                fps, last, number = rate if not fps else .9 * fps + .1 * rate, now, number + 1
                self.latest = Snapshot(number, t, image, frame, fps, active, self.mouse.yielding)
        except SourceError as e:
            self.error = e.reason
        except Exception:
            log.exception("tracking stopped")
            self.error = "unexpected"
        finally:
            # Whatever went wrong, never leave the user with a stuck mouse button.
            with self._lock:
                self._active = False
                self._let_go()
            if source is not None:
                source.close()
