"""supervisor.py — start Lukas, and start him again if he crashes.

A normal quit ends here too. After three crashes within ten minutes it gives up
and says so, rather than looping for ever. Crash output goes to data/crash.log.
"""
from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from core.logfile import redact

APP = Path(__file__).resolve().parent
LOG = APP.parent / "data" / "crash.log"
MAX_RESTARTS = 3
WINDOW = 600            # seconds
PAUSE = 5


def _write(text: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")


def _tell(text: str) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, "Lukas", 0x30)


def _run(command: list) -> int:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    if LOG.is_file() and LOG.stat().st_size > 1_000_000:
        LOG.unlink()
    with LOG.open("a", encoding="utf-8") as errors:
        code = subprocess.call(command, cwd=str(APP), stderr=errors)
    _clean()                        # crash output is written straight to the file, past the log's own filter
    return code


def _clean() -> None:
    try:
        text = LOG.read_text(encoding="utf-8", errors="replace")
        if redact(text) != text:
            LOG.write_text(redact(text), encoding="utf-8")
    except OSError:
        pass


def supervise(command: list, run=_run, sleep=time.sleep, clock=time.monotonic, tell=_tell, write=_write) -> int:
    crashes: list = []
    while True:
        code = run(command)
        if code == 0:
            return 0
        now = clock()
        crashes = [t for t in crashes if now - t < WINDOW] + [now]
        if len(crashes) > MAX_RESTARTS:
            write(f"stopped (code {code}); {MAX_RESTARTS} restarts did not help, giving up")
            tell(f"Lukas keeps crashing, so he was not restarted again.\nDetails are in {LOG}")
            return code
        write(f"stopped unexpectedly (code {code}); restart {len(crashes)} of {MAX_RESTARTS}")
        sleep(PAUSE)


if __name__ == "__main__":
    sys.exit(supervise([sys.executable, str(APP / "main.py"), *sys.argv[1:]]))
