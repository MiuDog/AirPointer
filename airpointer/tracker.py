"""Hand sources: webcam + MediaPipe, and a simulated pair of hands for demos and tests."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np

from .hands import Hand

MODEL = Path(__file__).parent / "models" / "hand_landmarker.task"
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")


class SourceError(RuntimeError):
    """`reason` is camera_open, camera_read or model_missing."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class HandDetector:
    """MediaPipe Hand Landmarker on mirrored BGR frames."""

    # The model names hands correctly on an unmirrored image, so on ours the names are reversed.
    _REAL_SIDE = {"Left": "Right", "Right": "Left"}

    def __init__(self, video: bool = True):
        if not MODEL.exists():
            raise SourceError("model_missing")
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self._mp, self._video, self._last_ms = mp, video, -1
        # Passed as bytes: the native loader can fail on paths with non-ASCII characters.
        self._landmarker = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=MODEL.read_bytes()), num_hands=2,
            running_mode=vision.RunningMode.VIDEO if video else vision.RunningMode.IMAGE))

    def detect(self, mirrored_bgr: np.ndarray, t: float = 0.0) -> list[Hand]:
        rgb = cv2.cvtColor(mirrored_bgr, cv2.COLOR_BGR2RGB)
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        if self._video:
            self._last_ms = max(self._last_ms + 1, int(t * 1000))     # must strictly increase
            result = self._landmarker.detect_for_video(image, self._last_ms)
        else:
            result = self._landmarker.detect(image)
        aspect = rgb.shape[1] / rgb.shape[0]
        return [Hand(np.array([[p.x * aspect, p.y] for p in points]),
                     self._REAL_SIDE[label[0].category_name], label[0].score)
                for label, points in zip(result.handedness, result.hand_landmarks)]

    def close(self) -> None:
        self._landmarker.close()


class CameraSource:
    """Yields (mirrored frame, hands, timestamp). Frames stay in memory and are never saved."""

    def __init__(self, index: int):
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        self._cap = cv2.VideoCapture(index, backend)
        try:
            if not self._cap.isOpened():
                raise SourceError("camera_open")
            # MJPG: many USB 2 webcams cannot deliver 720p at 30 FPS uncompressed.
            self._cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            self._cap.set(cv2.CAP_PROP_FPS, 30)
            self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self._detector = HandDetector()
        except Exception:
            self._cap.release()
            raise

    def read(self) -> tuple[np.ndarray, list[Hand], float]:
        for _ in range(10):                       # some drivers drop the first few frames
            ok, frame = self._cap.read()
            if ok:
                t = time.perf_counter()
                frame = cv2.flip(frame, 1)
                return frame, self._detector.detect(frame, t), t
            time.sleep(0.03)
        raise SourceError("camera_read")

    def close(self) -> None:
        self._cap.release()
        self._detector.close()


# -- simulation -------------------------------------------------------------------------------

# A right hand seen in the mirror, palm to the camera, in palm lengths from the wrist (y up).
_OPEN = np.array([
    (0, 0), (-.32, .18), (-.58, .42), (-.78, .66), (-.95, .86),
    (-.30, .92), (-.36, 1.32), (-.40, 1.58), (-.43, 1.82),
    (0, 1.0), (0, 1.45), (0, 1.74), (0, 2.0),
    (.24, .94), (.28, 1.34), (.31, 1.60), (.33, 1.84),
    (.45, .80), (.54, 1.08), (.60, 1.28), (.65, 1.46)])


def make_hand(pose: str, wrist, size: float = 0.13, side: str = "Right", score: float = 0.97) -> Hand:
    """Synthetic landmarks. Poses: open, point, left, right, scroll, fist, ok3."""
    p = _OPEN.copy()

    def curl(*fingers):
        for f in fingers:
            base = p[5 + 4 * f].copy()
            p[6 + 4 * f], p[7 + 4 * f], p[8 + 4 * f] = base + (0, .22), base + (.02, .02), base + (.02, -.16)

    if pose == "point":
        curl(1, 2, 3)
        p[3], p[4] = (-.40, .70), (-.15, .80)
    elif pose == "fist":
        curl(0, 1, 2, 3)
        p[3], p[4] = (-.40, .78), (-.12, .95)
    elif pose == "scroll":
        curl(2, 3)
        p[8] = (-.12, 1.92)
        p[3], p[4] = (-.10, .55), (.15, .70)
    elif pose == "left":
        p[6], p[7], p[8] = (-.48, 1.25), (-.60, 1.25), (-.66, 1.15)
        p[3], p[4] = (-.68, .85), (-.68, 1.06)
    elif pose == "right":
        p[10], p[11], p[12] = (-.18, 1.35), (-.35, 1.35), (-.46, 1.22)
        p[3], p[4] = (-.62, .90), (-.52, 1.12)
    elif pose == "ok3":                                   # three fingers up: a custom gesture
        curl(3)
        p[3], p[4] = (.05, .55), (.30, .65)
    elif pose != "open":
        raise ValueError(pose)
    if side == "Left":
        p[:, 0] *= -1
    return Hand(np.asarray(wrist, float) + p * (size, -size), side, score)


class SimulatedSource:
    """The right hand sweeps a figure of eight while the left cycles through every gesture."""

    # Corners of the area the fingertip sweeps, in calibration order: a ready-made calibration.
    CORNERS = [(1.00, .28), (1.48, .28), (1.48, .56), (1.00, .56), (1.24, .42)]
    SCRIPT = [("open", 1.2), ("left", .25), ("open", 1.2), ("right", .4), ("open", 1.0),
              ("left", 1.6), ("open", 1.0), ("scroll", 1.8), ("open", .8), ("fist", 1.5)]

    def __init__(self, realtime: bool = True):
        self._start, self._n, self._realtime = time.perf_counter(), 0, realtime

    def read(self) -> tuple[np.ndarray, list[Hand], float]:
        self._n += 1
        t = self._n / 30
        if self._realtime:
            time.sleep(max(0.0, self._start + t - time.perf_counter()))
        into, pose = t % sum(d for _, d in self.SCRIPT), "open"
        for pose, duration in self.SCRIPT:
            if into < duration:
                break
            into -= duration
        tip = np.array([1.24 + .20 * np.sin(t * .9), .42 + .11 * np.sin(t * 1.8)])
        offset = make_hand("point", (0, 0)).xy[8]
        rise = .06 * np.sin(into * 4) if pose == "scroll" else 0
        hands = [make_hand("point", tip - offset), make_hand(pose, (.42, .72 - rise), side="Left")]
        return np.full((720, 1280, 3), (52, 40, 30), np.uint8), hands, self._start + t

    def close(self) -> None:
        pass
