import os, pathlib, sys, tempfile

os.environ.setdefault("LUKAS_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "app"))
import pytest
from core import confirm, lukas_bridge, screen_tools, system_tools as s

windows = pytest.mark.skipif(os.name != "nt", reason="Windows settings pages and program paths")


@pytest.mark.parametrize("c", ["Set-MpPreference -x 1", "netsh advfirewall set x", "Set-NetFirewallProfile -All", "wevtutil x", "Clear-Disk 0", "format D:", "net user bob",
                               "Remove-Item 'C:\\Windows' -Recurse", "Remove-Item -Recurse C:\\", "Disable-BitLocker C:"])
def test_protected_topics_are_left_to_the_user(c):
    assert s.refused(c) and not s.read_only(c) and "personally" in s.run_command({"command": c, "why": "x"})


@pytest.mark.parametrize("c", ["Restart-Service Spooler", "Remove-Item 'C:\\Users\\Admin\\Desktop\\old.txt'", "Set-TimeZone 'Arab Standard Time'", "Get-Date -Format yyyy"])
def test_normal_commands_are_not_refused(c):
    assert not s.refused(c)


@pytest.mark.parametrize("c,free", [("Get-Process | Sort-Object CPU | Select-Object -First 5", True), ("Get-Service", True), ("ipconfig /all", True),
                                    ("Get-Process; Stop-Service x", False), ("Get-Service | Stop-Service", False), ("Get-Process $(Remove-Item x)", False),
                                    ("Get-Date > x.txt", False), ("Stop-Service Spooler", False), ("Get-Content notes.txt", False),
                                    ("Get-Process\nStop-Computer", False), ("winget install x", False)])
def test_only_reading_runs_without_asking(monkeypatch, c, free):
    ran, asked = [], []
    monkeypatch.setattr(s, "execute", lambda c, *a, **k: ran.append(c) or "out")
    monkeypatch.setattr(s, "_confirm", lambda *a: asked.append(a[2]) or "pending")
    s.run_command({"command": c, "why": "x"})
    assert bool(ran) == free and bool(asked) != free
    assert free or c in asked[0]                # the whole command is shown


def test_nothing_presses_keys_while_a_question_is_up(monkeypatch):
    monkeypatch.setattr(confirm, "pending_title", lambda: "Run this command")
    ran = []
    assert lukas_bridge.gate("computer_settings", {"action": "press_key", "value": "enter"}, lambda: ran.append(1)) == lukas_bridge.WAITING
    assert screen_tools._runner(lambda p: ran.append(1), [], True)({}) == lukas_bridge.WAITING and not ran


def test_settings():
    assert "monitor-timeout-ac 15" in s.setting_commands("screen_timeout", "15 minutes")[0]
    assert "standby-timeout-dc 0" in s.setting_commands("sleep_timeout", "never")[0]
    do, back = s.setting_commands("file_extensions", "show")
    assert "HideFileExt 0" in do and "HideFileExt 1" in back
    for bad in (("screen_timeout", "a while"), ("power_plan", "turbo"), ("other", "1")):
        with pytest.raises(ValueError):
            s.setting_commands(*bad)
    assert s.page_for("wifi settings") == "network-wifi" and s.page_for("Windows Update") == "windowsupdate" and s.page_for("zzz") == ""


@windows
@pytest.mark.parametrize("title,ok", [("Settings", True), ("Some game", False)])
def test_settings_page_is_only_claimed_when_in_front(monkeypatch, title, ok):
    from core import screenact, screenview as v
    items = [v.Element(eid=i, role="button", name=f"b{i}", value="", left=0, top=0, width=9, height=9) for i in range(20)]
    monkeypatch.setattr(s.os, "startfile", lambda u: None); monkeypatch.setattr(s.time, "sleep", lambda n: None)
    monkeypatch.setattr(v, "look", lambda **k: v.View(app="x", title=title, elements=items)); monkeypatch.setattr(screenact, "focus_app", lambda n: None)
    assert ("page is open" in s.open_setting({"page": "sound"})) == ok


@windows
def test_programs_lukas_opened_belong_to_the_user(monkeypatch):
    from core import appidentity as a

    class P:
        def __init__(self, pid, exe): self.pid, self._e = pid, exe
        def exe(self): return self._e
    class Me(P):
        def children(self, recursive): return [P(71, r"C:\\x\\chrome.exe"), P(72, r"C:\\y\\pythonw.exe")]
        def parent(self): return None
    monkeypatch.setattr(a.psutil, "Process", lambda pid: Me(pid, "python.exe"))
    assert a._chain_pids() == {os.getpid(), 72}


def test_scan_kinds(monkeypatch):
    asked = []
    monkeypatch.setattr(s, "_confirm", lambda *a: asked.append(a[1]) or "pending"); monkeypatch.setattr(s, "execute", lambda *a, **k: "x")
    assert s.antivirus_scan({"kind": "offline"}) == "pending" and "Restart" in asked[0]
    assert "must be" in s.antivirus_scan({"kind": "disable"}) and len(asked) == 1


def test_orb_picture_and_colours():
    from gui import orb
    a = orb.draw_sphere(orb.sphere(3200), 300, orb.COLORS["LISTENING"], 1.0, 0.5, 0.2, 1.0)
    assert a.shape == (300, 300, 4) and a[130:170, 130:170, 3].mean() > 40 and a[0, 0, 3] < 12                 # solid middle, clear corner
    assert int(a[:, :, 1].sum()) > 4 * int(a[:, :, 2].sum()) and (a[:, :, :3].max(2) <= a[:, :, 3]).all()
    r = orb.draw_sphere(orb.sphere(3200), 300, orb.COLORS["SPEAKING"], 1.0, 0.5, 1.0, 1.0)
    assert int(r[:, :, 2].sum()) > 3 * int(r[:, :, 1].sum())


def test_orb_shows_thinking_until_the_answer():
    from PyQt6.QtWidgets import QApplication
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication.instance() or QApplication([])
    from gui import orb

    class Win:
        _muted = False
    p = orb.Presence(Win())
    see = lambda: (p.tick(), p.state)[1]
    assert see() == "LISTENING"
    p.expect(5); assert see() == "THINKING"
    p.set_state("SPEAKING"); assert see() == "SPEAKING"
    p.set_state("LISTENING"); assert see() == "LISTENING"
    p.expect(5, after=1); assert see() == "LISTENING"               # still hearing the user
    p.set_state("CONNECTING"); assert see() == "CONNECTING"
    p.set_state("LISTENING"); Win._muted = True; assert see() == "MUTED"


def test_lukas_has_no_sleep_mode():
    import re
    from pathlib import Path
    app = Path(__file__).parents[1] / "app"
    for name in ("main.py", "ui.py", "gui/window.py", "gui/orb.py"):
        text = (app / name).read_text(encoding="utf-8")
        assert not re.search(r"SLEEPING|SLEEP NOW|_wake_enabled|_run_sleep_watch|_awake\s*=\s*False", text), name


def test_orb_follows_the_voice():
    import time
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from gui import orb
    p = orb.Presence(type("W", (), {"_muted": False})()); p.began -= 10; p.set_state("SPEAKING"); p.state = "SPEAKING"
    p.voice([(0.9, 0)] * 5, 0.02, time.time() - 0.1)
    assert p.loudness() == 0.9 and p.loudness() == 0.0
    p.voice([(0.9, 0)], 0.02, time.time() + 5)
    assert p.loudness() == 0.0                      # not heard yet
