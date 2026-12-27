# mood_mode.py — opt in to Lukas adapting to how you sound. Off until asked; no mood is ever written down.

from __future__ import annotations

from core import outcome
from memory.config_manager import load_api_keys, update_config

GUIDE = (
    "[MOOD — the user turned this on]\n"
    "Notice how they sound and what they say: tired, stressed, frustrated, excited, relaxed. Adapt quietly: slower "
    "and gentler when they are stressed or low, shorter when they are in a hurry, share the energy when they are "
    "pleased. Never announce or label their mood unless they ask, never save it to memory, and never act as a "
    "therapist. If they seem to be in real distress or danger, say so kindly and suggest someone who can help."
)


def guide() -> str:
    return GUIDE if load_api_keys().get("mood_aware") else ""


def mood_mode(parameters: dict, player=None) -> str:
    action = str((parameters or {}).get("action", "status")).strip().lower()
    if action in ("on", "off"):
        update_config(mood_aware=action == "on")
    if action == "on":
        return outcome.done("mood_mode", result="on from now. Follow this: " + GUIDE)
    if action == "off":
        return outcome.done("mood_mode", result="off from now: stop adapting to their mood.")
    return outcome.done("mood_mode", result="on" if load_api_keys().get("mood_aware") else "off")


TOOL = {
    "name": "mood_mode",
    "description": ("Whether you adapt to how the user sounds (mood-aware replies). Only when the user asks: "
                    "action='on', 'off' or 'status'. Never turn it on by yourself."),
    "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING", "description": "on | off | status"}},
                   "required": ["action"]},
    "handler": mood_mode,
}
