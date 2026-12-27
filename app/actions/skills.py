# skills.py — procedures the user teaches Lukas: "remember how to start my bot".
#
# A skill is a name and its steps in words. Running one hands the steps back to
# the assistant, which carries them out with its ordinary tools, so anything that
# normally asks for approval still does.

from __future__ import annotations

import json
import re
from pathlib import Path

from core import confirm, outcome

STORE = Path(__file__).resolve().parent.parent.parent / "data" / "skills.json"


def load() -> dict:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def _key(name: str) -> str:
    return " ".join(re.findall(r"\w+", name.lower()))


def _find(data: dict, name: str):
    wanted = set(_key(name).split())
    if _key(name) in data:
        return _key(name)
    scored = sorted(((len(wanted & set(k.split())) / max(1, len(wanted | set(k.split()))), k) for k in data), reverse=True)
    return scored[0][1] if scored and scored[0][0] >= 0.5 else None


def skills(parameters: dict, player=None) -> str:
    p = parameters or {}
    action = str(p.get("action", "list")).strip().lower()
    name = str(p.get("name", "")).strip()
    data = load()
    if action == "list":
        return outcome.done("skills", result=", ".join(v["name"] for v in data.values()) or "no skills saved yet")
    if action == "save":
        steps = str(p.get("steps", "")).strip()
        if not _key(name) or not steps:
            return outcome.failed("skills", "a skill needs a name and its steps", hint="ask the user for the steps")

        def run():
            fresh = load()
            fresh[_key(name)] = {"name": name, "steps": steps[:4000]}
            _save(fresh)
            return outcome.done("skills", result=f"saved the skill '{name}'")
        if player:
            player.show_content(f"SKILL — {name}", steps)
        return confirm.request("skills_save", f"Save the skill '{name}'?", steps[:900], run)
    key = _find(data, name)
    if not key:
        return outcome.failed("skills", f"no skill called '{name}'",
                              hint="saved: " + (", ".join(v["name"] for v in data.values()) or "none"))
    if action == "forget":
        gone = data.pop(key)
        _save(data)
        return outcome.done("skills", result=f"forgot '{gone['name']}'")
    if action == "run":
        return (f"The user saved these steps for '{data[key]['name']}' and asked you to do them now:\n"
                f"{data[key]['steps']}\n"
                "Carry them out one by one with your tools. Anything that needs approval still needs it. "
                "Say if a step fails.")
    return outcome.done("skills", result=data[key]["steps"])           # show


TOOL = {
    "name": "skills",
    "description": (
        "Procedures the user teaches you. 'remember how to start my Discord bot' -> action='save' with a short "
        "`name` and numbered `steps` (ask for them if you don't know them; the user confirms on screen). "
        "'start my Discord bot' or 'do the X skill' -> action='run'. Also 'list', 'show', 'forget'. "
        "Check here before saying you don't know how to do something of theirs."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "list | save | run | show | forget"},
            "name": {"type": "STRING"},
            "steps": {"type": "STRING", "description": "numbered steps, with exact folders and commands"},
        },
        "required": ["action"],
    },
    "handler": skills,
}
