"""Drive the MCP server over stdio without an MCP client installed.

Usage:  PYTHONPATH=src python3 examples/demo_client.py
"""

import json
import subprocess
import sys


def rpc(proc, method, params=None, request_id=1):
    proc.stdin.write(json.dumps(
        {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}
    ) + "\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())


def main() -> None:
    proc = subprocess.Popen(
        [sys.executable, "-m", "ops_mcp"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    print(json.dumps(rpc(proc, "initialize", {"protocolVersion": "2025-03-26"}), indent=2))
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
    proc.stdin.flush()
    tools = rpc(proc, "tools/list", request_id=2)["result"]["tools"]
    print("Tools:", ", ".join(t["name"] for t in tools))
    for i, (name, args) in enumerate([
        ("get_site_status", {"site_id": "site-delta"}),
        ("list_open_incidents", {"min_severity": "P2"}),
        ("classify_severity", {"description": "Pedestrian near-miss at gate 2, lane closed",
                               "people_at_risk": True, "lanes_blocked": 1}),
        ("query_metrics", {"site_id": "site-alpha", "metric": "queue_length", "window_hours": 24}),
    ], start=3):
        result = rpc(proc, "tools/call", {"name": name, "arguments": args}, request_id=i)
        print(f"\n{name} ->")
        print(result["result"]["content"][0]["text"])
    proc.stdin.close()
    proc.wait(timeout=5)


if __name__ == "__main__":
    main()
