import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ops_mcp import server  # noqa: E402


def msg(method, params=None, request_id=1):
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}


class TestProtocol(unittest.TestCase):
    def test_initialize_negotiates_version(self):
        resp = server.handle_message(msg("initialize", {"protocolVersion": "2024-11-05"}))
        self.assertEqual(resp["result"]["protocolVersion"], "2024-11-05")
        self.assertIn("tools", resp["result"]["capabilities"])

    def test_initialize_unknown_version_falls_back(self):
        resp = server.handle_message(msg("initialize", {"protocolVersion": "1999-01-01"}))
        self.assertIn(resp["result"]["protocolVersion"], server.SUPPORTED_PROTOCOLS)

    def test_notification_gets_no_response(self):
        self.assertIsNone(server.handle_message(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_tools_list_exposes_five_tools_with_schemas(self):
        resp = server.handle_message(msg("tools/list"))
        names = [t["name"] for t in resp["result"]["tools"]]
        self.assertEqual(sorted(names), ["classify_severity", "create_escalation",
                                         "get_site_status", "list_open_incidents",
                                         "query_metrics"])
        for tool in resp["result"]["tools"]:
            self.assertEqual(tool["inputSchema"]["type"], "object")

    def test_tools_call_success(self):
        resp = server.handle_message(msg("tools/call", {
            "name": "get_site_status", "arguments": {"site_id": "site-bravo"}}))
        self.assertFalse(resp["result"]["isError"])
        payload = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(payload["site_id"], "site-bravo")

    def test_tools_call_tool_error_is_iserror_not_crash(self):
        resp = server.handle_message(msg("tools/call", {
            "name": "get_site_status", "arguments": {"site_id": "nope"}}))
        self.assertTrue(resp["result"]["isError"])

    def test_tools_call_unknown_tool_and_bad_args(self):
        resp = server.handle_message(msg("tools/call", {"name": "launch_missiles"}))
        self.assertTrue(resp["result"]["isError"])
        resp = server.handle_message(msg("tools/call", {
            "name": "get_site_status", "arguments": {"wrong": 1}}))
        self.assertTrue(resp["result"]["isError"])

    def test_unknown_method_and_ping(self):
        self.assertEqual(server.handle_message(msg("bogus/method"))["error"]["code"], -32601)
        self.assertEqual(server.handle_message(msg("ping"))["result"], {})

    def test_serve_round_trip_over_stdio(self):
        requests = "\n".join(json.dumps(m) for m in [
            msg("initialize", {"protocolVersion": "2025-03-26"}, 1),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            msg("tools/call", {"name": "classify_severity",
                               "arguments": {"description": "fire and smoke at gate 3"}}, 2),
        ]) + "\n"
        out = io.StringIO()
        server.serve(io.StringIO(requests), out)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(lines), 2)  # notification produced no response
        payload = json.loads(lines[1]["result"]["content"][0]["text"])
        self.assertEqual(payload["severity"], "P1")


if __name__ == "__main__":
    unittest.main()
