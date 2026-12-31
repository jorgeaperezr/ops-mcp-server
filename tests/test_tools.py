import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ops_mcp import tools  # noqa: E402


class TestSiteStatus(unittest.TestCase):
    def test_known_site(self):
        status = tools.get_site_status("site-alpha")
        self.assertEqual(status["status"], "operational")
        self.assertEqual(status["gate_availability_pct"], 100.0)
        self.assertEqual(status["worst_open_severity"], "P1")  # INC-1003
        self.assertTrue(status["demo_data"])

    def test_unknown_site_raises(self):
        with self.assertRaises(tools.ToolError):
            tools.get_site_status("site-nowhere")


class TestIncidents(unittest.TestCase):
    def test_excludes_resolved_and_sorts_by_severity(self):
        result = tools.list_open_incidents()
        severities = [i["severity"] for i in result["incidents"]]
        self.assertEqual(severities, sorted(severities))
        self.assertNotIn("INC-1007", [i["incident_id"] for i in result["incidents"]])

    def test_severity_floor(self):
        result = tools.list_open_incidents(min_severity="P2")
        self.assertTrue(all(i["severity"] in ("P1", "P2") for i in result["incidents"]))
        self.assertEqual(result["count"], 3)

    def test_site_filter_and_bad_severity(self):
        self.assertEqual(tools.list_open_incidents(site_id="site-delta")["count"], 2)
        with self.assertRaises(tools.ToolError):
            tools.list_open_incidents(min_severity="P9")


class TestClassifySeverity(unittest.TestCase):
    def test_safety_is_p1_with_sms_routing(self):
        result = tools.classify_severity("Pedestrian near-miss at the crossing")
        self.assertEqual(result["severity"], "P1")
        self.assertIn("sms", result["recommended_channels"])
        self.assertEqual(result["ack_target_minutes"], 5)

    def test_outage_is_p2(self):
        result = tools.classify_severity("Camera cluster offline, stopped streaming")
        self.assertEqual(result["severity"], "P2")

    def test_degradation_is_p3(self):
        result = tools.classify_severity("Queue backlog growing, traffic rerouted")
        self.assertEqual(result["severity"], "P3")

    def test_minor_is_p4_and_rationale_present(self):
        result = tools.classify_severity("Intercom crackling, workaround in place")
        self.assertEqual(result["severity"], "P4")
        self.assertTrue(result["rationale"])

    def test_structured_signals_escalate(self):
        result = tools.classify_severity("Unusual activity at gate", people_at_risk=True)
        self.assertEqual(result["severity"], "P1")

    def test_empty_description_raises(self):
        with self.assertRaises(tools.ToolError):
            tools.classify_severity("   ")


class TestEscalation(unittest.TestCase):
    def test_routing_by_severity(self):
        esc = tools.create_escalation("Near-miss follow-up", "site-alpha", "P1",
                                      incident_id="INC-1003")
        self.assertTrue(esc["escalation_id"].startswith("ESC-"))
        self.assertEqual(esc["channels"], ["sms", "jira", "email"])
        self.assertEqual(esc["assignee"], "on-call lead")

    def test_bad_inputs_raise(self):
        with self.assertRaises(tools.ToolError):
            tools.create_escalation("x", "site-alpha", "P9")
        with self.assertRaises(tools.ToolError):
            tools.create_escalation("x", "site-alpha", "P2", incident_id="INC-9999")


class TestMetrics(unittest.TestCase):
    def test_aggregates_are_consistent_and_deterministic(self):
        first = tools.query_metrics("site-alpha", "queue_length", 24)
        second = tools.query_metrics("site-alpha", "queue_length", 24)
        self.assertEqual(first, second)
        self.assertLessEqual(first["min"], first["avg"])
        self.assertLessEqual(first["avg"], first["max"])
        self.assertLessEqual(first["p95"], first["max"])

    def test_bad_metric_and_window_raise(self):
        with self.assertRaises(tools.ToolError):
            tools.query_metrics("site-alpha", "vibes")
        with self.assertRaises(tools.ToolError):
            tools.query_metrics("site-alpha", "queue_length", 9999)


if __name__ == "__main__":
    unittest.main()
