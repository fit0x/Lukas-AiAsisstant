"""The screen that is looked at is the one holding the window in front."""
import ctypes
import os
import sys
from types import SimpleNamespace

import pytest

from core.screenview import active_monitor

LEFT = {"left": -1920, "top": 0, "width": 1920, "height": 1080}
MAIN = {"left": 0, "top": 0, "width": 1536, "height": 864}
SCT = SimpleNamespace(monitors=[{"left": -1920, "top": 0, "width": 3456, "height": 1080}, MAIN, LEFT])


@pytest.mark.skipif(sys.platform != "win32", reason="Windows calls")
def test_follows_the_front_window_but_not_lukas_himself(monkeypatch):
    front = {"box": (-1500, 100, -500, 900), "pid": 1}

    def rect(_w, ref):
        ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = front["box"]
        return 1

    def owner(_w, ref):
        ref._obj.value = front["pid"]

    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=SimpleNamespace(
        GetForegroundWindow=lambda: 1, GetWindowRect=rect, GetWindowThreadProcessId=owner)))
    assert active_monitor(SCT) is LEFT
    front["pid"] = os.getpid()
    assert active_monitor(SCT) is MAIN
    front.update(pid=1, box=(9000, 9000, 9100, 9100))
    assert active_monitor(SCT) is MAIN
