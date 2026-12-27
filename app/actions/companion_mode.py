# companion_mode.py — turn Lukas's unprompted remarks on or off.

from __future__ import annotations

from core import companion, outcome


def companion_mode(parameters: dict, player=None) -> str:
    action = str((parameters or {}).get("action", "status")).strip().lower()
    if action in ("on", "off"):
        companion.set_enabled(action == "on")
    state = "on: you comment when something on the screen is worth it" if companion.enabled() else "off: you only speak when spoken to"
    return outcome.done("companion_mode", result=f"companion is {state}")


TOOL = {
    "name": "companion_mode",
    "description": (
        "Whether you speak up on your own about what is on the screen (warnings, tips, ideas, chat). "
        "action='off' when the user says to be quiet or stop commenting, 'on' when they want it back, 'status'."
    ),
    "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING", "description": "on | off | status"}},
                   "required": ["action"]},
    "handler": companion_mode,
}
