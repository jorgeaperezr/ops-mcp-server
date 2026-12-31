"""MCP server over stdio (JSON-RPC 2.0), zero third-party dependencies.

Implements the Model Context Protocol lifecycle used by Claude Desktop,
Claude Code, and other MCP clients:

    initialize -> notifications/initialized -> tools/list -> tools/call

Why hand-rolled instead of the official SDK? The tool logic is the point
of this repo, and a zero-dependency server runs anywhere Python 3.10+
does — no install step between a reviewer and a working demo. The wire
format follows the MCP specification (protocol versions 2024-11-05 and
2025-03-26); swapping in the official `mcp` SDK later only touches this
file, because tools live in tools.py behind a plain registry.
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from . import tools

SUPPORTED_PROTOCOLS = ("2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "ops-mcp-server", "version": "0.1.0"}


def _result(request_id: Any, result: Any) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle_message(message: dict) -> dict | None:
    """Handle one JSON-RPC message. Returns None for notifications."""
    method = message.get("method", "")
    request_id = message.get("id")
    params = message.get("params") or {}
    is_notification = "id" not in message

    if method == "initialize":
        requested = params.get("protocolVersion")
        version = requested if requested in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[0]
        return _result(request_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
        })
    if is_notification:
        return None  # notifications/initialized, notifications/cancelled, ...
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        listing = [
            {"name": name, "description": schema["description"],
             "inputSchema": schema["inputSchema"]}
            for name, schema in tools.TOOL_SCHEMAS.items()
        ]
        return _result(request_id, {"tools": listing})
    if method == "tools/call":
        name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            payload = tools.call_tool(name, arguments)
        except tools.ToolError as exc:
            return _result(request_id, {
                "content": [{"type": "text", "text": str(exc)}],
                "isError": True,
            })
        except TypeError as exc:  # wrong/missing arguments for the tool
            return _result(request_id, {
                "content": [{"type": "text", "text": f"Invalid arguments for {name}: {exc}"}],
                "isError": True,
            })
        return _result(request_id, {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
            "structuredContent": payload,
            "isError": False,
        })
    return _error(request_id, -32601, f"Method not found: {method}")


def serve(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
    """Read newline-delimited JSON-RPC from stdin until EOF."""
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = _error(None, -32700, "Parse error")
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()
            continue
        response = handle_message(message)
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()


def main() -> None:
    serve()


if __name__ == "__main__":
    main()
