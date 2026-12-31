"""Seeded demo data for the ops MCP server.

All data in this module is SYNTHETIC and invented for demonstration.
Site names, incidents, and metrics do not describe any real employer,
customer, terminal, or deployment.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field


@dataclass
class Site:
    site_id: str
    name: str
    region: str
    gates_total: int
    gates_online: int
    cameras_total: int
    cameras_online: int
    queue_length: int
    throughput_per_hour: int
    status: str  # operational | degraded | outage


@dataclass
class Incident:
    incident_id: str
    site_id: str
    title: str
    category: str  # safety | equipment | network | software | throughput
    severity: str  # P1 (critical) .. P4 (low)
    status: str  # open | acknowledged | resolved
    age_minutes: int
    summary: str


SITES: dict[str, Site] = {
    s.site_id: s
    for s in [
        Site("site-alpha", "Alpha Terminal (demo)", "southeast", 12, 12, 48, 47, 6, 142, "operational"),
        Site("site-bravo", "Bravo Terminal (demo)", "southeast", 8, 7, 32, 29, 18, 96, "degraded"),
        Site("site-charlie", "Charlie Terminal (demo)", "midwest", 16, 16, 64, 64, 3, 188, "operational"),
        Site("site-delta", "Delta Terminal (demo)", "west", 10, 6, 40, 31, 34, 58, "degraded"),
    ]
}

INCIDENTS: list[Incident] = [
    Incident("INC-1001", "site-bravo", "Gate 4 barrier arm not responding", "equipment", "P2", "open", 47,
             "Barrier arm at gate 4 fails to raise; lane closed, traffic rerouted to gate 5."),
    Incident("INC-1002", "site-delta", "Camera cluster offline at inspection lanes", "network", "P2", "acknowledged", 122,
             "Nine cameras on the inspection-lane switch stopped streaming; edge inference running on cached frames."),
    Incident("INC-1003", "site-alpha", "Driver reported near-miss at pedestrian crossing", "safety", "P1", "open", 14,
             "Near-miss between a yard tractor and a pedestrian near gate 2 crossing; no injury reported."),
    Incident("INC-1004", "site-delta", "Queue length above threshold", "throughput", "P3", "open", 65,
             "Inbound queue at 34 trucks against a threshold of 25; two lanes closed for maintenance."),
    Incident("INC-1005", "site-charlie", "OCR misreads on damaged container codes", "software", "P3", "open", 240,
             "Vision model confidence dropping on rust-damaged container IDs; manual entry rate up 4%."),
    Incident("INC-1006", "site-bravo", "Intercom audio crackling at gate 1", "equipment", "P4", "open", 480,
             "Intercom intelligible but noisy; workaround in place via phone bridge."),
    Incident("INC-1007", "site-alpha", "Stale dashboard metrics after deploy", "software", "P4", "resolved", 900,
             "Metrics pipeline lagged 20 minutes after a config deploy; fixed and verified."),
]

# Escalations created at runtime live here (in-memory only).
ESCALATIONS: list[dict] = []

METRICS = ("queue_length", "throughput_per_hour", "camera_uptime_pct", "gate_cycle_seconds")


def metric_series(site_id: str, metric: str, points: int = 24) -> list[float]:
    """Deterministic synthetic time series so demos and tests are reproducible."""
    seed = int(hashlib.sha256(f"{site_id}:{metric}".encode()).hexdigest()[:8], 16)
    base = {
        "queue_length": 12.0,
        "throughput_per_hour": 130.0,
        "camera_uptime_pct": 97.5,
        "gate_cycle_seconds": 84.0,
    }[metric]
    series = []
    for i in range(points):
        wave = math.sin((seed % 360 + i * 15) * math.pi / 180.0)
        jitter = ((seed >> (i % 16)) & 0xF) / 15.0 - 0.5
        scale = base * 0.18
        value = base + wave * scale + jitter * scale * 0.6
        if metric == "camera_uptime_pct":
            value = min(100.0, max(88.0, value))
        series.append(round(max(0.0, value), 2))
    return series
