"""The wake word gate and the hand gestures. No microphone, camera or network."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from core import gestures, wakeword  # noqa: E402

QUIET = np.zeros(1024, np.int16)
LOUD = (3000 * np.sin(np.arange(1024) / 3)).astype(np.int16)


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def make(tmp_path, monkeypatch, heard):
    monkeypatch.setattr(wakeword, "FLAG", tmp_path / "wake.on")
    log, clock = [], Clock()
    gate = wakeword.WakeGate(on_wake=lambda: log.append("wake"), on_sleep=lambda: log.append("sleep"),
                             send=lambda b: log.append(len(b)), transcribe=lambda a: heard[0], clock=clock)
    jobs = []
    gate._queue = lambda audio: jobs.append(audio)
    return gate, log, clock, jobs


def speak(gate):
    for block in [QUIET] * 4 + [LOUD] * 12 + [QUIET] * 10:
        gate.allow(block)


def test_off_by_default_and_lets_everything_through(tmp_path, monkeypatch):
    gate, *_ = make(tmp_path, monkeypatch, [""])
    assert not gate.enabled and gate.allow(LOUD) and gate.allow(QUIET)


def test_nothing_passes_until_the_name_then_it_sleeps_again(tmp_path, monkeypatch):
    heard = ["what time is it"]
    gate, log, clock, jobs = make(tmp_path, monkeypatch, heard)
    gate.set_enabled(True)
    speak(gate)
    assert len(jobs) == 1 and not gate.check(jobs.pop()) and not gate.allow(LOUD) and log == []
    gate.set_enabled(True)
    heard[0] = " Hey Lukas, what time is it?"
    speak(gate)
    assert gate.check(jobs.pop()) and log[0] == "wake" and log[1] > 1000      # what was said is passed on
    assert gate.allow(QUIET) and gate.allow(LOUD)
    clock.now += wakeword.AWAKE_FOR - 1
    gate.touch()                                                              # Lukas is answering
    clock.now += wakeword.AWAKE_FOR - 1
    assert gate.allow(QUIET)
    clock.now += 2
    assert not gate.allow(QUIET) and log[-1] == "sleep"
    gate.set_enabled(False)
    assert gate.allow(QUIET) and not wakeword.FLAG.exists()


@pytest.mark.parametrize("text,wakes", [("Hey Lukas.", True), ("lucas open the globe", True), ("يا لوكاس", True),
                                        ("Okay, Luca", True), ("Look at this", False), ("I told Lukas yesterday", False),
                                        ("Lock the door", False), ("Lucky you", False)])
def test_the_name_must_come_first(text, wakes):
    assert wakeword.heard_name(text) is wakes


def hand(index=False, middle=False, ring=False, little=False, thumb=False, thumb_down=False, move=0.0):
    p = [(0.5, 0.9)] * 21
    p[1], p[2], p[3] = (0.43, 0.86), (0.40, 0.81), (0.36, 0.76)
    p[4] = (0.35, 1.06) if thumb_down else (0.24, 0.68) if thumb else (0.46, 0.73)
    for base, x, up in ((5, 0.44, index), (9, 0.50, middle), (13, 0.56, ring), (17, 0.61, little)):
        p[base], p[base + 1] = (x, 0.71), (x, 0.60)
        p[base + 2], p[base + 3] = ((x, 0.51), (x, 0.42)) if up else ((x, 0.68), (x, 0.75))
    return [(x + move, y) for x, y in p]


def test_hand_shapes():
    all_up = dict(index=True, middle=True, ring=True, little=True)
    assert gestures.shape(hand(thumb=True, **all_up)) == "palm"
    assert gestures.shape(hand()) == "fist"
    assert gestures.shape(hand(thumb_down=True)) == "thumbs_down"
    assert gestures.shape(hand(index=True, middle=True)) == "peace"
    assert gestures.shape(hand(index=True)) == "point"
    assert gestures.shape(hand(index=True, thumb=True)) == "zoom"


def test_a_shape_must_be_held_and_fires_once():
    reader = gestures.Reader()
    events = [reader.feed(hand(), t / 10) for t in range(40)]
    assert [e for e in events if e] == [("fist", 0.0, 0.0)] and events.index(("fist", 0.0, 0.0)) >= 10
    reader = gestures.Reader()
    assert not any(reader.feed(hand(), t / 10) for t in range(5))            # a passing shape does nothing
    assert reader.feed(None, 1.0) is None


def test_pointing_and_moving_turns_and_a_still_finger_does_not():
    reader = gestures.Reader()
    still = [reader.feed(hand(index=True), t / 10) for t in range(10)]
    assert not any(still)
    name, dx, dy = reader.feed(hand(index=True, move=0.05), 1.1)
    assert name == "turn" and dx < 0 and abs(dy) < 0.01                      # mirrored, as the user sees it


def test_the_hand_model_loads_and_finds_no_hand_in_an_empty_picture():
    mp = pytest.importorskip("mediapipe")
    if not gestures.MODEL.is_file():
        pytest.skip("hand model not downloaded")
    from mediapipe.tasks import python
    from mediapipe.tasks.python import vision
    tracker = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=python.BaseOptions(model_asset_buffer=gestures.MODEL.read_bytes()),
        running_mode=vision.RunningMode.VIDEO, num_hands=1))
    empty = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.zeros((480, 640, 3), np.uint8))
    assert not tracker.detect_for_video(empty, 1).hand_landmarks
    tracker.close()
