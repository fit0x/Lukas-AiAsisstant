"""The phone can see and control background tasks, and nothing else on the engine."""
import json

from core import phone_link
from core.tasks import desktop
from core.tasks.engine import TaskEngine


def test_list_pause_resume_and_stop(tmp_path, monkeypatch):
    engine = TaskEngine(tmp_path / "t", tmp_path / "r", [], autostart=False)
    monkeypatch.setattr(desktop, "engine", lambda: engine)
    tid = engine.start("compare two laptops")["id"]
    ask = lambda action, i=tid: json.loads(phone_link._tasks({"action": action, "id": i}))
    assert ask("list")[0]["active"] and ask("pause")[0]["status"] == "paused" and ask("resume")[0]["status"] == "queued"
    assert ask("start_scheduler")[0]["status"] == "queued", "only the three actions reach the engine"
    ask("pause", "no-such-task")
    assert ask("cancel")[0]["active"] is False
