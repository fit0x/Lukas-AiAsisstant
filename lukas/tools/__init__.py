"""Tool registry.

risk:   "safe" runs directly, "ask" always needs approval,
        "leak" needs approval once personal data has been read (it could carry data out).
source: where personal data comes from. Results from private sources stay with the local model.
"""
from dataclasses import dataclass
from typing import Callable

TOOLS = {}


@dataclass
class Tool:
    fn: Callable
    schema: dict
    group: str
    risk: str
    source: str
    preview: Callable = None     # returns the real target, shown in the approval


def tool(group, desc, params=None, optional=(), risk="safe", source="", preview=None):
    def wrap(fn):
        props = {k: ({"type": v[0], "description": v[1]} if isinstance(v, tuple) else {"type": "string", "description": v})
                 for k, v in (params or {}).items()}
        TOOLS[fn.__name__] = Tool(fn, {"name": fn.__name__, "description": desc, "parameters": {
            "type": "object", "properties": props, "required": [k for k in props if k not in optional]}}, group, risk, source, preview)
        return fn
    return wrap


# Small models do badly with many tools, so offer only the groups a request hints at.
HINTS = {
    "web": "search google weather news price who when what why how latest بحث طقس جو اخبار أخبار سعر من متى ما كيف ليش لماذا",
    "pc": "open launch close app volume mute screenshot lock shutdown restart battery cpu ram window type clipboard music play pause افتح شغل سكر اغلق صوت شاشة اطفي بطارية برنامج",
    "files": "file folder document download desktop pdf move rename delete find ملف مجلد مستند احذف انقل",
    "mail": "email mail gmail outlook inbox calendar meeting event schedule reply بريد ايميل إيميل موعد اجتماع تقويم",
    "browser": "website site page panel server bot fadehost logs console click sign login موقع سيرفر بوت لوحة صفحة",
    "memory": "remember forget remind reminder alarm timer every daily ذكرني تذكر تذكير منبه انسى",
}


def pick(text, groups, limit):
    text = text.lower()
    words = set("".join(c if c.isalnum() else " " for c in text).split())
    scores = {g: sum((w in words) if w.isascii() else (w in text) for w in h.split()) for g, h in HINTS.items()}
    order = sorted(scores, key=lambda g: (g in groups, scores[g]), reverse=True)
    chosen = [g for g in order if g in groups or scores[g]][:3] or ["web", "memory"]
    return [t.schema for g in chosen for t in TOOLS.values() if t.group == g][:limit]


from . import accounts, browser, memory, pc, web  # noqa: E402,F401
