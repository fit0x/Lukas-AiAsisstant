"""core/emergency.py — one key that stops everything Lukas is doing.

Press Ctrl+Alt+X anywhere. Background jobs register their stop switch here; the
window adds the speech, the camera, pending questions and drawings.
"""
from __future__ import annotations

import sys
import threading

HOTKEY = "Ctrl+Alt+X"

_lock = threading.Lock()
_events: list = []
_callbacks: list = []


def watch(event: threading.Event) -> None:
    """A job's stop switch, to be thrown by the emergency stop."""
    with _lock:
        _events[:] = [e for e in _events if not e.is_set()]
        _events.append(event)


def on_stop(callback) -> None:
    with _lock:
        _callbacks.append(callback)


def busy() -> bool:
    """True while any background job is working on the screen."""
    with _lock:
        return any(not e.is_set() for e in _events)


def stop_all() -> int:
    """Stop every job. Returns how many were running."""
    with _lock:
        running = [e for e in _events if not e.is_set()]
        for event in running:
            event.set()
        _events.clear()
        callbacks = list(_callbacks)
    for callback in callbacks:
        try:
            callback()
        except Exception as e:
            print(f"[Emergency] {type(e).__name__}: {e}")
    return len(running)


def hotkey_down() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    state = ctypes.windll.user32.GetAsyncKeyState
    return all(state(key) & 0x8000 for key in (0x11, 0x12, 0x58))       # Ctrl, Alt, X
