"""Operations tools exposed over MCP.

Each tool is a plain, testable Python function. The MCP transport layer
(server.py) is a thin adapter over this registry, so the business logic
can be unit-tested without speaking the protocol.

Routing policy mirrors how production incident pipelines usually work:
severity decides the channel and the response-time target, not the caller.
"""

from __future__ import annotations

import itertools
from dataclasses import asdict

from . import data

SEVERITIES = ("P1", "P2", "P3", "P4")  # P1 = most severe

ROUTING_POLICY = {
    "P1": {"channels": ["sms", "jira", "email"], "ack_target_minutes": 5, "escalate_to": "on-call lead"},
    "P2": {"channels": ["jira", "email"], "ack_target_minutes": 30, "escalate_to": "site supervisor"},
    "P3": {"channels": ["jira"], "ack_target_minutes": 240, "escalate_to": "maintenance queue"},
    "P4": {"channels": ["jira"], "ack_target_minutes": 1440, "escalate_to": "backlog"},
}

_escalation_counter = itertools.count(1)


class ToolError(ValueError):
    """Raised for bad tool input; surfaced to the MCP client as isError."""


def _site_or_raise(site_id: str) -> data.Site:
    try:
        return data.SITES[site_id]
    except KeyError:
        known = ", ".join(sorted(data.SITES))
        raise ToolError(f"Unknown site_id {site_id!r}. Known demo sites: {known}") from None


def get_site_status(site_id: str) -> dict:
    """Current operational status for one site."""
    site = _site_or_raise(site_id)
    open_incidents = [i for i in data.INCIDENTS if i.site_id == site_id and i.status != "resolved"]
    worst = min((i.severity for i in open_incidents), default=None)
    return {
        **asdict(site),
        "gate_availability_pct": round(100 * site.gates_online / site.gates_total, 1),
        "camera_availability_pct": round(100 * site.cameras_online / site.cameras_total, 1),
        "open_incident_count": len(open_incidents),
        "worst_open_severity": worst,
        "demo_data": True,
    }


def list_open_incidents(site_id: str | None = None, min_severity: str | None = None) -> dict:
    """Open/acknowledged incidents, optionally filtered by site and severity floor."""
    if site_id is not None:
        _site_or_raise(site_id)
    if min_severity is not None and min_severity not in SEVERITIES:
        raise ToolError(f"min_severity must be one of {SEVERITIES}, got {min_severity!r}")
    floor = SEVERITIES.index(min_severity) if min_severity else len(SEVERITIES) - 1
    rows = [
        asdict(i)
        for i in data.INCIDENTS
        if i.status != "resolved"
        and (site_id is None or i.site_id == site_id)
        and SEVERITIES.index(i.severity) <= floor
    ]
    rows.sort(key=lambda r: (SEVERITIES.index(r["severity"]), -r["age_minutes"]))
    return {"count": len(rows), "incidents": rows, "demo_data": True}


# --- Severity classification -------------------------------------------------
# Deterministic, explainable rules. In production this is where a VLM/LLM
# classifier sits; the rule layer stays as a guardrail and a fallback when
# the model is unavailable or low-confidence.

_SAFETY_TERMS = ("injury", "injured", "near-miss", "near miss", "pedestrian", "fire", "smoke",
                 "hazard", "collision", "crash", "trapped", "medical")
_OUTAGE_TERMS = ("offline", "outage", "down", "not responding", "unresponsive", "stopped streaming",
                 "all gates", "site-wide", "power loss")
_DEGRADED_TERMS = ("slow", "queue", "backlog", "misread", "confidence dropping", "intermittent",
                   "degraded", "lagging", "rerouted", "lane closed")
_MINOR_TERMS = ("crackling", "cosmetic", "stale dashboard", "typo", "minor", "workaround")


def classify_severity(description: str, people_at_risk: bool = False,
                      lanes_blocked: int = 0) -> dict:
    """Classify an incident description into P1-P4 with an auditable rationale."""
    if not description or not description.strip():
        raise ToolError("description must be a non-empty string")
    text = description.lower()
    hits: list[str] = []
    score = 0
    for label, terms, weight in (
        ("safety", _SAFETY_TERMS, 50),
        ("outage", _OUTAGE_TERMS, 30),
        ("degradation", _DEGRADED_TERMS, 15),
        ("minor", _MINOR_TERMS, 2),
    ):
        matched = [t for t in terms if t in text]
        if matched:
            hits.append(f"{label}: {', '.join(matched)}")
            score += weight
    if people_at_risk:
        hits.append("signal: people_at_risk=true")
        score += 50
    if lanes_blocked:
        hits.append(f"signal: lanes_blocked={lanes_blocked}")
        score += min(lanes_blocked, 4) * 8

    if score >= 50:
        severity = "P1"
    elif score >= 30:
        severity = "P2"
    elif score >= 12:
        severity = "P3"
    else:
        severity = "P4"
    policy = ROUTING_POLICY[severity]
    return {
        "severity": severity,
        "score": score,
        "rationale": hits or ["no risk signals matched; defaulting to lowest severity"],
        "recommended_channels": policy["channels"],
        "ack_target_minutes": policy["ack_target_minutes"],
        "escalate_to": policy["escalate_to"],
    }


def create_escalation(title: str, site_id: str, severity: str,
                      incident_id: str | None = None, assignee: str | None = None) -> dict:
    """Create an escalation routed by severity policy (in-memory demo store)."""
    _site_or_raise(site_id)
    if severity not in SEVERITIES:
        raise ToolError(f"severity must be one of {SEVERITIES}, got {severity!r}")
    if incident_id is not None and incident_id not in {i.incident_id for i in data.INCIDENTS}:
        raise ToolError(f"Unknown incident_id {incident_id!r}")
    policy = ROUTING_POLICY[severity]
    escalation = {
        "escalation_id": f"ESC-{next(_escalation_counter):04d}",
        "title": title,
        "site_id": site_id,
        "incident_id": incident_id,
        "severity": severity,
        "channels": policy["channels"],
        "ack_target_minutes": policy["ack_target_minutes"],
        "assignee": assignee or policy["escalate_to"],
        "status": "created",
        "demo_data": True,
    }
    data.ESCALATIONS.append(escalation)
    return escalation


def query_metrics(site_id: str, metric: str, window_hours: int = 24) -> dict:
    """Aggregate a synthetic metric series for a site (avg/min/max/p95)."""
    _site_or_raise(site_id)
    if metric not in data.METRICS:
        raise ToolError(f"metric must be one of {data.METRICS}, got {metric!r}")
    if not 1 <= window_hours <= 168:
        raise ToolError("window_hours must be between 1 and 168")
    series = data.metric_series(site_id, metric, points=window_hours)
    ordered = sorted(series)
    p95 = ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))]
    return {
        "site_id": site_id,
        "metric": metric,
        "window_hours": window_hours,
        "avg": round(sum(series) / len(series), 2),
        "min": ordered[0],
        "max": ordered[-1],
        "p95": p95,
        "latest": series[-1],
        "demo_data": True,
    }


# --- MCP tool registry -------------------------------------------------------

TOOL_SCHEMAS: dict[str, dict] = {
    "get_site_status": {
        "description": "Get current operational status for a terminal site: gate/camera "
                       "availability, queue, throughput, and worst open incident severity.",
        "inputSchema": {
            "type": "object",
            "properties": {"site_id": {"type": "string", "description": "e.g. site-alpha"}},
            "required": ["site_id"],
        },
    },
    "list_open_incidents": {
        "description": "List open incidents, optionally filtered by site and minimum severity (P1-P4).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "site_id": {"type": "string"},
                "min_severity": {"type": "string", "enum": list(SEVERITIES)},
            },
        },
    },
    "classify_severity": {
        "description": "Classify an incident description into severity P1-P4 with rationale "
                       "and recommended escalation routing.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "description": {"type": "string"},
                "people_at_risk": {"type": "boolean", "default": False},
                "lanes_blocked": {"type": "integer", "default": 0, "minimum": 0},
            },
            "required": ["description"],
        },
    },
    "create_escalation": {
        "description": "Create an escalation for an incident; channels and ack target are "
                       "chosen by severity routing policy.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "site_id": {"type": "string"},
                "severity": {"type": "string", "enum": list(SEVERITIES)},
                "incident_id": {"type": "string"},
                "assignee": {"type": "string"},
            },
            "required": ["title", "site_id", "severity"],
        },
    },
    "query_metrics": {
        "description": "Aggregate an operational metric (queue_length, throughput_per_hour, "
                       "camera_uptime_pct, gate_cycle_seconds) over a window of hours.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "site_id": {"type": "string"},
                "metric": {"type": "string", "enum": list(data.METRICS)},
                "window_hours": {"type": "integer", "default": 24, "minimum": 1, "maximum": 168},
            },
            "required": ["site_id", "metric"],
        },
    },
}

TOOL_FUNCTIONS = {
    "get_site_status": get_site_status,
    "list_open_incidents": list_open_incidents,
    "classify_severity": classify_severity,
    "create_escalation": create_escalation,
    "query_metrics": query_metrics,
}


def call_tool(name: str, arguments: dict | None) -> dict:
    if name not in TOOL_FUNCTIONS:
        raise ToolError(f"Unknown tool {name!r}. Available: {', '.join(sorted(TOOL_FUNCTIONS))}")
    return TOOL_FUNCTIONS[name](**(arguments or {}))
