"""core/pointer.py — borrowing the real mouse pointer.

Windows has a single pointer. Each of Lukas's clicks borrows it for a split
second and puts it straight back where the user had it.
"""
from __future__ import annotations

import sys
import time
from contextlib import contextmanager

SETTLE = 0.05            # let the program read the click before the pointer leaves


def real_position():
    """Where the user's pointer is, or None off Windows."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    at = wintypes.POINT()
    return (at.x, at.y) if ctypes.windll.user32.GetCursorPos(ctypes.byref(at)) else None


def _put(position) -> None:
    import ctypes
    ctypes.windll.user32.SetCursorPos(int(position[0]), int(position[1]))


@contextmanager
def borrowed():
    """Use the real pointer inside this block; it goes home afterwards."""
    home = real_position()
    try:
        yield
    finally:
        if home:
            time.sleep(SETTLE)
            _put(home)


def front_centre() -> tuple | None:
    """The middle of the window in front, for scrolling when no spot was named."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    rect = wintypes.RECT()
    if not user32.GetWindowRect(user32.GetForegroundWindow(), ctypes.byref(rect)):
        return None
    return ((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)


def esc_pressed() -> bool:
    """True if Esc is down, or was pressed since the last time this was asked."""
    if sys.platform != "win32":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8001)
