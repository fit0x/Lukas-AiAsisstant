"""core/offline_commands.py — what Lukas can do in Local Only mode, by fixed phrases only.

The small offline model opened apps nobody asked for, so it is never asked: a sentence either matches a phrase here or
it is conversation. Opening and closing an app waits for CONFIRM on the screen. English only, like the offline voice.
"""
from __future__ import annotations

import re
from datetime import datetime

from core import confirm, installed_apps

_POLITE = re.compile(r"^(?:(?:hey|hi|ok|okay|so|and|please|lukas|lucas|luke|can you|could you|will you|would you)\b[\s,.!]*)+",
                     re.I)
_APP = r"(?:the |my |up )*(?P<app>.+?)(?: app| application| program)?"
_OPEN = re.compile(rf"(?P<verb>open|launch|start|run) {_APP}", re.I)
_CLOSE = re.compile(rf"(?:close|quit|exit) {_APP}", re.I)
_WINDOW = re.compile(rf"(?P<verb>minimi[sz]e|maximi[sz]e|switch to|focus(?: on)?|bring up) {_APP}", re.I)
_LEVEL = re.compile(r"(?:set|turn|put|change) (?:the )?(?:volume|sound) (?:up |down )?(?:to|at) (?P<n>\d{1,3})(?: ?%| percent)?", re.I)
_LOUDER = re.compile(r"(?:turn (?:it|the (?:volume|sound)) up|turn up the (?:volume|sound)|volume up|louder)", re.I)
_QUIETER = re.compile(r"(?:turn (?:it|the (?:volume|sound)) down|turn down the (?:volume|sound)|volume down|quieter)", re.I)
_MUTE = re.compile(r"(?P<un>un)?mute(?: (?:the )?(?:computer|volume|sound|pc|it))?", re.I)
_TIME = re.compile(r"(?:what(?:'s| is) the time|what time is it|tell me the time)(?: now| right now)?", re.I)
_DATE = re.compile(r"(?:what(?:'s| is) (?:the |today'?s )date(?: today)?|what day is (?:it|today)(?: today)?)", re.I)


def _ask(verb: str, name: str, run) -> str:
    if confirm.pending_title():
        return "Something is already waiting for your answer on the screen."
    said = confirm.request(f"offline-{verb}", f"{verb.capitalize()} {name}?", "You asked for this out loud, offline.", run)
    return (f"Press confirm on the screen and I'll {verb} {name}." if said.startswith("[CONFIRMATION_PENDING]")
            else f"I couldn't ask you on the screen, so I didn't {verb} {name}.")


def run(text: str, player=None) -> str | None:
    """Do what the sentence says and return what to answer, or None when it is just conversation."""
    text = _POLITE.sub("", " ".join(text.split())).rstrip(" .!?")
    text = re.sub(r"[,\s]+(?:please|lukas|lucas|for me|now)$", "", text, flags=re.I)

    if _TIME.fullmatch(text):
        return datetime.now().strftime("It's %I:%M %p.").replace(" 0", " ")
    if _DATE.fullmatch(text):
        return f"It's {datetime.now():%A}, {datetime.now().day} {datetime.now():%B}."

    from actions import computer_settings as pc
    if m := _LEVEL.fullmatch(text):
        level = min(100, int(m["n"]))
        pc.volume_set(level)
        return f"Volume at {level} percent."
    if _LOUDER.fullmatch(text):
        pc.volume_up()
        return "Louder."
    if _QUIETER.fullmatch(text):
        pc.volume_down()
        return "Quieter."
    if m := _MUTE.fullmatch(text):
        pc.mute_set(not m["un"])
        return "Sound on." if m["un"] else "Muted."

    if m := _OPEN.fullmatch(text):
        app = installed_apps.find(m["app"])         # only programs Windows lists: never a path, command or address
        if app is None:
            return f"I can't find an app called {m['app']}." if m["verb"].lower() in ("open", "launch") else None
        from actions.open_app import open_app
        return _ask("open", app.name, lambda: open_app({"app_name": app.name}, player=player))
    if m := _CLOSE.fullmatch(text):
        from actions.computer_control import _close_app
        from core import appidentity
        if not appidentity.running(m["app"]):
            return f"{m['app']} isn't running."
        return _ask("close", m["app"], lambda: _close_app(m["app"]))
    if m := _WINDOW.fullmatch(text):
        from actions.window_control import window_control
        from core import outcome
        verb = m["verb"].lower()
        action = "minimize" if verb.startswith("mini") else "maximize" if verb.startswith("maxi") else "focus"
        failed = outcome.is_problem(window_control({"action": action, "app": m["app"]}, player=player))
        return f"I couldn't do that with {m['app']}." if failed else "Done."
    return None
