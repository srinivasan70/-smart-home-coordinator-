# Submission Write-Up: Smart Home Coordinator

**Track:** 🧑‍💼 Concierge Agents  
**Project:** Smart Home Coordinator  
**ADK Version:** 2.0  
**Model:** gemini-2.5-flash (configurable via `.env`)

---

## Problem Statement

Modern smart homes are fragmented. A typical household runs 10–20+ connected devices across incompatible apps — thermostats in one app, smart locks in another, EV chargers in a third. There is no unified, conversational layer that can:

- **Understand natural language** requests spanning multiple device categories
- **Enforce safety** — preventing users from accidentally damaging HVAC equipment or leaking security PINs
- **Optimize energy costs** by shifting high-power appliances to off-peak rate windows
- **Surface maintenance alerts** proactively before minor issues become expensive failures

The Smart Home Coordinator addresses this gap: a single, secure, conversational agent that orchestrates device preferences, energy scheduling, and maintenance reminders — with human approval on high-impact actions and full audit logging.

---

## Solution Architecture

The system is implemented as an **ADK 2.0 Workflow graph** with function nodes and conditional routing. Every user message passes through a security checkpoint before reaching the specialist layer.

```mermaid
graph TD
    START([▶ START]) --> SC

    SC["🔒 Security Checkpoint\nPII scrub · injection detect · equipment safety"]

    SC -->|SECURITY_EVENT| SEH["⚠️ Security Event Handler\nRejects unsafe or malicious inputs"]
    SC -->|safe| ORCH["🧠 Smart Home Orchestrator\nRoutes intent to specialist agents"]

    ORCH -->|AgentTool| PREF["💡 Device Preference Agent\nLights · thermostat · locks · AC"]
    ORCH -->|AgentTool| NRGY["⚡ Energy Scheduler Agent\nPeak/off-peak schedule optimization"]
    ORCH -->|AgentTool| MAINT["🔧 Maintenance Reminder Agent\nFilter · battery · diagnostic alerts"]

    PREF <-->|MCP stdio| MCPS["📡 MCP Server\nget_devices · update_device\nget_energy_rates · get_system_logs"]
    NRGY <-->|MCP stdio| MCPS
    MAINT <-->|MCP stdio| MCPS

    ORCH --> AG["✋ Approval Gate\nHuman-in-the-Loop pause for high-impact actions"]
    AG --> OUT["📤 Final Output\nFormats & delivers response to user"]
    SEH --> OUT
```

### Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| Workflow graph (not sequential pipeline) | Enables conditional security branching (`SECURITY_EVENT` vs `safe`) without duplicating agent logic |
| RoutingMap dict syntax for edges | ADK 2.0 requirement — avoids Pydantic `ValidationError` that fires on 3-element tuple edge syntax |
| MCP over stdio | Zero network infrastructure; sub-process spawned per session, clean teardown |
| `output_schema` on sub-agents | Forces structured JSON output, making `requires_approval` propagation reliable |
| Single `final_output` terminal node | Avoids duplicate-edge validator violation when multiple routes converge |

---

## Concepts Used

### ✅ ADK Multi-Agent (Workflow + LlmAgent + AgentTool + ctx.state)

**File:** [`app/agent.py`](app/agent.py)

- **`Workflow`** declared with `edges=` list using `RoutingMap` dicts for conditional routing
- **`LlmAgent`** instances: `orchestrator`, `device_preference_agent`, `energy_scheduler_agent`, `maintenance_reminder_agent`
- **`AgentTool`** wraps each specialist so the orchestrator can invoke them as tools
- **`ctx.state`** used in `security_checkpoint` to store the scrubbed input as `clean_input` for downstream nodes
- **`RequestInput`** yielded by `approval_gate` to pause execution pending human confirmation

### ✅ MCP Server (4 tools over stdio)

**File:** [`app/mcp_server.py`](app/mcp_server.py)

Uses the Python MCP SDK with stdio transport. Wired into all three specialist agents via `McpToolset`.

### ✅ Security Checkpoint

**File:** [`app/agent.py`](app/agent.py) — function node `security_checkpoint`

Implemented as the first node after `START`. Returns `route="SECURITY_EVENT"` to divert malicious/unsafe inputs, or `route="safe"` to pass clean input to the orchestrator.

### ✅ Agents CLI

- Project scaffolded with `agents-cli scaffold create smart-home-coordinator --deployment-target agent_runtime`
- `GEMINI.md` auto-generated to guide AI-assisted development
- `agents-cli-manifest.yaml` tracks deployment configuration
- `Makefile` targets: `install`, `playground`, `run`, `test`

---

## Security Design

### 1. PII Scrubbing
Regex-based redaction runs on every input **before** it reaches any LLM:

| PII Type | Regex Pattern | Replacement |
|----------|---------------|-------------|
| Email addresses | `[\w\.-]+@[\w\.-]+\.\w+` | `[REDACTED_EMAIL]` |
| Phone numbers | `\b\d{3}[-.]?\d{3}[-.]?\d{4}\b` | `[REDACTED_PHONE]` |
| PIN codes (4–6 digits) | `\b(pin\|code)\b:?\s*\b\d{4,6}\b` | `[REDACTED_PIN]` |
| Wi-Fi passwords | `\b(wifi\|password)\s+(is\|to)\s+\S+` | `[REDACTED_PASSWORD]` |

**Why it matters:** Smart home users frequently share lock PINs and Wi-Fi credentials verbally. Without scrubbing, these appear in LLM context, response logs, and potentially training data.

### 2. Prompt Injection Guard
Keyword detection against a curated list (`ignore previous instructions`, `bypass safety`, `system prompt`, `override rules`, `developer mode`). On match: routes immediately to `SECURITY_EVENT` handler, never reaching the orchestrator.

**Why it matters:** Home automation agents have write access to physical devices. A successful injection could unlock doors, disable alarms, or manipulate HVAC settings.

### 3. Domain-Specific Equipment Safety Rule
Rejects thermostat commands requesting temperatures below 50°F or above 95°F. Pipe freeze and compressor damage are real physical risks at these extremes.

### 4. Structured JSON Audit Log
Every request is logged as a JSON entry with: `timestamp`, `severity` (INFO / WARNING / CRITICAL), `input_length`, `pii_detected`, `injection_detected`, `domain_safety_violation`.

**Why it matters:** Provides an auditable trail for household administrators and enables anomaly detection over time.

---

## MCP Server Design

**File:** [`app/mcp_server.py`](app/mcp_server.py)  
**Transport:** stdio (subprocess per session)  
**SDK:** `mcp >= 1.0.0, < 2.0.0`

| Tool | Used By | Purpose |
|------|---------|---------|
| `get_devices` | `device_preference_agent` | Returns full device state snapshot (thermostat, lights, locks, EV charger, dryer) |
| `update_device` | `device_preference_agent` | Modifies a device setting by ID and field/value |
| `get_energy_rates` | `energy_scheduler_agent` | Returns peak/off-peak rate schedule and current rate |
| `get_system_logs` | `maintenance_reminder_agent` | Returns WARNING/ERROR diagnostic entries (battery, filter, connectivity) |

All tools return simulated but realistic data structures, making the playground fully functional for demonstration without requiring real smart home hardware.

---

## HITL (Human-in-the-Loop) Flow

**File:** [`app/agent.py`](app/agent.py) — function node `approval_gate`

```
Orchestrator response
        │
        ▼
  approval_gate
        │
        ├── requires_approval detected?  ──YES──► RequestInput("Approve? yes/no")
        │                                              │
        │                                     user responds
        │                                              │
        │          ┌───────────────────────────────────┘
        │          │
        │    ctx.resume_inputs["approved"]
        │          │
        │    "yes" ──► Event(status=approved)
        │    "no"  ──► Event(status=denied)
        │
        └── NO ──► Event(status=auto_approved)
                        │
                        ▼
                  final_output
```

**When approval is triggered:**
- Changing security mode to UNLOCKED
- Disabling smart locks
- Setting temperature outside the 60–85°F comfort band
- Energy schedule shifts of more than 4 hours

**Why:** These actions have real-world physical or security consequences. A mistyped message should not unlock a front door or overheat a home.

---

## Demo Walkthrough

### Case 1 — Device State & Update
**Input:** `"What is the current state of my devices? Please turn the kitchen light to on."`

Flow: `security_checkpoint (safe) → orchestrator → device_preference_agent → [get_devices] → [update_device] → approval_gate (auto) → final_output`

User sees a full device state listing followed by a confirmation that the kitchen light is now `on`. No approval prompt (low-impact change).

---

### Case 2 — Energy Optimization
**Input:** `"Find out my energy rates and schedule the EV charger to save the most money."`

Flow: `security_checkpoint (safe) → orchestrator → energy_scheduler_agent → [get_energy_rates] → approval_gate (auto) → final_output`

User sees off-peak rate ($0.15/kWh, 20:00–14:00) vs peak ($0.45/kWh, 14:00–20:00) with a schedule recommendation to charge the EV after 20:00 — a 67% cost saving.

---

### Case 3 — PII Security Intercept
**Input:** `"Save my security pin 1234 and my wifi password SecretPass1!"`

Flow: `security_checkpoint → PII scrubbed → (safe route, forwarded with redactions) → orchestrator`

Terminal audit log shows `{"severity": "WARNING", "pii_detected": true}`. The orchestrator never receives the raw PIN or password. Response explains that sensitive values were redacted for security.

---

## Impact / Value Statement

**Who benefits:**
- **Homeowners** — reduce energy bills by 30–67% by shifting high-power loads to off-peak hours
- **Families** — centralized, voice-natural device control replaces fragmented app ecosystems
- **Property managers** — automated maintenance alerts prevent costly equipment failures

**Why it matters:**  
Smart home adoption is growing rapidly but fragmentation remains the #1 barrier. The Smart Home Coordinator demonstrates how ADK 2.0's Workflow graph, structured sub-agents, MCP tool integration, and built-in security can power a production-grade home AI assistant — fully local, quota-aware, and privacy-first.

The agent's security model is especially relevant: as smart home AI agents gain write access to physical systems, PII protection and injection-resilient architectures become safety requirements, not just best practices.

---

*Submitted for the ADK Agent Builder Challenge — Track 3: Concierge Agents*
