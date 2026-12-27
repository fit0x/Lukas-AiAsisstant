# hands_free.py — turn the wake word and the hand gestures on and off.

from __future__ import annotations

from core import gestures, outcome, wakeword


def hands_free(parameters: dict, player=None) -> str:
    p = parameters or {}
    feature = str(p.get("feature", "")).strip().lower()
    action = str(p.get("action", "status")).strip().lower()
    if feature == "wake_word":
        if action in ("on", "off"):
            wakeword.gate().set_enabled(action == "on")
            if action == "on":
                return outcome.done("hands_free", result="wake word on: say 'Hey Lukas' before speaking; "
                                    "after 45 quiet seconds he waits for the name again")
            return outcome.done("hands_free", result="wake word off: always listening")
        return outcome.done("hands_free", result="wake word is " + ("on" if wakeword.gate().enabled else "off"))
    if feature == "gestures":
        if action == "off":
            gestures.hands.end()
            return outcome.done("hands_free", result="gestures off, camera released")
        if action == "on":
            if player is None or not hasattr(player, "gesture"):
                return outcome.failed("hands_free", "there is no window for gestures to work on")
            if not gestures.MODEL.is_file():
                return outcome.failed("hands_free", "the hand model is not downloaded")
            gestures.hands.start(player.gesture)
            return outcome.done("hands_free", result="gestures on. " + gestures.HELP)
        return outcome.done("hands_free", result="gestures are " + ("on" if gestures.hands.running() else "off"))
    return outcome.failed("hands_free", "say which: wake_word or gestures")


TOOL = {
    "name": "hands_free",
    "description": (
        "Optional hands-free controls, both off unless the user asks. feature='wake_word' (only listen after "
        "'Hey Lukas') or 'gestures' (webcam hand gestures); action='on' | 'off' | 'status'. Turn gestures on only "
        "when the user asks, since it opens the camera."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {"feature": {"type": "STRING", "description": "wake_word | gestures"},
                       "action": {"type": "STRING", "description": "on | off | status"}},
        "required": ["feature", "action"],
    },
    "handler": hands_free,
}
