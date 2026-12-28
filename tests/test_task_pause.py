"""A background task can be paused mid-work, keeps what it did, and resumes."""
import threading
import time

from core.tasks.engine import TaskEngine


class Tools:
    has_web = False

    def declarations(self):
        return []

    def execute(self, name, args):
        return "found it"


def wait_for(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_pause_keeps_the_work_and_resume_finishes_it(tmp_path):
    inside, go = threading.Event(), threading.Event()
    calls = []

    def ask(system, turns, decls):
        if "only your plan" in turns[-1]["text"]:
            return {"text": "1. look\n2. write", "calls": []}
        calls.append(len(turns))
        if len(calls) == 1:
            inside.set()
            go.wait(5)
            return {"text": "looking", "calls": [{"id": "a", "name": "notes", "args": {}}]}
        return {"text": "the result", "calls": []}

    engine = TaskEngine(tmp_path / "t", tmp_path / "r", [], ask_fn=ask, tools_factory=lambda *a: Tools(),
                        context_fn=lambda: {"assistant_name": "L"}, tick=0.02, log=lambda *a: None)
    try:
        tid = engine.start("do a thing")["id"]
        assert inside.wait(5) and engine.pause(tid)
        go.set()
        assert wait_for(lambda: engine.get(tid)["status"] == "paused")
        time.sleep(0.2)
        assert len(calls) == 1 and engine.get(tid)["status"] == "paused", "a paused task is not picked up again"
        assert not engine.pause(tid) and engine.resume(tid)
        assert wait_for(lambda: engine.get(tid)["status"] == "done"), engine.get(tid)
        assert engine.get(tid)["result"] == "the result"
        assert engine.get(tid)["plan"] == "1. look\n2. write"
        assert not engine.resume(tid)

        queued = TaskEngine(tmp_path / "q", tmp_path / "r", [], autostart=False, context_fn=lambda: {})
        other = queued.start("later")["id"]
        assert queued.pause(other) and queued.get(other)["status"] == "paused" and queued.cancel(other)
    finally:
        engine._stop.set()
        engine._wake.set()
