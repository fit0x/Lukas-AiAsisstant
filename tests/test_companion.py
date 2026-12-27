"""Lukas speaking up on his own: when he looks, when he talks, and when he keeps quiet. No network."""
import ast
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from core import companion, confirm, emergency  # noqa: E402


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(companion, "OFF", tmp_path / "companion.off")
    emergency.stop_all()
    clock, said, asked = Clock(), [], []
    state = {"ready": True, "title": "Docs", "shade": 0, "answer": {"kind": "none"}}
    eyes = lambda: None if state["title"] is None else (state["title"], np.full((36, 64), state["shade"]), b"jpg")
    buddy = companion.Companion(said.append, lambda: state["ready"], log=lambda t: None, see=eyes,
                                ask=lambda title, jpeg: asked.append(title) or state["answer"], clock=clock)
    return buddy, state, clock, said, asked


def test_it_looks_when_something_changes_not_all_the_time(world):
    buddy, state, clock, said, asked = world
    buddy.step()
    clock.now += 30
    buddy.step()
    assert len(asked) == 1, "same page, same picture: no second look"
    clock.now += 40
    buddy.step()
    assert len(asked) == 1
    state["shade"] = 50
    buddy.step()
    assert len(asked) == 2
    state["title"] = "Free-Download-Now.exe - Chrome"
    clock.now += companion.NEW_WINDOW
    buddy.step()
    assert len(asked) == 3 and said == [], "nothing worth saying means silence"


def test_warnings_come_quickly_and_chatter_is_rationed(world):
    buddy, state, clock, said, asked = world

    def turn(kind, words, later=70):
        clock.now += later
        state["shade"] += 30
        state["answer"] = {"kind": kind, "say": words}
        return buddy.step()

    assert turn("tip", "press ctrl shift t to get that tab back")
    assert "[COMPANION]" in said[0] and "press ctrl shift t" in said[0] and "not a request" in said[0]
    assert not turn("idea", "try dark mode"), "another remark too soon"
    assert turn("warning", "that download page looks fake"), "a warning does not wait for chatter"
    assert not turn("warning", "that download page looks fake", 100), "never the same thing twice"
    assert turn("idea", "you could script that", 700)
    assert not turn("gossip", "x", 700) and not turn("tip", "", 700)


@pytest.mark.parametrize("why", ["not ready", "eyes shut", "switched off", "a job is running"])
def test_it_stays_quiet(world, why):
    buddy, state, clock, said, asked = world
    state["answer"] = {"kind": "warning", "say": "careful"}
    job = threading.Event()
    if why == "not ready":
        state["ready"] = False
    elif why == "eyes shut":
        state["title"] = None                       # password or bank page, viewing off, or a game
    elif why == "switched off":
        companion.set_enabled(False)
    else:
        emergency.watch(job)
    assert buddy.step() == "" and not said and not asked
    job.set()


def test_the_main_program_only_allows_it_in_a_quiet_moment():
    tree = ast.parse((ROOT / "app" / "main.py").read_text(encoding="utf-8"))
    method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_companion_may_speak")
    space = {"time": time, "confirm_gate": confirm}
    exec(compile(ast.Module([method], []), "main", "exec"), space)
    me = type("M", (), {})()
    me._speaking_lock, me._is_speaking, me.session, me._awake = threading.Lock(), False, object(), True
    me.ui, me._last_user_speech = type("U", (), {"muted": False})(), time.monotonic() - 60
    assert space["_companion_may_speak"](me) is True
    me._last_user_speech = time.monotonic()
    assert space["_companion_may_speak"](me) is False
