"""core/gestures.py — optional hand gestures from the webcam. Off every time Lukas starts.

The picture is examined on this PC by MediaPipe's hand model and thrown away.
While it runs, the red CAMERA ON mark is showing.
"""
from __future__ import annotations

import math
import threading
import time
from pathlib import Path

from core import camera_state, emergency

MODEL = Path(__file__).resolve().parent.parent.parent / "data" / "models" / "hand_landmarker.task"
HOLD = {"palm": 0.8, "fist": 1.0, "thumbs_down": 1.0, "peace": 1.0}     # seconds a shape must be held
COOLDOWN = 2.0
HELP = ("open hand: stop talking · fist: microphone on/off · thumb down: cancel a waiting question · "
        "two fingers: globe on/off · one finger and move: turn the globe · thumb and finger apart/together: zoom it")


def _far(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def shape(points: list) -> str:
    """Name the hand shape from its 21 (x, y) landmarks, y growing downwards. '' if none."""
    wrist = points[0]
    size = _far(wrist, points[9]) or 1e-6
    out = [_far(points[tip], wrist) > _far(points[tip - 2], wrist) * 1.12 for tip in (8, 12, 16, 20)]
    thumb = _far(points[4], points[5]) > size * 0.7 and _far(points[4], points[17]) > _far(points[2], points[17]) * 1.1
    index, middle, ring, little = out
    if all(out) and thumb:
        return "palm"
    if not any(out):
        if thumb and points[4][1] > wrist[1] + size * 0.4:
            return "thumbs_down"
        return "" if thumb else "fist"
    if index and middle and not ring and not little:
        return "peace"
    if index and not middle and not ring and not little:
        return "zoom" if thumb else "point"
    return ""


class Reader:
    """Turns a stream of hand shapes into events: (name, x, y)."""

    def __init__(self):
        self.shape, self.since, self.done = "", 0.0, False
        self.quiet_until, self.last = 0.0, None

    def feed(self, points: list | None, now: float):
        name = shape(points) if points else ""
        if name != self.shape:
            self.shape, self.since, self.done, self.last = name, now, False, None
        if not name:
            return None
        if name in HOLD:
            if not self.done and now - self.since >= HOLD[name] and now >= self.quiet_until:
                self.done, self.quiet_until = True, now + COOLDOWN
                return (name, 0.0, 0.0)
            return None
        if now - self.since < 0.25:                      # let the shape settle
            return None
        if name == "point":
            at = points[8]
            before, self.last = self.last, at
            if before and _far(at, before) > 0.008:
                return ("turn", before[0] - at[0], at[1] - before[1])      # x mirrored: the user faces the camera
        if name == "zoom":
            gap = _far(points[4], points[8]) / (_far(points[0], points[9]) or 1e-6)
            before, self.last = self.last, gap
            if before and gap > 0.1 and abs(gap - before) > 0.04:
                return ("zoom", gap / max(0.1, before), 0.0)
        return None


class Gestures:
    def __init__(self):
        self.stop = threading.Event()
        self.stop.set()
        self.error = ""

    def running(self) -> bool:
        return not self.stop.is_set()

    def start(self, on_event, camera: int = 0) -> None:
        if self.running():
            return
        self.stop = threading.Event()
        self.error = ""
        emergency.watch(self.stop)
        threading.Thread(target=self._run, args=(self.stop, on_event, camera), daemon=True, name="gestures").start()

    def end(self) -> None:
        self.stop.set()

    def _run(self, stop: threading.Event, on_event, camera: int) -> None:
        try:
            import cv2
            import mediapipe as mp
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision

            tracker = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
                base_options=python.BaseOptions(model_asset_buffer=MODEL.read_bytes()),
                running_mode=vision.RunningMode.VIDEO, num_hands=1, min_hand_detection_confidence=0.6))
            with camera_state.open_camera():
                backend = getattr(cv2, "CAP_DSHOW", 0) if __import__("sys").platform == "win32" else cv2.CAP_ANY
                cap = cv2.VideoCapture(camera, backend)
                if not cap.isOpened():
                    raise RuntimeError("the camera could not be opened")
                try:
                    reader, began, misses = Reader(), time.monotonic(), 0
                    while not stop.wait(0.07):                     # about 12 looks a second is plenty
                        ok, frame = cap.read()
                        if not ok:
                            misses += 1
                            if misses > 40:
                                raise RuntimeError("the camera stopped giving pictures")
                            continue
                        misses = 0
                        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                        found = tracker.detect_for_video(image, int((time.monotonic() - began) * 1000)).hand_landmarks
                        event = reader.feed([(p.x, p.y) for p in found[0]] if found else None, time.monotonic())
                        if event and not stop.is_set():
                            on_event(*event)
                finally:
                    cap.release()
                    tracker.close()
        except Exception as e:
            self.error = str(e)
            print(f"[Gestures] {type(e).__name__}: {e}")
            on_event("error", 0.0, 0.0)
        finally:
            stop.set()


hands = Gestures()
