"""Settings, encrypted secrets, and the local database."""
import json, os, sqlite3, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("LUKAS_DATA", ROOT / "data"))
DATA.mkdir(parents=True, exist_ok=True)

DEFAULTS = {
    "providers": ["gemini", "groq"],          # cloud order; add "claude" when you have a key
    "gemini_models": ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash"],   # fastest first
    "gemini_smart": ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.6-flash"],           # for harder, longer jobs
    "groq_model": "openai/gpt-oss-120b",
    "claude_model": "claude-opus-5-6",
    "local_model": "qwen3.5:2b",
    "ollama_url": "http://127.0.0.1:11434",
    # Results from these sources are only ever shown to the local model.
    "private_sources": [],
    # When not private, these may be read by Gemini only: never by another service, nor by the online voice.
    "gemini_only": [],
    "name": "",
    "greeting": True,
    "city": "",
    "voice_en": "en-US-AndrewNeural",
    "voice_ar": "ar-SA-HamedNeural",
    "voice_rate": "-5%",
    "chrome_linked": False,
    "listen": False,              # keep listening for "Hey Lukas" when the window is closed
    "online_speech": False,
    "microsoft_client_id": "",
    "telegram_owner": 0,
}
SECRET_NAMES = ["gemini_key", "groq_key", "claude_key", "telegram_token", "google_client"]
_lock = threading.RLock()


def _write(path: Path, data: bytes):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class Settings:
    path = DATA / "settings.json"

    def all(self) -> dict:
        with _lock:
            saved = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}
            return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}

    def get(self, key):
        return self.all()[key]

    def update(self, values: dict):
        with _lock:
            now = self.all()
            now.update({k: v for k, v in values.items() if k in DEFAULTS})
            _write(self.path, json.dumps(now, indent=2, ensure_ascii=False).encode())


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    """Windows user-bound encryption: only this Windows account can decrypt."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src, out = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError("Windows could not encrypt or decrypt the secrets file")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(ctypes.cast(out.p, ctypes.c_void_p))


def _crypt(data: bytes, encrypt: bool) -> bytes:
    if sys.platform == "win32":
        return _dpapi(data, encrypt)
    from cryptography.fernet import Fernet
    box = Fernet(os.environ.get("LUKAS_SECRET_KEY") or _desktop_key(create=encrypt))
    return box.encrypt(data) if encrypt else box.decrypt(data)


def _desktop_key(create: bool) -> str:
    """The key to the secrets file, kept in the Linux desktop's credential store."""
    import keyring
    from cryptography.fernet import Fernet
    try:
        key = keyring.get_password("Lukas", "secrets-file")
        if not key and create:
            keyring.set_password("Lukas", "secrets-file", Fernet.generate_key().decode())
            key = keyring.get_password("Lukas", "secrets-file")      # read back: what is locked must open again
    except keyring.errors.KeyringError as e:
        raise RuntimeError(f"No credential store here ({e}). On a server, set LUKAS_SECRET_KEY to a Fernet key.") from e
    if not key:
        raise RuntimeError("The key to the secrets file is missing from this computer's credential store.")
    return key


class Secrets:
    path = DATA / "secrets.bin"

    def _all(self) -> dict:
        return json.loads(_crypt(self.path.read_bytes(), False)) if self.path.exists() else {}

    def get(self, name: str) -> str:
        with _lock:
            return self._all().get(name, "")

    def set(self, name: str, value: str):
        with _lock:
            data = self._all()
            if value:
                data[name] = value
            else:
                data.pop(name, None)
            _write(self.path, _crypt(json.dumps(data).encode(), True))


class DB:
    def __init__(self, path=None):
        self.con = sqlite3.connect(path or DATA / "lukas.db", check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript("""
            create table if not exists messages(id integer primary key, ts real, role text, text text, private int);
            create table if not exists facts(id integer primary key, ts real, text text, private int);
            create table if not exists reminders(id integer primary key, due real, text text, repeat text, done int default 0);
            create table if not exists audit(id integer primary key, ts real, tool text, args text, outcome text);
        """)

    def run(self, sql, *args):
        with _lock, self.con:
            return self.con.execute(sql, args)

    def rows(self, sql, *args):
        with _lock:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    def add_message(self, role, text, private):
        self.run("insert into messages(ts,role,text,private) values(?,?,?,?)", time.time(), role, text, int(private))

    def history(self, limit=20):
        return self.rows("select * from messages order by id desc limit ?", limit)[::-1]

    def audit(self, tool, args, outcome):
        self.run("insert into audit(ts,tool,args,outcome) values(?,?,?,?)", time.time(), tool,
                 json.dumps(args, ensure_ascii=False)[:2000], outcome[:300])


settings, secrets, db = Settings(), Secrets(), DB()
