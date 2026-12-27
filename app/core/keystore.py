"""core/keystore.py — API keys live in the system's credential store, not in the settings file.

Windows Credential Manager on Windows, the Secret Service (GNOME Keyring,
KWallet) on Linux, through the `keyring` library. The settings file keeps only a
marker where a key was. A value is replaced by the marker only after it has been
stored and read back unchanged; where there is no usable store, the file is left
as it was.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from pathlib import Path

MARK = "@credential-store"
SERVICE = "Lukas"
SECRET_NAME = re.compile(r"(api_?key|token|secret|password)$", re.I)

_backend = None            # tests put a stand-in here
_lock = threading.RLock()
_cache: dict = {}           # account -> key, so the store is not asked on every setting read


def _store():
    """The keyring module, or None when this system has nowhere safe to keep a key."""
    global _backend
    if _backend is None:
        try:
            import keyring
            from keyring.backends import fail, null

            current = keyring.get_keyring()
            _backend = False if isinstance(current, (fail.Keyring, null.Keyring)) else keyring
        except Exception as e:
            print(f"[Keys] no credential store: {type(e).__name__}: {e}")
            _backend = False
    return _backend or None


def available() -> bool:
    return _store() is not None


def _account(path: Path, field: str) -> str:
    """Entries are per settings file, so a copy or a test can never overwrite the real keys."""
    where = os.path.normcase(os.path.abspath(path))
    return f"{hashlib.sha1(where.encode()).hexdigest()[:10]}:{field}"


def protect(data: dict, path: Path, prefix: str = "") -> dict:
    """A copy of the settings that is safe to write: keys stored away, markers left behind."""
    store = _store()
    out = {}
    for key, value in data.items():
        field = prefix + key
        if isinstance(value, dict):
            out[key] = protect(value, path, field + ".")
            continue
        if store and isinstance(value, str) and value and value != MARK and SECRET_NAME.search(key):
            account = _account(path, field)
            try:
                with _lock:
                    if store.get_password(SERVICE, account) != value:
                        store.set_password(SERVICE, account, value)
                    if store.get_password(SERVICE, account) == value:
                        _cache[account] = value
                        value = MARK
            except Exception as e:
                print(f"[Keys] {field} stays in the settings file: {type(e).__name__}: {e}")
        out[key] = value
    return out


def reveal(data, path: Path, prefix: str = ""):
    """The settings with every marker replaced by the stored key ("" if it cannot be read)."""
    if not isinstance(data, dict):
        return data
    out = {}
    for key, value in data.items():
        field = prefix + key
        if isinstance(value, dict):
            value = reveal(value, path, field + ".")
        elif value == MARK:
            account = _account(path, field)
            found = _cache.get(account)
            if found is None:
                store = _store()
                try:
                    found = (store.get_password(SERVICE, account) or "") if store else MARK
                except Exception as e:
                    print(f"[Keys] {field} could not be read: {type(e).__name__}: {e}")
                    found = MARK                    # kept as it is, so saving cannot lose it
                if found and found != MARK:
                    _cache[account] = found
            value = found
        out[key] = value
    return out


def read_config(path) -> dict:
    """The settings file with its keys filled in. Raises like reading it would."""
    path = Path(path)
    return reveal(json.loads(path.read_text(encoding="utf-8")), path)


def migrate(path) -> int:
    """Move any keys still written in the file into the store. Returns how many moved."""
    path = Path(path)
    with _lock:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        safe = protect(raw, path)
        moved = _count(safe) - _count(raw)
        if moved > 0:
            temporary = path.with_name(path.name + ".tmp")
            temporary.write_text(json.dumps(safe, indent=4), encoding="utf-8")
            os.replace(temporary, path)
        return max(0, moved)


def _count(data: dict) -> int:
    return sum(_count(v) if isinstance(v, dict) else v == MARK for v in data.values())


def forget(path) -> None:
    """Remove this settings file's entries from the store."""
    path, store = Path(path), _store()
    if not store:
        return

    def walk(data, prefix=""):
        for key, value in data.items():
            if isinstance(value, dict):
                walk(value, f"{prefix}{key}.")
            elif value == MARK:
                try:
                    _cache.pop(_account(path, prefix + key), None)
                    store.delete_password(SERVICE, _account(path, prefix + key))
                except Exception:
                    pass

    walk(json.loads(path.read_text(encoding="utf-8")))
