"""core/logfile.py — the log: it rotates while Lukas runs, and blanks anything that looks like a key."""
from __future__ import annotations

import io
import re
import threading
import time
from pathlib import Path

MAX_BYTES = 2_000_000
KEEP = 3                       # lukas.log plus lukas.1.log, lukas.2.log, lukas.3.log

_SECRETS = (
    (re.compile(r"AIza[0-9A-Za-z_\-]{30,}"), ""),
    (re.compile(r"\bsk[-_][A-Za-z0-9_\-]{16,}"), ""),
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|xox[baprs]-[\w-]{10,}|gsk_[A-Za-z0-9]{20,})"), ""),
    (re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b"), ""),                              # Telegram bot token
    (re.compile(r"\b[MNO][A-Za-z\d_-]{23,28}\.[\w-]{6}\.[\w-]{27,}"), ""),             # Discord bot token
    (re.compile(r"(?s)-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"), ""),
    (re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\S+"), ""),
    (re.compile(r"(?i)((?:[?&](?:key|token|access_token)=|bearer\s+|xi-api-key['\"]?\s*[:=]\s*['\"]?|"
                r"(?:api_?key|password|client_secret|refresh_token|access_token)['\"]?\s*[:=]\s*['\"]?))"
                r"[A-Za-z0-9_\-\.~+/]{8,}=*"), r"\1"),
)


def redact(text: str) -> str:
    for pattern, keep in _SECRETS:
        text = pattern.sub(keep + "[hidden]", text)
    return text


class RotatingLog(io.TextIOBase):
    """Stands in for stdout and stderr when there is no console."""

    def __init__(self, path, max_bytes: int = MAX_BYTES, keep: int = KEEP):
        self.path, self.max_bytes, self.keep = Path(path), max_bytes, keep
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._open()
        if self._size > max_bytes:
            self._rotate()

    @property
    def encoding(self):
        return "utf-8"

    def _open(self) -> None:
        self._file = open(self.path, "a", encoding="utf-8", errors="replace", buffering=1)
        self._size = self.path.stat().st_size

    def _older(self, n: int) -> Path:
        return self.path.with_name(f"{self.path.stem}.{n}{self.path.suffix}")

    def _rotate(self) -> None:
        self._file.close()
        try:
            self._older(self.keep).unlink(missing_ok=True)
            for n in range(self.keep - 1, 0, -1):
                if self._older(n).exists():
                    self._older(n).replace(self._older(n + 1))
            self.path.replace(self._older(1))
        except OSError:                     # someone has a file open: try again later
            pass
        self._open()

    def write(self, text: str) -> int:
        with self._lock:
            safe = redact(str(text))
            self._file.write(safe)
            self._size += len(safe.encode("utf-8", "replace"))
            if self._size > self.max_bytes and safe.endswith("\n"):
                self._rotate()
        return len(text)

    def writable(self) -> bool:
        return True

    def flush(self) -> None:
        with self._lock:
            if not self._file.closed:
                self._file.flush()

    def fileno(self) -> int:
        return self._file.fileno()


def start(path) -> RotatingLog:
    log = RotatingLog(path)
    log.write("\n===== Lukas started " + time.strftime("%Y-%m-%d %H:%M:%S") + " =====\n")
    return log
