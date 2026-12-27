# elevenlabs_voice.py — speak with an ElevenLabs voice, or go back to the normal one.

from __future__ import annotations

from core import eleven_voice, outcome


def elevenlabs_voice(parameters: dict, player=None) -> str:
    action = str((parameters or {}).get("action", "status")).strip().lower()
    cfg = eleven_voice.settings()
    ready = bool(cfg.get("api_key") and cfg.get("voice_id"))
    if action == "off":
        eleven_voice.set_enabled(False)
        return outcome.done("elevenlabs_voice", result="using your normal voice")
    if action == "on" and ready:
        eleven_voice.set_enabled(True)
        return outcome.done("elevenlabs_voice", result=f"using the ElevenLabs voice {cfg.get('voice_name', '')}".strip())
    if action in ("setup", "on"):
        if player is None or not hasattr(player, "eleven_setup"):
            return outcome.failed("elevenlabs_voice", "there is no window to open the settings in")
        player.eleven_setup()
        return outcome.done("elevenlabs_voice", result="the ElevenLabs settings are open on screen",
                            note="The user types the key there. Never ask them to say it or paste it to you.")
    state = "on" if eleven_voice.enabled() and ready else "off"
    return outcome.done("elevenlabs_voice", result=f"ElevenLabs voice is {state}; {'set up' if ready else 'not set up yet'}")


TOOL = {
    "name": "elevenlabs_voice",
    "description": (
        "Speak with an ElevenLabs voice. action='setup' opens the box where the user types their key and picks a "
        "voice; 'on' / 'off' switch between it and your normal voice; 'status'."
    ),
    "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING", "description": "setup | on | off | status"}},
                   "required": ["action"]},
    "handler": elevenlabs_voice,
}
