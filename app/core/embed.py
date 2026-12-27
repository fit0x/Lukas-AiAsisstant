"""core/embed.py — turn text into meaning vectors with the local Ollama model. Nothing leaves the PC."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request

import numpy as np

URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = "nomic-embed-text"
LOCAL = ("http://127.0.0.1", "http://localhost")


def _up() -> bool:
    try:
        with urllib.request.urlopen(URL + "/api/version", timeout=2):
            return True
    except Exception:
        return False


def wake() -> bool:
    """Start Ollama if it is installed and not running. True when it answers."""
    if not URL.startswith(LOCAL):
        return False
    if _up():
        return True
    exe = shutil.which("ollama") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
    if not os.path.isfile(exe):
        return False
    subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(40):
        time.sleep(0.5)
        if _up():
            return True
    return False


def embed(texts: list, kind: str = "search_document", timeout: float = 120) -> np.ndarray | None:
    """One unit-length row per text, or None when the local model is not there.
    nomic-embed-text wants to be told whether this is a document or a question."""
    if not texts or not URL.startswith(LOCAL):
        return None
    body = json.dumps({"model": MODEL, "input": [f"{kind}: {t[:4000]}" for t in texts]}).encode()
    request = urllib.request.Request(URL + "/api/embed", body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            rows = np.asarray(json.load(reply)["embeddings"], np.float32)
    except Exception as e:
        print(f"[Embed] local model not available: {type(e).__name__}: {e}")
        return None
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-9)
