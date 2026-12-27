"""Project search, taught skills, MCP servers and pointing at the screen."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from core import confirm, mcp  # noqa: E402


def load(name):
    spec = importlib.util.spec_from_file_location(name + "_t", ROOT / "app" / "actions" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def asked(monkeypatch):
    """Capture what would be shown on screen for approval; nothing runs until the test says so."""
    waiting = []
    monkeypatch.setattr(confirm, "request", lambda key, title, detail, run, **k: waiting.append((title, detail, run)) or "WAITING")
    return waiting


def test_second_brain_reads_only_allowed_folders_and_no_secrets(tmp_path, monkeypatch, asked):
    brain = load("second_brain")
    monkeypatch.setattr(brain.embed, "embed", lambda *a, **k: None)        # words only here
    monkeypatch.setattr(brain, "FOLDERS", tmp_path / "folders.json")
    monkeypatch.setattr(brain, "INDEX", tmp_path / "index.db")
    project = tmp_path / "bot"
    (project / "node_modules").mkdir(parents=True)
    token = "M" + "T" * 23 + ".Gabcde." + "x" * 30
    code = ["import discord"] + ["# filler"] * 50 + ["def trackYouTubeUploads(channel_id):", "    'poll the YouTube feed every minute'",
            f"TOKEN = '{token}'", "api_key = os.getenv('YT_KEY')", "password: hunter2hunter2"]
    (project / "bot.py").write_text("\n".join(code), encoding="utf-8")
    (project / ".env").write_text("YOUTUBE=topsecretvalue123", encoding="utf-8")
    (project / "node_modules" / "x.js").write_text("youtube tracking library", encoding="utf-8")

    assert "no folders" in brain.second_brain({"query": "youtube"})
    assert brain.second_brain({"action": "allow", "folder": str(project)}) == "WAITING"
    assert not brain.folders(), "shared before the user confirmed"
    asked[0][2]()
    assert brain.folders() == [str(project.resolve())]

    out = brain.second_brain({"query": "how did I implement YouTube tracking in my Discord bot?"})
    assert "bot.py" in out and "trackYouTubeUploads" in out and "   52  def trackYouTubeUploads" in out, out
    for leaked in (token, "hunter2hunter2", "topsecretvalue123", "tracking library"):
        assert leaked not in out, leaked
    assert "os.getenv('YT_KEY')" in out                     # code that reads a key is not a key
    assert "trackYouTubeUploads" in brain.second_brain({"action": "read", "path": str(project / "bot.py"), "line": 52})
    outside = tmp_path / "private.txt"
    outside.write_text("youtube diary", encoding="utf-8")
    assert "not one Lukas may read" in brain.second_brain({"action": "read", "path": str(outside)})
    assert "not one Lukas may read" in brain.second_brain({"action": "read", "path": str(project / ".env")})
    assert "too much" in brain.second_brain({"action": "allow", "folder": str(Path.home())})
    brain.second_brain({"action": "forget", "folder": "bot"})
    assert not brain.folders()


def test_skills_are_saved_only_after_approval(tmp_path, monkeypatch, asked):
    skills = load("skills")
    monkeypatch.setattr(skills, "STORE", tmp_path / "skills.json")
    out = skills.skills({"action": "save", "name": "Start my Discord bot", "steps": "1. open C:\\bot\n2. run python bot.py"})
    assert out == "WAITING" and not skills.load()
    asked[0][2]()
    ran = skills.skills({"action": "run", "name": "start the discord bot"})
    assert "run python bot.py" in ran and "needs approval" in ran
    assert "no skill" in skills.skills({"action": "run", "name": "water the plants"})
    skills.skills({"action": "forget", "name": "start my discord bot"})
    assert not skills.load()


def test_mcp_tools_and_their_approval(tmp_path, monkeypatch, asked):
    monkeypatch.setattr(mcp, "CONFIG", tmp_path / "mcp.json")
    tool = load("mcp_tools")
    assert "no MCP servers" in tool.mcp_tool({"action": "list"})
    (tmp_path / "mcp.json").write_text(json.dumps({"mcpServers": {"fake": {
        "command": sys.executable, "args": [str(ROOT / "tests" / "fake_mcp_server.py")]}}}), encoding="utf-8")
    try:
        listed = tool.mcp_tool({"action": "list"})
        assert "add(a:number, b:number)" in listed and "write(path:string)" in listed
        assert "5" in tool.mcp_tool({"action": "call", "server": "fake", "tool": "add", "arguments": '{"a": 2, "b": 3}'})
        assert not asked
        assert tool.mcp_tool({"action": "call", "server": "fake", "tool": "write", "arguments": '{"path": "x"}'}) == "WAITING"
        assert "written x" in asked[0][2]()
        assert "not valid JSON" in tool.mcp_tool({"action": "call", "server": "fake", "tool": "add", "arguments": "{oops"})
        assert "no tool" in tool.mcp_tool({"action": "call", "server": "fake", "tool": "nope"})
    finally:
        mcp.server("fake").close()


def test_show_me_points_and_does_not_click(monkeypatch):
    from core import screen_tools, screenact, screenview
    for name in ("click", "double_click", "drag", "scroll", "press", "type_text"):
        monkeypatch.setattr(screenact, name, lambda *a, **k: pytest.fail("show_me must not touch anything"))
    button = screenview.Element(eid=1, role="button", name="Settings", value="", left=100, top=200, width=40, height=30)
    monkeypatch.setattr(screen_tools, "find", lambda what, app="": (button if what == "settings" else screenact.Point(500, 400, origin="vision", label=what), None))
    drawn = []
    player = type("P", (), {"highlight": lambda s, *a: drawn.append(a)})()
    tool = load("show_me")
    tool.show_me({"what": "settings", "note": "Press here"}, player=player)
    tool.show_me({"what": "the gear"}, player=player)
    assert drawn == [(100, 200, 40, 30, "Press here"), (470, 378, 60, 44, "the gear")]
