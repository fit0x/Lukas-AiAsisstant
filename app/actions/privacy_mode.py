"""Switching Local Only mode by voice. Going back online is confirmed on screen."""
from core import confirm, local_only


def privacy_mode(parameters: dict, player=None) -> str:
    action = str((parameters or {}).get("action", "status")).lower()
    if action == "local":
        if local_only.is_on():
            return "Local Only mode is already on."
        if not local_only.ollama_models():
            return "Not switched: Ollama is not running or has no local model, so nothing could answer offline."
        if not local_only.speech_model_here():
            return "Not switched: the offline speech model is not on this PC yet. Run Install Lukas.cmd once, online."
        local_only.set_on(True)
        return "Local Only mode is on: speech, thinking and voice now run on this PC. The session is restarting."
    if action == "cloud":
        if not local_only.is_on():
            return "Local Only mode is already off."

        def go_online():
            local_only.set_on(False)
            return "Local Only mode is off."

        return confirm.request("privacy-cloud", "Turn Local Only off?",
                               "Lukas will use online services again, so what you say can leave this PC.", go_online)
    return "Local Only mode is on." if local_only.is_on() else "Local Only mode is off: online services are in use."


TOOL = {
    "name": "privacy_mode",
    "description": ("Turn Local Only mode on (everything stays on this PC, no internet) or off, or say which mode is on. "
                    "Use when the user asks to go offline, private or local, or back online."),
    "parameters": {"type": "OBJECT",
                   "properties": {"action": {"type": "STRING", "description": "local | cloud | status"}},
                   "required": ["action"]},
    "handler": privacy_mode,
}
