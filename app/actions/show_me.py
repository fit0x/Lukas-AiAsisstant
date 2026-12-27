# show_me.py — point at things on the screen instead of clicking them.

from __future__ import annotations

from core import outcome


def show_me(parameters: dict, player=None) -> str:
    p = parameters or {}
    what = str(p.get("what", "")).strip()
    if player is None or not hasattr(player, "highlight"):
        return outcome.failed("show_me", "there is no window to draw from")
    if str(p.get("action", "")).strip().lower() == "clear":
        player.highlight(0, 0, 0, 0, "")
        return outcome.done("show_me", result="cleared")
    if not what:
        return outcome.failed("show_me", "say what to point at")
    try:
        from core import screen_tools
        target, _view = screen_tools.find(what, str(p.get("app", "")).strip())
    except Exception as e:
        return outcome.failed("show_me", f"I could not find '{what}' on the screen: {e}")
    if target is None:
        return outcome.failed("show_me", f"I can't see '{what}' on the screen",
                              hint="open the right window or menu first, then ask again")
    if hasattr(target, "width"):
        box = (target.left, target.top, target.width, target.height)
    else:                                                   # found by sight: a point only
        box = (target.x - 30, target.y - 22, 60, 44)
    note = str(p.get("note", "")).strip() or what
    player.highlight(*box, note[:120])
    return outcome.done("show_me", result=f"highlighted '{what}'",
                        note="Tell the user what to press. You are told when they click it; then show the next step.")


TOOL = {
    "name": "show_me",
    "description": (
        "Draw on the screen over any application: a box around a button or setting, an arrow and a short caption. "
        "Use for 'show me where...', 'where do I click', 'guide me through'. It does NOT click: the user does. "
        "For several steps, show one, wait until the user has clicked it, then call again for the next."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "what": {"type": "STRING", "description": "the control, by name or by what it looks like and where"},
            "note": {"type": "STRING", "description": "short caption, in the user's language"},
            "app": {"type": "STRING", "description": "program it is in; leave out for the one in front"},
            "action": {"type": "STRING", "description": "'clear' removes the drawing"},
        },
        "required": [],
    },
    "handler": show_me,
}
