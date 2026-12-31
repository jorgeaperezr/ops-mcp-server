# Ops MCP Server

A [Model Context Protocol](https://modelcontextprotocol.io) server that gives AI agents
safe, structured access to terminal/gate operations: site status, open incidents,
severity classification, escalation routing, and operational metrics.

Built as a portfolio project (Dec 2026) distilled from production forward-deployed
engineering work — deploying vision/agentic AI into real-world gate operations across
~20 sites. **All data is synthetic demo data.** No employer or customer information,
names, or code are included.

## Why this exists

Agents are only as useful as the tools they can call. In operations environments the
hard part is not the model — it is giving the model a small, well-typed, auditable
tool surface with guardrails:

- **Severity decides routing, not the caller.** `create_escalation` picks channels
  (SMS/Jira/email) and acknowledgement targets from a policy table keyed by severity.
  An agent cannot page the on-call lead for a P4, or quietly file a P1 as a backlog item.
- **Classification is explainable.** `classify_severity` returns the matched signals
  behind every P1–P4 call, so a human can audit *why* — the rule layer doubles as a
  fallback when a model classifier is unavailable or low-confidence.
- **Errors are data, not crashes.** Bad input returns MCP `isError` content the agent
  can read and self-correct from (including the list of valid site IDs).

## Architecture

```mermaid
flowchart LR
    subgraph Client["MCP client (Claude Desktop / Claude Code / agent)"]
        LLM["LLM + tool selection"]
    end
    subgraph Server["ops-mcp-server (stdio, JSON-RPC 2.0)"]
        Proto["server.py<br/>initialize · tools/list · tools/call"]
        Registry["tools.py<br/>registry + routing policy"]
        Logic["tool functions<br/>status · incidents · classify<br/>escalate · metrics"]
        Data["data.py<br/>seeded synthetic demo data"]
    end
    LLM <-->|"MCP over stdio"| Proto
    Proto --> Registry --> Logic --> Data
```

The transport is intentionally zero-dependency (Python 3.10+ standard library only),
so a reviewer can run it with no install step. Tool logic lives behind a plain
registry in `tools.py`; swapping the transport for the official `mcp` SDK touches
only `server.py`.

## Tools

| Tool | Purpose | Key inputs |
|---|---|---|
| `get_site_status` | Gate/camera availability, queue, throughput, worst open severity | `site_id` |
| `list_open_incidents` | Open incidents sorted by severity, filterable | `site_id?`, `min_severity?` |
| `classify_severity` | P1–P4 classification with rationale + routing | `description`, `people_at_risk?`, `lanes_blocked?` |
| `create_escalation` | Create an escalation routed by severity policy | `title`, `site_id`, `severity`, `incident_id?` |
| `query_metrics` | avg/min/max/p95 for an operational metric | `site_id`, `metric`, `window_hours?` |

Severity routing policy: **P1** → SMS + Jira + email, ack in 5 min, on-call lead ·
**P2** → Jira + email, 30 min, site supervisor · **P3** → Jira, 4 h, maintenance
queue · **P4** → Jira, 24 h, backlog.

## Quick start

```bash
git clone https://github.com/jorgeaperezr/ops-mcp-server
cd ops-mcp-server

# Run the demo client (no MCP client needed)
PYTHONPATH=src python3 examples/demo_client.py

# Run the tests (unittest, no dependencies)
PYTHONPATH=src python3 -m unittest discover -s tests -v

# Or install it
pip install .
ops-mcp-server
```

### Use with Claude Desktop / Claude Code

Add to your MCP config (see `examples/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "ops": {
      "command": "python3",
      "args": ["-m", "ops_mcp"],
      "env": { "PYTHONPATH": "/absolute/path/to/ops-mcp-server/src" }
    }
  }
}
```

Then ask things like: *"Which sites are degraded right now, and what's the worst
open incident at each?"* or *"A driver reported a pedestrian near-miss at site-alpha
and one lane is closed — classify it and escalate."*

### Example tool call

```json
{"jsonrpc": "2.0", "id": 2, "method": "tools/call",
 "params": {"name": "classify_severity",
            "arguments": {"description": "Pedestrian near-miss at gate 2, lane closed",
                          "people_at_risk": true, "lanes_blocked": 1}}}
```

```json
{
  "severity": "P1",
  "score": 123,
  "rationale": ["safety: near-miss, pedestrian", "degradation: lane closed",
                "signal: people_at_risk=true", "signal: lanes_blocked=1"],
  "recommended_channels": ["sms", "jira", "email"],
  "ack_target_minutes": 5,
  "escalate_to": "on-call lead"
}
```

## Design decisions

- **Small tool surface.** Five tools an agent can reason about, instead of a raw
  database or a REST API mirror. Each maps to a decision an operator actually makes.
- **Policy in the server, not the prompt.** Routing, ack targets, and severity
  floors are enforced server-side; prompt injection or a confused model cannot
  downgrade a safety incident's routing.
- **Deterministic demo data.** Metric series are seeded, so demos and tests are
  reproducible byte-for-byte.
- **Honest scope.** This is a portfolio demo with in-memory state. Production would
  add auth, persistence, audit logging, and real integrations behind the same
  tool contracts — the contracts are the point.

## Roadmap

- [ ] Official `mcp` SDK transport option alongside the stdlib one
- [ ] Streamable HTTP transport with bearer auth
- [ ] Model-backed severity classifier behind the rule guardrail, gated by the
      [agent-eval-harness](https://github.com/jorgeaperezr/agent-eval-harness) golden set
- [ ] Persistence + audit log for escalations

## License

MIT — see [LICENSE](LICENSE).
