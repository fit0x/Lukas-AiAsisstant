# lukas_screen.py — open and show things inside Lukas's own window.

from __future__ import annotations

import os
from pathlib import Path

from core import outcome

_PAGE = {"back", "forward", "reload", "read", "click", "type", "scroll"}


def _folder(name: str) -> str:
    """The user's usual folders by their everyday names, else the path as given."""
    home = Path.home()
    known = {"downloads": home / "Downloads", "documents": home / "Documents", "pictures": home / "Pictures",
             "photos": home / "Pictures", "videos": home / "Videos", "music": home / "Music", "desktop": home / "Desktop"}
    key = name.strip().lower().replace("my ", "").replace(" folder", "")
    if key in known:
        one = home / "OneDrive" / known[key].name
        return str(known[key] if known[key].is_dir() else one)
    return os.path.expandvars(os.path.expanduser(name.strip().strip('"')))


def lukas_screen(parameters: dict, player=None) -> str:
    p = parameters or {}
    action = str(p.get("action", "open")).strip().lower()
    target = str(p.get("target", "")).strip()
    if player is None or not hasattr(player, "stage"):
        return outcome.failed("lukas_screen", "there is no window to show it in")
    if action == "open":
        if not target:
            return outcome.failed("lukas_screen", "say what to open")
        path = _folder(target)
        ok, result = player.stage("open_path" if os.path.exists(path) else "open_url", path if os.path.exists(path) else target)
    elif action in ("show_panels", "hide_panels", "close") or action in _PAGE:
        ok, result = player.stage(action, target, enter=bool(p.get("enter")))
    else:
        return outcome.failed("lukas_screen", f"unknown action '{action}'")
    if not ok:
        return outcome.failed("lukas_screen", result)
    if action == "read":
        return outcome.untrusted("web", result)
    return outcome.done("lukas_screen", result=result)


TOOL = {
    "name": "lukas_screen",
    "description": (
        "Show things inside your own window. action='open' with `target`: a website or search words (opens in your "
        "built-in browser), or a full path or folder name (pictures, videos, music, PDF, documents, text, folders). "
        "Use this by default for 'open/show ...' websites, searches and files, unless the user asks for Chrome or "
        "another program. In your browser: 'read' the page, 'click' (`target` = the words on the link or button), "
        "'type' (`target` = text, `enter`), 'scroll' (up/down), 'back', 'forward', 'reload'. 'close' returns to the "
        "empty screen; 'show_panels' / 'hide_panels' toggle the full dashboard."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "open | close | read | click | type | scroll | back | forward | reload | show_panels | hide_panels"},
            "target": {"type": "STRING"},
            "enter": {"type": "BOOLEAN", "description": "press Enter after typing"},
        },
        "required": ["action"],
    },
    "handler": lukas_screen,
}
