"""A tiny MCP server for the tests: one tool that only reads, one that changes something."""
import json
import sys

TOOLS = [{"name": "add", "description": "adds two numbers", "annotations": {"readOnlyHint": True},
          "inputSchema": {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}}},
         {"name": "write", "description": "changes something",
          "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}}}]

for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    method, p = m["method"], m.get("params", {})
    if method == "initialize":
        result = {"protocolVersion": p["protocolVersion"], "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "1"}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif p["name"] == "add":
        result = {"content": [{"type": "text", "text": str(p["arguments"]["a"] + p["arguments"]["b"])}]}
    else:
        result = {"content": [{"type": "text", "text": "written " + p["arguments"]["path"]}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": result}), flush=True)
