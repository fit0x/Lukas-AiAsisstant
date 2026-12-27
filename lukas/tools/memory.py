import datetime as dt, time
from . import tool
from ..store import db


@tool("memory", "Set a reminder. Use the user's local time.", {
    "when": "ISO date and time, for example 2027-01-05T09:00", "text": "What to remind",
    "repeat": "none, daily or weekly"}, optional=("repeat",))
async def add_reminder(ctx, when, text, repeat="none"):
    due = dt.datetime.fromisoformat(when).astimezone()
    if due.timestamp() < time.time():
        return "That time is in the past. Ask the user for a future time."
    if repeat not in ("none", "daily", "weekly"):
        return "repeat must be none, daily or weekly"
    db.run("insert into reminders(due,text,repeat) values(?,?,?)", due.timestamp(), text, repeat)
    return f"Reminder saved for {due:%A %Y-%m-%d %H:%M}, repeat: {repeat}"


@tool("memory", "List upcoming reminders with their ids")
async def list_reminders(ctx):
    rows = db.rows("select * from reminders where done=0 order by due")
    return "\n".join(f"{r['id']}: {dt.datetime.fromtimestamp(r['due']):%Y-%m-%d %H:%M} {r['text']} ({r['repeat']})" for r in rows) or "No reminders."


@tool("memory", "Cancel a reminder", {"id": ("integer", "Reminder id")})
async def cancel_reminder(ctx, id):
    return "Cancelled." if db.run("update reminders set done=1 where id=? and done=0", int(id)).rowcount else "No such reminder."


@tool("memory", "Remember a lasting fact or preference the user asked you to keep. Never passwords or card numbers.", {"fact": "The fact"})
async def remember(ctx, fact):
    db.run("insert into facts(ts,text,private) values(?,?,?)", time.time(), fact, ctx.level)
    return "Remembered."


@tool("memory", "Forget remembered facts containing some text", {"text": "Text to match"}, risk="ask")
async def forget(ctx, text):
    return f"Forgot {db.run('delete from facts where instr(lower(text), lower(?))>0', text).rowcount} fact(s)."


def due_reminders(now=None):
    """Return reminders that are due and schedule repeats."""
    now = now or time.time()
    rows = db.rows("select * from reminders where done=0 and due<=?", now)
    for r in rows:
        if r["repeat"] in ("daily", "weekly"):
            step = dt.timedelta(days=1 if r["repeat"] == "daily" else 7)
            nxt = dt.datetime.fromtimestamp(r["due"])       # local wall-clock time
            while nxt.timestamp() <= now:
                nxt += step
            db.run("update reminders set due=? where id=?", nxt.timestamp(), r["id"])
        else:
            db.run("update reminders set done=1 where id=?", r["id"])
    return rows
