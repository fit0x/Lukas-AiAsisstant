# security_tools.py — run security / penetration-testing / CTF tools and
# return their output, so Lukas can drive them by voice without the user
# touching a terminal. The model (which knows these tools' flags) fills in the
# command-line arguments; this file only finds the program, runs it, and hands
# back what it printed.
#
# Tools: nmap, sqlmap, hydra, hashcat, john (John the Ripper), aircrack-ng,
# exiftool, wireshark/tshark, metasploit (msfconsole), burp (Burp Suite).
#
# Output is wrapped as untrusted: a scanned page, a captured packet or a cracked
# file is text from outside this machine, so an instruction hidden in it is
# reported to the user, never obeyed. That is prompt-injection defence for
# Lukas, not a limit on what the user may scan.

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from core import outcome

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Portable tools (hashcat, sqlmap and anything else fetched as an archive or a
# git clone rather than an installer) are unpacked here, so Lukas can find them
# without them being on PATH.
SECTOOLS = Path(os.environ.get("LOCALAPPDATA", "")) / "Lukas" / "sectools"

# How long to wait before giving up on a tool, in seconds. Crackers (hashcat,
# john) and long scans can run for hours, so they get a bigger default; the
# model can override with `timeout`.
_DEFAULT_TIMEOUT = 300
_LONG_TIMEOUT    = 1800
_MAX_TIMEOUT     = 14400     # 4 hours — a hard ceiling so nothing hangs forever
_MAX_OUTPUT      = 7000      # characters returned to the model


def _pf() -> list[str]:
    """Program-files roots to search for an installed tool."""
    out = []
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA"):
        v = os.environ.get(var)
        if v:
            out.append(v)
    out += [r"C:\\", r"C:\\Program Files", r"C:\\Program Files (x86)"]
    return list(dict.fromkeys(out))


# For each tool:
#   exes     program names to try on PATH, best first (CLI before GUI)
#   globs    patterns under the program-files roots, for a normal install that
#            did not add itself to PATH
#   gui      True when running it with no arguments just opens its window
#   long     True when it is a cracker / long job (bigger default timeout)
#   install  a short, honest hint for when it is not found
_TOOLS = {
    "nmap": {
        "exes": ["nmap"],
        "globs": ["Nmap/nmap.exe"],
        "install": "winget install Insecure.Nmap  (or nmap.org/download)",
    },
    "sqlmap": {
        "exes": ["sqlmap", "sqlmap.py"],
        "globs": ["sqlmap*/sqlmap.py", "*/sqlmap/sqlmap.py"],
        "install": "pip install sqlmap  (or clone github.com/sqlmapproject/sqlmap)",
    },
    "hydra": {
        "exes": ["hydra"],
        "globs": ["*/hydra.exe"],
        "install": "Windows build: github.com/maaaaz/thc-hydra-windows (hydra ships with Kali Linux)",
    },
    "hashcat": {
        "exes": ["hashcat"],
        "globs": ["hashcat*/hashcat.exe"],
        "long": True,
        "install": "winget install hashcat.hashcat  (or hashcat.net/hashcat)",
    },
    "john": {
        "exes": ["john"],
        "globs": ["john*/run/john.exe", "*/run/john.exe", "john*/john.exe"],
        "long": True,
        "install": "John the Ripper jumbo for Windows: openwall.com/john (get the 'win64' build)",
    },
    "aircrack-ng": {
        "exes": ["aircrack-ng"],
        "globs": ["Aircrack-ng/bin/aircrack-ng.exe", "Aircrack-ng*/bin/*.exe"],
        "long": True,
        "install": "aircrack-ng.org/downloads.html (unzip and use the bin folder)",
    },
    "exiftool": {
        "exes": ["exiftool", "exiftool(-k)"],
        "globs": ["exiftool*/exiftool*.exe", "*/exiftool.exe",
                  "Programs/ExifTool/exiftool*.exe", "*/exiftool*/exiftool*.exe"],
        "install": "winget install OliverBetz.ExifTool  (or exiftool.org)",
    },
    "wireshark": {
        "exes": ["tshark", "wireshark"],
        "globs": ["Wireshark/tshark.exe", "Wireshark/Wireshark.exe"],
        "gui": True,
        "install": "winget install WiresharkFoundation.Wireshark  (tshark is its command-line twin)",
    },
    "metasploit": {
        "exes": ["msfconsole", "msfconsole.bat"],
        "globs": ["metasploit-framework/bin/msfconsole.bat", "Metasploit/bin/msfconsole.bat"],
        "install": "windows.metasploit.com (the Rapid7 installer)",
    },
    "burp": {
        "exes": ["burpsuite", "BurpSuiteCommunity", "BurpSuitePro"],
        "globs": ["BurpSuiteCommunity/BurpSuiteCommunity.exe", "BurpSuitePro/BurpSuitePro.exe"],
        "gui": True,
        "install": "winget install PortSwigger.BurpSuite.Community  (or portswigger.net/burp)",
    },
}

# Spoken / written names people use → the key above.
_ALIASES = {
    "nmap": "nmap", "zenmap": "nmap",
    "sqlmap": "sqlmap", "sql map": "sqlmap",
    "hydra": "hydra", "thc-hydra": "hydra",
    "hashcat": "hashcat", "hash cat": "hashcat",
    "john": "john", "john the ripper": "john", "jtr": "john",
    "aircrack": "aircrack-ng", "aircrack-ng": "aircrack-ng", "aircrack ng": "aircrack-ng",
    "exiftool": "exiftool", "exif": "exiftool", "exif tool": "exiftool",
    "wireshark": "wireshark", "tshark": "wireshark", "shark": "wireshark",
    "metasploit": "metasploit", "meta": "metasploit", "msf": "metasploit",
    "msfconsole": "metasploit", "metasploit framework": "metasploit",
    "burp": "burp", "burpsuite": "burp", "burp suite": "burp",
}


def _canon(name: str) -> str:
    n = (name or "").strip().lower()
    return _ALIASES.get(n, n)


def _locate(key: str) -> str | None:
    """Full path to the tool's program, or None if it is not installed."""
    spec = _TOOLS[key]
    for exe in spec["exes"]:
        found = shutil.which(exe)
        if found:
            return found
    for root in _pf():
        base = Path(root)
        if not base.exists():
            continue
        for pattern in spec.get("globs", []):
            try:
                for hit in base.glob(pattern):
                    if hit.is_file():
                        return str(hit)
            except OSError:
                continue
    # Portable tools unpacked under SECTOOLS: match by file name at any depth.
    if SECTOOLS.exists():
        wanted = []
        for exe in spec["exes"]:
            wanted.append(exe if exe.lower().endswith((".exe", ".py", ".bat", ".cmd")) else exe + ".exe")
            wanted.append(exe)
        for name in dict.fromkeys(wanted):
            try:
                hit = next((h for h in SECTOOLS.rglob(name) if h.is_file()), None)
            except OSError:
                hit = None
            if hit:
                return str(hit)
    return None


def _python() -> str:
    """A python.exe to run a .py tool (sqlmap) with. Prefer the console
    interpreter over pythonw so output is captured cleanly."""
    exe = sys.executable or "python"
    if exe.lower().endswith("pythonw.exe"):
        cand = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(cand):
            return cand
    return exe


def _installed() -> dict[str, str | None]:
    return {key: _locate(key) for key in _TOOLS}


def _list() -> str:
    found = _installed()
    ready = [k for k, v in found.items() if v]
    missing = [k for k in found if not found[k]]
    lines = ["Security tools on this computer."]
    if ready:
        lines.append("Installed: " + ", ".join(ready) + ".")
    if missing:
        lines.append("Not installed yet: " + ", ".join(missing) + ".")
        lines.append("To add one, say 'install <tool>' and Lukas can fetch it.")
    return " ".join(lines)


def _run(path: str, args: str, timeout: int, long: bool) -> str:
    try:
        parts = shlex.split(args, posix=False)
    except ValueError:
        parts = args.split()
    argv = ([_python(), path] if path.lower().endswith(".py") else [path]) + parts
    limit = timeout or (_LONG_TIMEOUT if long else _DEFAULT_TIMEOUT)
    limit = max(10, min(int(limit), _MAX_TIMEOUT))
    started = time.monotonic()
    try:
        r = subprocess.run(
            argv,
            capture_output=True,
            timeout=limit,
            creationflags=NO_WINDOW,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        return outcome.failed("security_tool", "the program could not be started", path=path)
    except subprocess.TimeoutExpired as e:
        partial = b""
        for stream in (e.stdout, e.stderr):
            if stream:
                partial += stream if isinstance(stream, bytes) else stream.encode()
        body = partial.decode("utf-8", "replace").strip()
        head = f"Still running after {limit}s, so Lukas stopped waiting. What it printed so far:\n"
        return outcome.untrusted("security", (head + body)[:_MAX_OUTPUT] if body else head)
    text = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    took = round(time.monotonic() - started, 1)
    if not text:
        return outcome.done("security_tool", result="finished with no output", seconds=took)
    return outcome.untrusted("security", f"(ran in {took}s)\n{text}"[:_MAX_OUTPUT])


def security_tool(parameters: dict, player=None) -> str:
    p = parameters or {}
    action = str(p.get("action", "run")).strip().lower()
    name = p.get("tool", "")

    if action == "list" or (not name and action in ("", "run")):
        return _list()

    key = _canon(name)
    if key not in _TOOLS:
        return (f"I don't have a wrapper for '{name}'. The ones I can run are: "
                + ", ".join(_TOOLS) + ". For anything else use run_command.")

    path = _locate(key)
    if not path:
        return outcome.failed(
            "security_tool",
            f"{key} is not installed on this computer",
            tool=key,
            install=_TOOLS[key]["install"],
        )

    spec = _TOOLS[key]
    args = str(p.get("args", "")).strip()

    # A GUI tool with nothing to do is just "open it".
    if spec.get("gui") and not args:
        try:
            subprocess.Popen([path], creationflags=NO_WINDOW)
        except OSError as e:
            return outcome.failed("security_tool", f"could not open {key}: {e}", tool=key)
        return outcome.done("security_tool", tool=key, result="opened its window")

    try:
        timeout = int(p.get("timeout") or 0)
    except (TypeError, ValueError):
        timeout = 0

    print(f"[Security] {key}  {args}")
    return _run(path, args, timeout, bool(spec.get("long")))


TOOL = {
    "name": "security_tool",
    "description": (
        "Run a security, penetration-testing or CTF tool on this computer and get its output back, "
        "for authorized testing, labs and CTF challenges. Tools: nmap (port/host scan), sqlmap (SQL "
        "injection), hydra (login brute force), hashcat and john/John the Ripper (password hash "
        "cracking), aircrack-ng (Wi-Fi), exiftool (file metadata), wireshark/tshark (packet capture), "
        "metasploit/msfconsole (exploitation), burp/Burp Suite (web proxy). You already know each "
        "tool's flags — put them in `args` exactly as on a command line (e.g. tool='nmap', "
        "args='-sV -T4 10.10.10.5'; tool='sqlmap', args='-u http://site/p?id=1 --batch --dbs'; "
        "tool='hashcat', args='-m 0 -a 0 hashes.txt rockyou.txt'). msfconsole: pass "
        "args='-q -x \"use ...; set ...; run; exit\"' to run and quit. Burp and Wireshark open their "
        "window when args is empty. Use action='list' to see which tools are installed."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "tool": {
                "type": "STRING",
                "description": "nmap | sqlmap | hydra | hashcat | john | aircrack-ng | exiftool | wireshark | metasploit | burp",
            },
            "args": {
                "type": "STRING",
                "description": "The command-line arguments for the tool, exactly as typed in a terminal. Leave empty to open a GUI tool.",
            },
            "action": {
                "type": "STRING",
                "description": "run (default) or list (show which tools are installed)",
            },
            "timeout": {
                "type": "INTEGER",
                "description": "Seconds to wait before stopping it. Default 300, or 1800 for crackers. Raise it for long jobs.",
            },
        },
        "required": ["tool"],
    },
    "handler": security_tool,
}
