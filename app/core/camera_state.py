"""core/camera_state.py — know whenever the webcam is open, so the screen can say so."""
from __future__ import annotations

import threading
from contextlib import contextmanager

_sink = None            # callable(bool)
_open = 0
_lock = threading.Lock()


def set_sink(fn) -> None:
    global _sink
    _sink = fn


def _tell(state: bool) -> None:
    if _sink:
        try:
            _sink(state)
        except RuntimeError:        # the window is closing
            pass


@contextmanager
def open_camera():
    """Wrap every use of the webcam in this."""
    global _open
    with _lock:
        _open += 1
    _tell(True)
    try:
        yield
    finally:
        with _lock:
            _open -= 1
            last = _open == 0
        if last:
            _tell(False)
