"""Guardian alerts, crash recovery, emergency stop, result checking, camera mark, voice effects."""
import importlib.util
import io
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import supervisor                                             # noqa: E402
from actions import system_monitor as monitor                 # noqa: E402
from core import camera_state, emergency, voicefx             # noqa: E402

CALM = {"cpu": 5.0, "ram": 40.0, "disk": 30.0, "battery": 80.0, "plugged": True, "temp": -1, "gpu": -1}


def test_guardian_limits_and_switch(tmp_path, monkeypatch):
    monkeypatch.setattr(monitor, "CONFIG", tmp_path / "guardian.json")
    now = dict(CALM)
    monkeypatch.setattr(monitor, "readings", lambda: dict(now))
    watch = monitor.SystemMonitor()
    assert watch.check() is None
    now.update(disk=95.0, battery=15.0, plugged=False)
    alert = watch.check()
    assert "95% full" in alert and "Battery is down to 15%" in alert and "95% full" in watch.plain
    assert watch.check() is None, "the same alert must not repeat straight away"
    now.update(plugged=True, disk=30.0, ram=92.0)
    assert "Memory is at 92%" in monitor.SystemMonitor().check() and "Battery" not in monitor.SystemMonitor().check()

    spec = importlib.util.spec_from_file_location("guardian_t", ROOT / "app" / "actions" / "guardian.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    assert "off" in tool.guardian({"action": "off"}) and monitor.SystemMonitor().check() is None
    tool.guardian({"action": "on"})
    tool.guardian({"action": "set", "metric": "ram", "value": 0})
    assert monitor.SystemMonitor().check() is None, "0 turns a measure off"
    assert "unknown measure" in tool.guardian({"action": "set", "metric": "fan", "value": 1})


def test_crashes_are_retried_a_limited_number_of_times():
    def run_with(codes, times=None):
        it, clock = iter(codes), iter(times or range(0, 1000, 10))
        ran, told = [], []
        result = supervisor.supervise(["x"], run=lambda c: ran.append(1) or next(it), sleep=lambda s: None,
                                      clock=lambda: next(clock), tell=told.append, write=lambda t: None)
        return result, len(ran), len(told)

    assert run_with([0]) == (0, 1, 0)                          # a normal quit is not restarted
    assert run_with([1, 1, 0]) == (0, 3, 0)                    # two crashes, then fine
    assert run_with([1, 1, 1, 1, 0]) == (1, 4, 1)              # gives up after three restarts, and says so
    assert run_with([1, 1, 1, 1, 0], times=[0, 700, 1400, 2100])[0] == 0      # rare crashes keep being recovered


def test_a_crashing_program_is_really_restarted(tmp_path, monkeypatch):
    marker = tmp_path / "count"
    child = tmp_path / "child.py"
    child.write_text("import sys, pathlib\np = pathlib.Path(sys.argv[1])\nn = int(p.read_text()) if p.exists() else 0\n"
                     "p.write_text(str(n + 1))\nsys.exit(0 if n >= 2 else 3)\n", encoding="utf-8")
    monkeypatch.setattr(supervisor, "LOG", tmp_path / "crash.log")
    assert supervisor.supervise([sys.executable, str(child), str(marker)], sleep=lambda s: None) == 0
    assert marker.read_text() == "3" and "restart 2 of 3" in (tmp_path / "crash.log").read_text(encoding="utf-8")


def test_emergency_stop_throws_every_switch():
    jobs, called = [threading.Event(), threading.Event()], []
    for event in jobs:
        emergency.watch(event)
    emergency.on_stop(lambda: called.append(1))
    assert emergency.stop_all() == 2 and all(e.is_set() for e in jobs) and called
    assert emergency.stop_all() == 0


def test_an_unchanged_screen_is_noticed():
    from PIL import Image, ImageDraw
    spec = importlib.util.spec_from_file_location("kg_adv", ROOT / "app" / "actions" / "keep_going.py")
    kg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kg)

    def picture(box):
        im = Image.new("RGB", (1400, 790), "white")
        ImageDraw.Draw(im).rectangle(box, fill="black")
        out = io.BytesIO()
        im.save(out, "JPEG", quality=75)
        return out.getvalue()

    a = picture((100, 100, 300, 200))
    assert kg._same(a, picture((100, 100, 300, 200)))
    assert not kg._same(a, picture((100, 100, 300, 260)))
    assert not kg._same(b"not a picture", a)


def test_camera_mark_follows_the_camera():
    seen = []
    camera_state.set_sink(seen.append)
    with camera_state.open_camera():
        with camera_state.open_camera():
            pass
        assert seen == [True, True]                           # still open: never switched off
    assert seen[-1] is False
    with pytest.raises(RuntimeError), camera_state.open_camera():
        raise RuntimeError("camera broke")
    assert seen[-1] is False
    camera_state.set_sink(None)


def pitch(samples, rate=24000):
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
    return spectrum.argmax() * rate / len(samples)


@pytest.mark.parametrize("effect", voicefx.EFFECTS)
def test_voice_effects_keep_the_timing(effect):
    tone = (8000 * np.sin(2 * np.pi * 440 * np.arange(48000) / 24000)).astype(np.int16).tobytes()
    fx = voicefx.VoiceFx()
    out = b"".join(fx.process(tone[i:i + 9600], effect) for i in range(0, len(tone), 9600))
    assert len(out) == len(tone)
    heard = np.frombuffer(out, np.int16)[12000:36000].astype(float)
    assert np.abs(heard).max() > 1000
    if effect == "none":
        assert out == tone
    if effect == "deep":
        assert abs(pitch(heard) - 352) < 25
    if effect == "high":
        assert abs(pitch(heard) - 550) < 30
