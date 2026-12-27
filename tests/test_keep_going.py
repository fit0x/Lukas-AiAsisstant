"""The background screen worker: goes on until done, stops when told. No real clicks."""
import importlib.util
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))

from core import screenact  # noqa: E402

spec = importlib.util.spec_from_file_location("keep_going_t", APP / "actions" / "keep_going.py")
kg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kg)

AREA = {"left": 0, "top": 0, "width": 1001, "height": 1001}


class Player:
    def __init__(self):
        self.lines, self.said = [], []

    def write_log(self, text):
        self.lines.append(text)

    def request_say(self, text):
        self.said.append(text)


def setup(monkeypatch, moves):
    made = []
    ok = screenact.Act(ok=True, action="x")
    for name in ("click", "double_click", "drag", "scroll", "press", "type_text"):
        monkeypatch.setattr(screenact, name, lambda *a, _n=name, **k: made.append((_n, a)) or ok)
    monkeypatch.setattr(screenact, "step_aside", lambda: False)
    monkeypatch.setattr(kg, "_picture", lambda: (b"jpg", AREA))
    monkeypatch.setattr(kg, "_forbidden", lambda point: "")
    monkeypatch.setattr(kg.pointer, "esc_pressed", lambda: False)
    it = iter(moves)
    monkeypatch.setattr(kg, "_decide", lambda task, history, jpeg: next(it, {"action": "wait"}))
    real = time.sleep
    monkeypatch.setattr(kg.time, "sleep", lambda s: real(0.01))
    return made


def finish(player, seconds=15):
    end = time.time() + seconds
    while not player.said and time.time() < end:
        time.sleep(0.05)


def test_keeps_going_until_done(monkeypatch):
    moves = [{"action": "click", "at": [500, 250]}, {"action": "drag", "at": [100, 100], "to": [900, 100]},
             {"action": "scroll", "at": [500, 500], "direction": "up"}, {"action": "key", "keys": "enter"},
             {"action": "click", "at": [10, 10]}, {"action": "done", "say": "All finished."}]
    made = setup(monkeypatch, moves)
    player = Player()
    assert "started" in kg.keep_going({"task": "do the thing"}, player=player)
    finish(player)
    assert [m[0] for m in made] == ["click", "drag", "scroll", "press", "click"]
    assert (made[0][1][0].x, made[0][1][0].y) == (500, 250)
    assert "All finished." in player.said[0]


def test_stops_when_told(monkeypatch):
    made = setup(monkeypatch, [{"action": "click", "at": [1, 1]}] * 1000)
    player = Player()
    kg.keep_going({"task": "click until I say stop"}, player=player)
    end = time.time() + 10
    while len(made) < 3 and time.time() < end:
        time.sleep(0.05)
    assert "stopped after" in kg.keep_going({"action": "stop"})
    time.sleep(1.0)
    count = len(made)
    time.sleep(1.0)
    assert len(made) == count >= 3


def test_esc_stops_it(monkeypatch):
    made = setup(monkeypatch, [{"action": "click", "at": [1, 1]}] * 10)
    keys = iter([False, False])                     # the clearing look, then one move
    monkeypatch.setattr(kg.pointer, "esc_pressed", lambda: next(keys, True))
    player = Player()
    kg.keep_going({"task": "x"}, player=player)
    finish(player)
    assert len(made) == 1 and "Esc" in player.said[0]


def test_payment_buttons_are_left_to_the_user(monkeypatch):
    made = setup(monkeypatch, [{"action": "click", "at": [1, 1]}])
    monkeypatch.setattr(kg, "_forbidden", lambda point: "that looks like a payment")
    player = Player()
    kg.keep_going({"task": "x"}, player=player)
    finish(player)
    assert not made and "payment" in player.said[0]
