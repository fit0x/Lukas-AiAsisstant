"""
core/chrome_data.py - what is in the user's Google Chrome: open tabs, history, bookmarks and downloads.

Read-only, from the files Chrome keeps for this Windows user. Saved passwords, cookies and card details are never opened.
"""
from __future__ import annotations

import datetime as dt, json, os, re, shutil, sqlite3, tempfile, time
from pathlib import Path
from urllib.parse import urlsplit

from core import outcome, screenview

ROOT = Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data"
EPOCH = 11644473600            # Chrome counts from 1601


def profiles():
    return [p for p in [ROOT / "Default", *sorted(ROOT.glob("Profile *"))] if (p / "History").exists() or (p / "Bookmarks").exists()]


def short(url):
    """The address without what follows '?', which can hold private codes."""
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}{u.path}"[:140]


def _query(path, sql, args=()):
    """Chrome keeps the file locked while it runs, so a private copy is read and removed again."""
    folder = tempfile.mkdtemp(prefix="lukas-")
    try:
        for end in ("", "-wal"):
            if Path(str(path) + end).exists():
                shutil.copyfile(str(path) + end, os.path.join(folder, "db" + end))
        con = sqlite3.connect(os.path.join(folder, "db"))
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def history(search="", days=1, limit=40):
    since = int((time.time() - max(1, min(90, days)) * 86400 + EPOCH) * 1e6)
    words = re.findall(r"\w+", search)[:6]
    where = "".join(" and (urls.title like ? or urls.url like ?)" for _ in words)
    args = [since] + [f"%{w}%" for w in words for _ in (0, 1)]
    rows = {}
    for p in profiles():
        if (p / "History").exists():
            for title, url, when, n in _query(p / "History", "select urls.title, urls.url, max(visits.visit_time), count(*) from visits join urls on urls.id=visits.url "
                                              f"where visits.visit_time>?{where} group by urls.url order by 3 desc limit 200", args):
                key = (title or short(url), urlsplit(url).netloc)
                if key not in rows or rows[key][2] < when:
                    rows[key] = (title, short(url), when, n + (rows[key][3] if key in rows else 0))
    best = sorted(rows.values(), key=lambda r: -r[2])[:limit]
    return [{"title": t or u, "url": u, "time": dt.datetime.fromtimestamp(w / 1e6 - EPOCH), "visits": n} for t, u, w, n in best]


def bookmarks(search=""):
    words, out = [w.casefold() for w in re.findall(r"\w+", search)], []

    def walk(node, folder):
        if node.get("type") == "url":
            if all(w in (node["name"] + node["url"]).casefold() for w in words):
                out.append((folder, node["name"], short(node["url"])))
        for child in node.get("children", []):
            walk(child, node.get("name", folder))
    for p in profiles():
        try:
            for root in json.loads((p / "Bookmarks").read_text("utf-8"))["roots"].values():
                if isinstance(root, dict):
                    walk(root, "")
        except (OSError, ValueError, KeyError):
            continue
    return out[:80]


def downloads(limit=25):
    out = []
    for p in profiles():
        if (p / "History").exists():
            out += _query(p / "History", "select target_path, start_time, total_bytes, state from downloads order by start_time desc limit ?", (limit,))
    out.sort(key=lambda r: -r[1])
    return [(os.path.basename(t), dt.datetime.fromtimestamp(w / 1e6 - EPOCH), n, {1: "finished", 0: "running"}.get(s, "stopped")) for t, w, n, s in out[:limit]]


def tabs():
    """Tabs of every Chrome window, also behind other windows, without bringing it to the front."""
    from pywinauto import Desktop
    out = []
    for w in screenview.taskbar_windows():
        if w["process"].lower() != "chrome.exe":
            continue
        front = re.sub(r" - Google Chrome.*$", "", w["title"])
        found = []
        try:
            window = Desktop(backend="uia").window(handle=w["hwnd"])
            found = [t.element_info.name for t in window.descendants(control_type="TabItem")]
        except Exception as e:
            print(f"[Chrome] tabs not read: {type(e).__name__}")
        out.append({"front": front, "minimized": w["minimized"], "tabs": [t for t in found if t.strip()] or [front]})
    return out


def report(p):
    what, search = p["what"].lower(), str(p.get("search", ""))
    if what == "tabs":
        rows = tabs()
        text = "\n".join(f"Window {i}{' (minimised)' if w['minimized'] else ''}, showing: {w['front']}\n" + "\n".join(f"  - {t[:110]}" for t in w["tabs"]) for i, w in enumerate(rows, 1))
        return outcome.untrusted("chrome", text or "Chrome has no window open.")
    if what == "history":
        days = int(p.get("days") or 1)
        rows = history(search, days)
        return outcome.untrusted("chrome", "\n".join(f"{r['time']:%a %d %b %H:%M} | {r['title'][:100]} | {r['url']}" for r in rows) or f"Nothing found in the last {days} day(s).")
    if what == "bookmarks":
        return outcome.untrusted("chrome", "\n".join(f"{f}: {n[:80]} | {u}" for f, n, u in bookmarks(search)) or "No bookmarks match.")
    if what == "downloads":
        return outcome.untrusted("chrome", "\n".join(f"{t:%a %d %b %H:%M} | {n} | {b / 1e6:.1f} MB | {s}" for n, t, b, s in downloads()) or "No downloads.")
    return "what must be tabs, history, bookmarks or downloads"
