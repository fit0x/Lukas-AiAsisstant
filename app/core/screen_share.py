"""core/screen_share.py — one JPEG of this PC's screen, for the phone to show."""
from __future__ import annotations

import io
import sys


def _cursor():
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    at = wintypes.POINT()
    return (at.x, at.y) if ctypes.windll.user32.GetCursorPos(ctypes.byref(at)) else None


def grab(max_width: int = 1440, quality: int = 60) -> bytes:
    """The screen in use, with a ring where the mouse is."""
    import mss
    from PIL import Image, ImageDraw

    from core.screenview import active_monitor

    with mss.mss() as sct:
        screen = active_monitor(sct)
        shot = sct.grab(screen)
    image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    at = _cursor()
    if at:                                          # the capture itself has no mouse pointer
        x, y = at[0] - screen["left"], at[1] - screen["top"]
        draw = ImageDraw.Draw(image)
        draw.ellipse((x - 14, y - 14, x + 14, y + 14), outline=(0, 212, 255), width=4)
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill=(0, 212, 255))
    if image.width > max_width:
        image = image.resize((max_width, round(image.height * max_width / image.width)), Image.BILINEAR)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()
