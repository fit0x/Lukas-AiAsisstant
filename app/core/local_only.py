"""core/local_only.py — Local Only mode.

The conversation runs on this PC (Whisper, Ollama, the Windows voice), and Lukas's own process is refused any
connection to, or data sent to, anything but this computer. Tools that need the internet or an online AI are off.

What it is NOT: a firewall. Other programs on the PC, including a browser or another program Lukas opens, still
have their own internet access.
"""
from __future__ import annotations

import ipaddress
import json
import os
import socket
import ssl
import sys
import urllib.request

LOCAL, CLOUD = "local", "cloud"
OLLAMA = "http://127.0.0.1:11434"
# Only these run with Local Only on. A list of what is allowed, so a new tool is off until someone checks it.
LOCAL_TOOLS = frozenset({
    "open_app", "computer_control", "computer_settings", "desktop", "file_controller", "window_control",
    "system_monitor", "system_status", "guardian", "reminder", "routines", "voice_effect", "second_brain", "skills",
    "chess_skill", "save_memory", "recall_memory", "undo", "screen_process", "close_camera", "shutdown_jarvis",
    "hands_free", "privacy_mode", "task_plan",
})

_on = False
_installed = False
_listeners: list = []


class LocalOnlyError(ConnectionError):
    def __init__(self, what: str):
        super().__init__(f"Local Only mode is on: {what} is not on this computer.")


def is_on() -> bool:
    return _on


def on_change(callback) -> None:
    _listeners.append(callback)


def is_loopback(host) -> bool:
    if host in (None, "", b""):
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    name = str(host).strip("[]").split("%")[0].lower()
    if name == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_unspecified          # unspecified is what a server listens on


def check(address) -> None:
    """Refuse an (host, port...) address elsewhere. Pipes and unix sockets are not (host, port) and pass."""
    if _on and isinstance(address, tuple) and address and not is_loopback(address[0]):
        raise LocalOnlyError(str(address[0]))


def _check_peer(sock) -> None:
    if _on:
        try:
            peer = sock.getpeername()
        except (OSError, AttributeError):
            return
        check(peer)


def _audit(event: str, args) -> None:
    if not _on:
        return
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        check(args[1])
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
        if not is_loopback(args[0]):
            raise LocalOnlyError(str(args[0]))
    elif event in ("webbrowser.open", "os.startfile"):
        if str(args[0]).lower().startswith(("http:", "https:", "ftp:", "mailto:")):
            raise LocalOnlyError("that web address")


def _guard_sends() -> None:
    """Connections opened before the switch, and Windows' async sockets, raise no audit event: wrap them."""
    def wrap(owner, name):
        real = getattr(owner, name)

        def guarded(self, *args, **kwargs):
            _check_peer(self)
            return real(self, *args, **kwargs)

        setattr(owner, name, guarded)

    for owner in (socket.socket, ssl.SSLSocket):
        for name in ("send", "sendall"):
            wrap(owner, name)

    if sys.platform == "win32":
        from asyncio.windows_events import IocpProactor

        real_connect, real_send, real_sendto = IocpProactor.connect, IocpProactor.send, IocpProactor.sendto

        def connect(self, conn, address):
            check(address)
            return real_connect(self, conn, address)

        def send(self, conn, buf, flags=0):
            _check_peer(conn)
            return real_send(self, conn, buf, flags)

        def sendto(self, conn, buf, flags=0, addr=None):
            check(addr)
            return real_sendto(self, conn, buf, flags, addr)

        IocpProactor.connect, IocpProactor.send, IocpProactor.sendto = connect, send, sendto


def install() -> None:
    """Put the guard in place (once) and turn it on if that is the saved mode. Call before anything connects."""
    global _installed
    if not _installed:
        _installed = True
        _guard_sends()
        sys.addaudithook(_audit)
    try:
        from memory.config_manager import load_api_keys
        saved = load_api_keys().get("privacy_mode")
    except Exception:
        saved = None
    _apply(saved == LOCAL)


def _apply(on: bool) -> None:
    global _on
    _on = bool(on)
    if _on:
        os.environ["HF_HUB_OFFLINE"] = "1"          # the speech model comes from disk, never the hub
    else:
        os.environ.pop("HF_HUB_OFFLINE", None)


def set_on(on: bool) -> None:
    from memory.config_manager import update_config

    update_config(privacy_mode=LOCAL if on else CLOUD)
    changed = bool(on) != _on
    _apply(on)
    if changed:
        for callback in list(_listeners):
            try:
                callback()
            except Exception as e:
                print(f"[Privacy] a listener failed: {type(e).__name__}: {e}")


def refusal(tool: str) -> str | None:
    if not _on or tool in LOCAL_TOOLS:
        return None
    return (f"NOT done: Local Only mode is on, so '{tool}' is off (it needs the internet or an online AI). "
            "Tell the user that in one short sentence.")


# ── the local conversation ───────────────────────────────────────────────────
def ollama_models() -> list[str]:
    """Models that run on this PC. Ollama's cloud models answer on 127.0.0.1 but think elsewhere: left out."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(OLLAMA + "/api/tags", timeout=3) as reply:
            found = json.load(reply).get("models", [])
    except Exception:
        return []
    return [m["name"] for m in found
            if "embed" not in m["name"] and not m["name"].endswith(("cloud",)) and not m.get("remote_host")]


# Measured on an i5-1035G1 over 20 questions: this one 3.0-3.4 s to its first sentence and all right. qwen3.5:0.8b
# (2 s) and gemma3:1b (1 s) invented the weather and got sums wrong.
BEST_MODEL = "qwen3.5:2b"
SPEECH_MODEL = "tiny.en"


def speech_model_here() -> bool:
    from huggingface_hub import try_to_load_from_cache
    return isinstance(try_to_load_from_cache(f"Systran/faster-whisper-{SPEECH_MODEL}", "model.bin"), str)


def load_model() -> None:
    """Have Ollama load the model. It frees that memory after five idle minutes; if it is loaded this does nothing."""
    model = provider_config(PIPELINE["llm"], {})["model"]
    body = json.dumps({"model": model}).encode()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        opener.open(urllib.request.Request(OLLAMA + "/api/generate", body, {"Content-Type": "application/json"}), timeout=60).close()
    except OSError as e:
        print(f"[LocalOnly] the model could not be loaded early: {e}")


PIPELINE = {"llm": "openai_compat@ollama", "stt": "whisper@local", "tts": "system_tts@system"}


def provider_config(provider_id: str, stored: dict) -> dict:
    """The stored settings, with everything that could point away from this PC overwritten."""
    cfg = dict(stored or {})
    if provider_id == PIPELINE["llm"]:
        models = ollama_models()
        if cfg.get("model") not in models:
            cfg["model"] = BEST_MODEL if BEST_MODEL in models else (models or [""])[0]
        # no silent "thinking" first: measured with qwen3.5:2b on a 4-core CPU, 31 s with it and 1.3 s without
        cfg.update(base_url=OLLAMA + "/v1", api_key="", reasoning_effort="none", temperature="0.2")
    elif provider_id == PIPELINE["stt"]:
        cfg.update(backend="local", base_url="", api_key="")
        cfg.setdefault("model", SPEECH_MODEL)
        cfg["language"] = "en"              # the offline voice speaks only English; not guessing the language saves 1.5 s
    return cfg
