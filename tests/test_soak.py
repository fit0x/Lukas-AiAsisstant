"""The stability test ends what it watches, whatever goes wrong."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import soak  # noqa: E402

LOOP = "import time\nwhile True: print('alive', flush=True); time.sleep(.05)"


@pytest.mark.parametrize("code, limits, reason", [
    (LOOP, dict(minutes=0.005, max_mb=900, max_cpu=100), "time is up"),
    ("x = b'1' * 200_000_000\n" + LOOP, dict(minutes=0.2, max_mb=100, max_cpu=100), "memory"),
    ("import time; time.sleep(60)", dict(minutes=0.2, max_mb=900, max_cpu=100), "stopped responding"),
    ("raise SystemExit(3)", dict(minutes=0.2, max_mb=900, max_cpu=100), "code 3")])
def test_every_way_it_can_end(monkeypatch, code, limits, reason):
    monkeypatch.setattr(soak, "QUIET", 1)
    assert reason in soak.watch([sys.executable, "-c", code], every=0.2, say=lambda *_: None, **limits)


def test_nothing_is_left_running(monkeypatch):
    import psutil
    before = {p.pid for p in psutil.process_iter()}
    soak.watch([sys.executable, "-c", LOOP + "  # left-behind"], minutes=0.005, max_mb=900, max_cpu=100, every=0.2,
               say=lambda *_: None)
    left = [p for p in psutil.process_iter(["cmdline"]) if p.pid not in before and "left-behind" in " ".join(p.info["cmdline"] or [])]
    assert not left
