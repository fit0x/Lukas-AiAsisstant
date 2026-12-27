"""
core/lessons.py - learning from what went wrong.

Within one request, every step that failed is remembered; when a later step works, the pair is kept: "this did not work,
that did". Next time the same thing fails, or a similar request comes, the way that worked is put in front of the model.
Only step names and short targets are stored, never text that was typed, messages or page contents.
"""
from __future__ import annotations

import json, re, threading, time

from core.paths import data

FILE = data("memory", "lessons.json")
KEEP = 120
SAFE = ("action", "app", "app_name", "what", "page", "setting", "name", "field", "how", "kind", "keys", "direction")
FAILED = re.compile(r"^\s*(status=(failed|unverified)|that didn't work|could not|couldn't|not (done|changed|found)|it did not run|unknown (tool|action)|failed|missing:|tool '.*' failed)"
                    r"|nothing visible changed|isn't visible|did not (come|start|run)|coordinates don't work|no single program", re.I)
WAITING = re.compile(r"CONFIRMATION_PENDING|confirmation is waiting|status=(ask|started)", re.I)
IGNORE = {"save_memory", "recall_memory", "list_open_apps", "look_at_app", "screen_process", "system_status", "remember_lesson", "undo", "antivirus_scan"}
_lock = threading.RLock()


def _words(s):
    return {w for w in re.findall(r"\w{3,}", str(s).casefold())} - {"the", "and", "you", "please", "lukas", "can", "for", "now", "this", "that", "with", "from"}


def step(name, args):
    bits = ", ".join(f"{k}={str(args[k])[:50]}" for k in SAFE if args.get(k))
    return f"{name}({bits})"


class Lessons:
    def __init__(self, path=FILE):
        self.path, self.request, self.tried, self.began = path, "", [], 0.0
        try:
            self.items = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            self.items = []

    def _save(self):
        self.items = sorted(self.items, key=lambda x: x["last"])[-KEEP:]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), "utf-8")

    def _add(self, want, failed, worked):
        for x in self.items:
            if x["failed"] == failed and x["worked"] == worked:
                x["times"] += 1
                x["last"] = time.time()
                break
        else:
            self.items.append({"want": want[:120], "failed": failed[:160], "worked": worked[:200], "times": 1, "last": time.time()})
        self._save()

    def remember(self, situation, avoid, better):
        """Written by the model, when the user says something went wrong or it finds a better way."""
        with _lock:
            clean = lambda s: " ".join(str(s).split())
            self._add(clean(situation), clean(avoid), clean(better))

    def after(self, name, args, result, request=""):
        """Note how a step went. Returns advice to add to the result, or ''."""
        if name in IGNORE or WAITING.search(str(result)[:400]):
            return ""
        with _lock:
            now = time.time()
            if request != self.request or now - self.began > 240:
                self.request, self.tried, self.began = request, [], now
            this = step(name, args)
            if FAILED.search(str(result)[:500]):
                self.tried.append(this)
                known = [x for x in self.items if x["worked"] and (x["failed"] == this or (x["failed"].split("(")[0] == name and len(_words(x["want"]) & _words(request or this)) >= 2))]
                known.sort(key=lambda x: (x["failed"] == this, x["times"], x["last"]), reverse=True)
                again = self.tried.count(this) > 1
                advice = ("\n[LEARNED] This failed before too. What worked then: " + "; or ".join(dict.fromkeys(x["worked"] for x in known[:2])) + ". Do that now.") if known else \
                         "\n[LEARNED] Do not repeat this step. Try a different way now, with another tool or another target."
                return advice + (" You already tried exactly this in this request." if again else "")
            if self.tried and this not in self.tried:
                self._add(request, self.tried[-1], this)
                self.tried = []
            return ""

    def for_prompt(self, limit=14):
        with _lock:
            best = sorted((x for x in self.items if x["worked"]), key=lambda x: (x["times"], x["last"]), reverse=True)[:limit]
        if not best:
            return ""
        return ("[LEARNED FROM EXPERIENCE]\nWays that failed on this computer and what worked instead. Start with what worked.\n"
                + "\n".join(f"- {x['want'] or 'In general'}: not {x['failed']}, but {x['worked']}" for x in best) + "\n\n")


lessons = Lessons()
