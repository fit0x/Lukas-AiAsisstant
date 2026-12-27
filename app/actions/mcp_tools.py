# mcp_tools.py — use the tools of any MCP server the user has added.

from __future__ import annotations

import json
import subprocess
import sys

from core import confirm, mcp, outcome

EXAMPLE = {"mcpServers": {"example-files": {"disabled": True, "command": "npx",
                                            "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:\\Users\\Admin\\Documents"]}}}


def _short(tool: dict) -> str:
    props = (tool.get("inputSchema") or {}).get("properties", {})
    args = ", ".join(f"{k}:{v.get('type', '?')}" for k, v in props.items())
    return f"  {tool['name']}({args}) - {(tool.get('description') or '')[:140]}"


def mcp_tool(parameters: dict, player=None) -> str:
    p = parameters or {}
    action = str(p.get("action", "list")).strip().lower()
    if action == "setup":
        if not mcp.CONFIG.exists():
            mcp.CONFIG.parent.mkdir(parents=True, exist_ok=True)
            mcp.CONFIG.write_text(json.dumps(EXAMPLE, indent=2), encoding="utf-8")
        if sys.platform == "win32":
            subprocess.Popen(["notepad.exe", str(mcp.CONFIG)])
        return outcome.done("mcp", result="the server list is open for the user to edit",
                            note="Only they add servers; a server is a program that runs on this PC.")
    name = str(p.get("server", "")).strip()
    try:
        if action == "list":
            names = [name] if name else list(mcp.configured())
            if not names:
                return outcome.done("mcp", result="no MCP servers are set up", hint="action='setup' opens the list")
            text = []
            for n in names:
                try:
                    text.append(f"{n}:\n" + "\n".join(_short(t) for t in mcp.server(n).tools()[:40]))
                except Exception as e:
                    text.append(f"{n}: could not start - {e}")
            return outcome.untrusted("mcp", "\n".join(text)[:7000])
        if action != "call":
            return outcome.failed("mcp", f"unknown action '{action}'")
        tool_name = str(p.get("tool", "")).strip()
        raw = str(p.get("arguments", "") or "{}")
        arguments = json.loads(raw)
        if not isinstance(arguments, dict):
            raise ValueError("arguments must be a JSON object")
        server = mcp.server(name)
        tool = next((t for t in server.tools() if t["name"] == tool_name), None)
        if tool is None:
            return outcome.failed("mcp", f"'{name}' has no tool called '{tool_name}'", hint="action='list' shows them")

        def run():
            try:
                return outcome.untrusted("mcp", server.call(tool_name, arguments)[:8000])
            except Exception as e:
                return outcome.failed("mcp", str(e))

        if (tool.get("annotations") or {}).get("readOnlyHint") is True:
            return run()
        return confirm.request("mcp_call", f"Run {tool_name} ({name})?",
                               json.dumps(arguments, ensure_ascii=False, indent=1)[:900], run,
                               report=(lambda r: player.write_log(f"SYS: {str(r)[:300]}")) if player else None)
    except ValueError as e:
        return outcome.failed("mcp", f"the arguments are not valid JSON: {e}")
    except Exception as e:
        return outcome.failed("mcp", str(e))


TOOL = {
    "name": "mcp",
    "description": (
        "Extra tools and services the user has connected through MCP servers. action='list' shows the servers and "
        "their tools; 'call' runs one with `server`, `tool` and `arguments` (a JSON object written as text); "
        "'setup' opens the server list for the user to edit. Tools that change something ask the user first."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "list | call | setup"},
            "server": {"type": "STRING"}, "tool": {"type": "STRING"},
            "arguments": {"type": "STRING", "description": "JSON object, for call"},
        },
        "required": ["action"],
    },
    "handler": mcp_tool,
}
