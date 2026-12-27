# voice_effect.py — pick how Lukas sounds.

from __future__ import annotations

from core import outcome, voicefx


def voice_effect(parameters: dict, player=None) -> str:
    effect = str((parameters or {}).get("effect", "")).strip().lower()
    if not effect:
        return outcome.done("voice_effect", result=f"now '{voicefx.current()}'; choices: {', '.join(voicefx.EFFECTS)}")
    effect = {"normal": "none", "off": "none"}.get(effect, effect)
    if effect not in voicefx.EFFECTS:
        return outcome.failed("voice_effect", f"no effect called '{effect}'", hint=", ".join(voicefx.EFFECTS))
    voicefx.choose(effect)
    return outcome.done("voice_effect", result=f"your voice is now '{effect}'")


TOOL = {
    "name": "voice_effect",
    "description": "Change how your own voice sounds: none, deep, high, robot, echo or radio. Leave `effect` empty to ask which is on.",
    "parameters": {"type": "OBJECT", "properties": {"effect": {"type": "STRING"}}, "required": []},
    "handler": voice_effect,
}
