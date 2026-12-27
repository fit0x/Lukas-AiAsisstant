# second_brain.py — search the notes and projects the user has allowed Lukas to read.
#
# Only folders the user confirmed on screen are read. Files that hold secrets are
# never opened, and anything that looks like a key or password inside other files
# is blanked before it goes anywhere.

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
from pathlib import Path

import numpy as np

from core import confirm, embed, outcome

ROOT = Path(__file__).resolve().parent.parent.parent
FOLDERS = ROOT / "data" / "brain_folders.json"
INDEX = ROOT / "data" / "brain.db"

TEXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json", ".md", ".txt", ".rst", ".yaml", ".yml", ".toml",
        ".ini", ".cfg", ".html", ".css", ".java", ".kt", ".cs", ".cpp", ".c", ".h", ".go", ".rs", ".php", ".rb", ".lua",
        ".sh", ".ps1", ".bat", ".sql", ".ipynb", ".csv", ".xml"}
DOCUMENTS = {".pdf", ".docx"}
SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", "dist", "build", "target", ".next",
             ".idea", ".vscode", "site-packages", "appdata", "$recycle.bin"}
SECRET_FILES = re.compile(r"(^\.env)|secret|credential|password|passwd|token|api[_-]?key|cookie|wallet|^id_(rsa|ed25519)"
                          r"|\.(pem|key|pfx|p12|kdbx|keystore|jks|db|sqlite|bin)$", re.I)
SECRETS = (
    re.compile(r"(?i)((?:token|secret|api[_-]?key|apikey|password|passwd|pwd|authorization|client[_-]?secret)"
               r"[\"']?\s*[:=]\s*[\"'f]*)([^\s\"',;(){}]{8,})"),
    re.compile(r"()([MNO][A-Za-z\d_-]{23,28}\.[\w-]{6}\.[\w-]{27,})"),               # Discord bot token
    re.compile(r"()(AIza[0-9A-Za-z_\-]{35}|sk-[A-Za-z0-9_\-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|xox[baprs]-[\w-]{10,})"),
    re.compile(r"()(https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\S+)"),
    re.compile(r"(?s)()(-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z))"),
)
MAX_BYTES = 1_500_000
MAX_FILES = 15_000
CHUNK, OVERLAP = 40, 8           # lines

_lock = threading.Lock()


def redact(text: str) -> str:
    def hide(m):
        value = m.group(2)
        # a variable or a call on the right hand side is code, not a secret
        if m.group(1) and re.match(r"(os\.|process\.env|config|self\.|env\[|getenv|[A-Za-z_]+\.)", value):
            return m.group(0)
        return m.group(1) + "[hidden]"

    for pattern in SECRETS:
        text = pattern.sub(hide, text)
    return text


def folders() -> list:
    try:
        return [f for f in json.loads(FOLDERS.read_text(encoding="utf-8")) if Path(f).is_dir()]
    except (OSError, ValueError):
        return []


def _save_folders(items: list) -> None:
    FOLDERS.parent.mkdir(parents=True, exist_ok=True)
    FOLDERS.write_text(json.dumps(items, indent=1), encoding="utf-8")


def _walk(folder: str):
    for base, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".")]
        for name in files:
            ext = os.path.splitext(name)[1].lower()
            if ext in TEXT | DOCUMENTS and not SECRET_FILES.search(name):
                yield os.path.join(base, name)


def _lines(path: str) -> list:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        from PyPDF2 import PdfReader
        text = "\n".join((page.extract_text() or "") for page in PdfReader(path).pages[:200])
    elif ext == ".docx":
        import docx
        text = "\n".join(p.text for p in docx.Document(path).paragraphs)
    else:
        text = Path(path).read_bytes().decode("utf-8", "replace")
    return redact(text).splitlines()


def _words(text: str) -> str:
    """Extra words hidden inside names: trackYouTube_videos -> track you tube videos."""
    parts = []
    for name in set(re.findall(r"[A-Za-z][A-Za-z0-9_]{3,}", text)):
        split = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).replace("_", " ")
        if split != name:
            parts.append(split + " " + split.replace(" ", ""))
    return " ".join(parts)


def _db() -> sqlite3.Connection:
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(INDEX, timeout=20)
    db.execute("CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, stamp TEXT)")
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(path, start UNINDEXED, body, words, "
               "tokenize='unicode61 remove_diacritics 2')")
    db.execute("CREATE TABLE IF NOT EXISTS vectors (hash TEXT PRIMARY KEY, v BLOB)")      # meaning of each piece
    return db


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()


_learning = threading.Lock()


def learn(batch: int = 16, limit: int = 4000) -> int:
    """Work out the meaning of pieces not yet seen, with the local model. Returns how many were added."""
    if not _learning.acquire(blocking=False):
        return 0
    added = 0
    try:
        embed.wake()
        db = _db()
        try:
            have = {row[0] for row in db.execute("SELECT hash FROM vectors")}
            todo = {}
            for path, body in db.execute("SELECT path, body FROM chunks"):
                text = f"{os.path.basename(path)}\n{body}"
                key = _hash(text)
                if key not in have:
                    todo[key] = text
            keys = list(todo)[:limit]
            for at in range(0, len(keys), batch):
                part = keys[at:at + batch]
                rows = embed.embed([todo[k] for k in part])
                if rows is None:
                    break
                db.executemany("INSERT OR REPLACE INTO vectors VALUES (?, ?)", [(k, r.tobytes()) for k, r in zip(part, rows)])
                db.commit()
                added += len(part)
        finally:
            db.close()
    finally:
        _learning.release()
    return added


def _learn_later() -> None:
    threading.Thread(target=learn, daemon=True, name="notes-meaning").start()


def _by_meaning(db, query: str, limit: int) -> list:
    """The pieces whose meaning is closest to the question, among those already learned."""
    known = dict(db.execute("SELECT hash, v FROM vectors"))
    if not known:
        return []
    asked = embed.embed([query], "search_query", timeout=20)
    if asked is None:
        return []
    rows, matrix = [], []
    for path, start, body in db.execute("SELECT path, start, body FROM chunks"):
        v = known.get(_hash(f"{os.path.basename(path)}\n{body}"))
        if v is not None:
            rows.append((path, start, body))
            matrix.append(np.frombuffer(v, np.float32))
    if not rows:
        return []
    close = np.stack(matrix) @ asked[0]
    return [rows[i] for i in np.argsort(close)[::-1][:limit] if close[i] > 0.55]


def refresh(db) -> int:
    """Read what is new or changed, drop what is gone. Returns how many files are known."""
    known = dict(db.execute("SELECT path, stamp FROM files"))
    seen = set()
    for folder in folders():
        for path in _walk(folder):
            if len(seen) >= MAX_FILES:
                break
            try:
                info = os.stat(path)
                if info.st_size > (MAX_BYTES * 8 if path.lower().endswith((".pdf", ".docx")) else MAX_BYTES):
                    continue
                stamp = f"{info.st_mtime_ns}:{info.st_size}"
                seen.add(path)
                if known.get(path) == stamp:
                    continue
                lines = _lines(path)
            except Exception:
                continue
            db.execute("DELETE FROM chunks WHERE path = ?", (path,))
            for at in range(0, max(1, len(lines)), CHUNK - OVERLAP):
                body = "\n".join(lines[at:at + CHUNK])
                if body.strip():
                    db.execute("INSERT INTO chunks VALUES (?, ?, ?, ?)", (path, at + 1, body, _words(body)))
            db.execute("INSERT OR REPLACE INTO files VALUES (?, ?)", (path, stamp))
    for path in set(known) - seen:
        db.execute("DELETE FROM chunks WHERE path = ?", (path,))
        db.execute("DELETE FROM files WHERE path = ?", (path,))
    db.commit()
    return len(seen)


STOP = {"how", "did", "do", "the", "my", "in", "is", "it", "a", "an", "of", "to", "i", "and", "for", "on", "what",
        "where", "does", "implement", "implemented", "with", "me"}


def search(query: str, limit: int = 6):
    """The best pieces for a question: those holding its words and those meaning the same, merged."""
    words = [w for w in re.findall(r"\w+", query.lower()) if w not in STOP and len(w) > 1]
    if not query.strip():
        return 0, []
    match = " OR ".join(f'"{w}"*' for w in words[:12])
    with _lock:
        db = _db()
        try:
            total = refresh(db)
            by_words = db.execute("SELECT path, start, body FROM chunks WHERE chunks MATCH ? "
                                  "ORDER BY bm25(chunks, 6.0, 0.0, 1.0, 0.7) LIMIT 40", (match,)).fetchall() if words else []
            by_meaning = _by_meaning(db, query, 20)
        finally:
            db.close()
    _learn_later()
    # prefer pieces that hold more of the words
    by_words.sort(key=lambda r: -sum(w in (r[0] + " " + r[2] + " " + _words(r[2])).lower() for w in words))
    score: dict = {}
    for ranked in (by_words, by_meaning):                   # a piece high on either list, or on both, comes first
        for place, row in enumerate(ranked):
            key = (row[0], int(row[1]), row[2])
            score[key] = score.get(key, 0.0) + 1.0 / (4 + place)
    out, per_file = [], {}
    for path, start, body in sorted(score, key=score.get, reverse=True):
        if per_file.get(path, 0) < 2 and len(out) < limit:
            per_file[path] = per_file.get(path, 0) + 1
            out.append((path, start, body))
    return total, out


def _inside(path: Path) -> bool:
    return any(path == Path(f).resolve() or Path(f).resolve() in path.parents for f in folders())


def _numbered(lines: list, start: int) -> str:
    return "\n".join(f"{start + i:5}  {l}" for i, l in enumerate(lines))


def second_brain(parameters: dict, player=None) -> str:
    p = parameters or {}
    action = str(p.get("action", "search")).strip().lower()
    folder = str(p.get("folder", "")).strip().strip('"')

    if action == "allow":
        path = Path(os.path.expandvars(os.path.expanduser(folder))).resolve() if folder else None
        if not path or not path.is_dir():
            return outcome.failed("second_brain", "that folder does not exist", hint="give the full path")
        if path.parent == path or path == Path.home():
            return outcome.failed("second_brain", "that is too much to share: pick a notes or project folder")

        def run():
            _save_folders(sorted(set(folders()) | {str(path)}))
            with _lock:
                db = _db()
                refresh(db)
                db.close()
            _learn_later()
            return outcome.done("second_brain", result=f"Lukas can now read {path}")
        return confirm.request("second_brain_allow", "Let Lukas read this folder?",
                               f"{path}\nWhat is found in it is sent to the AI model when you ask about it.", run)
    if action == "forget":
        left = [f for f in folders() if folder and folder.lower() not in f.lower()]
        removed = len(folders()) - len(left)
        _save_folders(left)
        with _lock:
            db = _db()
            refresh(db)
            db.close()
        return outcome.done("second_brain", result=f"removed {removed} folder(s)")
    if action == "folders":
        return outcome.done("second_brain", result=", ".join(folders()) or "no folders are shared yet")
    if not folders():
        return outcome.failed("second_brain", "no folders are shared yet",
                              hint="ask the user which notes or project folder to share, then use action='allow'")

    if action == "read":
        path = Path(str(p.get("path", ""))).resolve()
        if not path.is_file() or not _inside(path) or SECRET_FILES.search(path.name):
            return outcome.failed("second_brain", "that file is not one Lukas may read")
        start = max(1, int(p.get("line") or 1) - 10)
        lines = _lines(str(path))[start - 1:start + 119]
        return outcome.untrusted("files", f"{path}\n{_numbered(lines, start)}")

    query = str(p.get("query", "")).strip()
    total, hits = search(query)
    if not hits:
        return outcome.done("second_brain", result=f"nothing about that in {total} files")
    text = "\n\n".join(f"FILE {path} (from line {start})\n{_numbered(body.splitlines()[:28], start)}"
                       for path, start, body in hits)
    if player:
        player.write_log("SYS: Looked in: " + ", ".join(dict.fromkeys(f"{Path(h[0]).name}:{h[1]}" for h in hits)))
    return (outcome.untrusted("files", text[:9000])
            + "\nExplain from these lines and name the file and line numbers you used. Use action='read' for more.")


TOOL = {
    "name": "second_brain",
    "description": (
        "The user's own notes and projects on this PC. Use for 'how did I do X in my project', 'what did I write "
        "about Y', 'find where my bot does Z'. action='search' with `query` returns matching lines with file names "
        "and line numbers; 'read' with `path` and `line` shows more of a file; 'allow' with `folder` shares a new "
        "folder (the user confirms on screen); 'forget'; 'folders' lists what is shared."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "search (default) | read | allow | forget | folders"},
            "query": {"type": "STRING", "description": "the words to look for, including likely code names"},
            "folder": {"type": "STRING", "description": "full path of a folder"},
            "path": {"type": "STRING", "description": "file to read, from a search result"},
            "line": {"type": "INTEGER"},
        },
        "required": [],
    },
    "handler": second_brain,
}
