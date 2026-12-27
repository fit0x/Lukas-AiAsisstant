"""core/mcp.py — a small client for MCP tool servers that run on this PC (stdio).

Servers are listed by the user in data/mcp_servers.json, in the same shape other
MCP apps use:  {"mcpServers": {"name": {"command": "...", "args": [...], "env": {}}}}
Lukas never writes that file: adding a server means running a program.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG = ROOT / "data" / "mcp_servers.json"
PROTOCOL = "2025-06-18"

_servers: dict = {}
_lock = threading.Lock()


def configured() -> dict:
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        found = data.get("mcpServers", data.get("servers", {}))
        return {k: v for k, v in found.items() if isinstance(v, dict) and v.get("command") and not v.get("disabled")}
    except (OSError, ValueError, AttributeError):
        return {}


class Server:
    def __init__(self, name: str, spec: dict):
        self.name, self.spec = name, spec
        command = shutil.which(str(spec["command"])) or str(spec["command"])
        self.proc = subprocess.Popen(
            [command, *[str(a) for a in spec.get("args", [])]],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={**os.environ, **{k: str(v) for k, v in (spec.get("env") or {}).items()}},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._next = 0
        self._waiting: dict = {}
        self._write = threading.Lock()
        self._tools: list | None = None
        threading.Thread(target=self._read, daemon=True, name=f"mcp-{name}").start()
        self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                    "clientInfo": {"name": "Lukas", "version": "1.0"}}, 90)
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def alive(self) -> bool:
        return self.proc.poll() is None

    def _send(self, message: dict) -> None:
        with self._write:
            self.proc.stdin.write((json.dumps(message) + "\n").encode())
            self.proc.stdin.flush()

    def _read(self) -> None:
        for line in iter(self.proc.stdout.readline, b""):
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if "method" in message:
                if "id" in message:                      # the server asks us something: we offer nothing
                    self._send({"jsonrpc": "2.0", "id": message["id"],
                                "error": {"code": -32601, "message": "not supported"}})
                continue
            slot = self._waiting.pop(message.get("id"), None)
            if slot:
                slot[1] = message
                slot[0].set()
        for slot in list(self._waiting.values()):
            slot[0].set()

    def request(self, method: str, params: dict, timeout: float = 60) -> dict:
        self._next += 1
        n = self._next
        slot = self._waiting[n] = [threading.Event(), None]
        self._send({"jsonrpc": "2.0", "id": n, "method": method, "params": params})
        slot[0].wait(timeout)
        self._waiting.pop(n, None)
        reply = slot[1]
        if reply is None:
            raise RuntimeError(f"the '{self.name}' server did not answer" if self.alive()
                               else f"the '{self.name}' server stopped")
        if "error" in reply:
            raise RuntimeError(str(reply["error"].get("message", reply["error"]))[:400])
        return reply.get("result", {})

    def tools(self) -> list:
        if self._tools is None:
            found, cursor = [], None
            for _ in range(20):
                page = self.request("tools/list", {"cursor": cursor} if cursor else {})
                found += page.get("tools", [])
                cursor = page.get("nextCursor")
                if not cursor:
                    break
            self._tools = found
        return self._tools

    def call(self, tool: str, arguments: dict) -> str:
        result = self.request("tools/call", {"name": tool, "arguments": arguments}, 120)
        parts = [c.get("text", "") if c.get("type") == "text" else f"[{c.get('type')}]" for c in result.get("content", [])]
        text = "\n".join(parts) or json.dumps(result.get("structuredContent", {}))
        if result.get("isError"):
            raise RuntimeError(text[:600])
        return text

    def close(self) -> None:
        try:
            self.proc.terminate()
        except OSError:
            pass


def server(name: str) -> Server:
    with _lock:
        spec = configured().get(name)
        if spec is None:
            raise RuntimeError(f"no server called '{name}' is set up")
        current = _servers.get(name)
        if current and current.alive() and current.spec == spec:
            return current
        if current:
            current.close()
        _servers[name] = Server(name, spec)
        return _servers[name]
