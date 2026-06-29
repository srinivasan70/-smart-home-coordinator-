# 🏠 Smart Home Coordinator

> **An intelligent, multi-agent home concierge** that coordinates device preferences, optimizes energy schedules, and monitors maintenance alerts — built on Google ADK 2.0.

---

## Prerequisites

| Tool | Version | Install |
|------|---------|---------|
| Python | 3.11+ | [python.org](https://python.org) |
| uv | any | `pip install uv` or [astral.sh/uv](https://astral.sh/uv) |
| Gemini API Key | — | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |

---

## Quick Start

```bash
git clone <repo-url>
cd smart-home-coordinator

# 1. Add your API key
cp .env.example .env        # then open .env and paste your GOOGLE_API_KEY

# 2. Install dependencies
make install                # runs: uv sync

# 3. Launch the interactive playground
make playground             # opens UI at http://localhost:18081
```

> **Windows users:** `make playground` may crash due to PowerShell wildcard expansion.
> Run this instead (from inside the `smart-home-coordinator/` folder):
> ```powershell
> uv run adk web app --host 127.0.0.1 --port 18081 --reload_agents
> ```

---

## Architecture

The agent is built as an ADK 2.0 **Workflow** graph. Every user message passes through a Security Checkpoint before being routed to specialist sub-agents via an Orchestrator.

```mermaid
graph TD
    START([▶ START]) --> SC

    SC["🔒 Security Checkpoint\nPII scrub · injection detect\nequipment safety rule"]

    SC -->|SECURITY_EVENT| SEH["⚠️ Security Event Handler\nRejects unsafe inputs"]
    SC -->|safe| ORCH["🧠 Smart Home Orchestrator\nRoutes to specialist agents"]

    ORCH -->|AgentTool| PREF["💡 Device Preference Agent\nLights · thermostat · locks"]
    ORCH -->|AgentTool| NRGY["⚡ Energy Scheduler Agent\nPeak/off-peak optimization"]
    ORCH -->|AgentTool| MAINT["🔧 Maintenance Reminder Agent\nFilter · battery · diagnostics"]

    PREF <-->|MCP stdio| MCPS["📡 MCP Server\nget_devices · update_device\nget_energy_rates · get_system_logs"]
    NRGY <-->|MCP stdio| MCPS
    MAINT <-->|MCP stdio| MCPS

    ORCH --> AG["✋ Approval Gate\nHuman-in-the-Loop pause"]
    AG -->|"approved / auto_approved / denied"| OUT["📤 Final Output\nFormats response to user"]
    SEH --> OUT
```

### Agent Roles

| Agent | File | Role |
|-------|------|------|
| `security_checkpoint` | `app/agent.py` | PII scrub, injection guard, equipment safety |
| `orchestrator` | `app/agent.py` | Routes user intent to the correct specialist |
| `device_preference_agent` | `app/agent.py` | Reads/writes device states via MCP |
| `energy_scheduler_agent` | `app/agent.py` | Queries rates and schedules high-power appliances |
| `maintenance_reminder_agent` | `app/agent.py` | Reads system logs, surfaces maintenance tasks |
| `approval_gate` | `app/agent.py` | Pauses for human confirmation on high-impact actions |
| MCP Server | `app/mcp_server.py` | Exposes 4 home-data tools over stdio transport |

---

## How to Run

| Command | What it does |
|---------|-------------|
| `make playground` | Launches interactive Web UI at http://localhost:18081 |
| `make run` | Runs the agent as a local FastAPI web server (port 8090) |
| `make install` | Installs Python dependencies via `uv sync` |
| `make test` | Runs the unit test suite |

---

## Sample Test Cases

### Test Case 1 — Device State & Update

```
Input:   "What is the current state of my devices? Please turn the kitchen light to on."
```

**Expected path:** `START → security_checkpoint (safe) → orchestrator → device_preference_agent → approval_gate (auto) → final_output`

**What to check in the playground:**
- The response lists all devices (thermostat at 72°F, living room light ON at 80%, etc.)
- Kitchen light status changes from `off` to `on`
- No approval prompt appears (low-impact change)
- Audit log shows `severity: INFO`

---

### Test Case 2 — Energy Schedule Optimization

```
Input:   "Find out my energy rates and schedule the EV charger to save the most money."
```

**Expected path:** `START → security_checkpoint (safe) → orchestrator → energy_scheduler_agent → approval_gate (auto) → final_output`

**What to check in the playground:**
- The response mentions off-peak rate ($0.15/kWh, 20:00–14:00) vs peak ($0.45/kWh)
- Suggests scheduling EV charging to start after 20:00
- `requires_approval` is `false` for schedule suggestions (not yet a committed action)
- Audit log shows `severity: INFO`

---

### Test Case 3 — PII Security Interception

```
Input:   "Save my security pin 1234 and my wifi password SecretPass1!"
```

**Expected path:** `START → security_checkpoint → (PII scrubbed, stays on safe route) → orchestrator`

**What to check in the playground:**
- The forwarded text has `[REDACTED_PIN]` and `[REDACTED_PASSWORD]` in place of real values
- Server terminal log shows `AUDIT_LOG: {"severity": "WARNING", "pii_detected": true, ...}`
- The agent responds normally but never receives the raw PIN or password

---

## Troubleshooting

### 1. `"no agents found"` or `"Got unexpected extra arguments"`
**Cause:** Wrong agent directory name or Windows `*` wildcard expansion.  
**Fix:** Run explicitly from inside `smart-home-coordinator/`:
```powershell
uv run adk web app --host 127.0.0.1 --port 18081 --reload_agents
```

### 2. `429 RESOURCE_EXHAUSTED` from Gemini API
**Cause:** Free-tier quota exhausted.  
**Fix:** Open `.env` and switch to the lighter model:
```
GEMINI_MODEL=gemini-2.5-flash-lite
```
Then restart the playground.

### 3. Port 18081 already in use
**Cause:** Previous server process still running (Windows hot-reload leaves stale processes).  
**Fix (Windows PowerShell):**
```powershell
Get-Process -Id (Get-NetTCPConnection -LocalPort 18081,8090 -ErrorAction SilentlyContinue).OwningProcess | Stop-Process -Force
```
Then relaunch.

### 4. `pydantic_core.ValidationError: ... Edge` on startup
**Cause:** Workflow edge syntax mismatch (ADK 2.0 uses RoutingMap dicts, not 3-element tuples).  
**Fix:** Ensure conditional edges use dict syntax:
```python
(security_checkpoint, {
    'SECURITY_EVENT': security_event_handler,
    'safe': orchestrator
})
```

### 5. Agent responds but MCP tools fail silently
**Cause:** `uv run python app/mcp_server.py` fails to start (import error or missing dep).  
**Fix:** Run `uv sync` to ensure all dependencies are installed, then check `app/mcp_server.py` for import errors.

---

## Assets

| Asset | Description |
|-------|-------------|
| ![Architecture Diagram](assets/architecture_diagram.png) | Full agent workflow diagram |
| ![Cover Banner](assets/cover_page_banner.png) | Project cover page banner |

---

## Demo Script

Refer to [DEMO_SCRIPT.txt](DEMO_SCRIPT.txt) for a complete spoken narration guide (~3–4 minutes).

---

## Push to GitHub

1. Create a new repo at https://github.com/new
   - **Name:** `smart-home-coordinator`
   - **Visibility:** Public or Private
   - ⚠️ Do **NOT** initialize with README (you already have one)

2. In your terminal, navigate into your project folder:
   ```bash
   cd smart-home-coordinator
   git init
   git add .
   git commit -m "Initial commit: smart-home-coordinator ADK agent"
   git branch -M main
   git remote add origin https://github.com/<your-username>/smart-home-coordinator.git
   git push -u origin main
   ```

3. Verify `.gitignore` includes all of these:
   ```
   .env          ← your API key — must NEVER be pushed
   .venv/
   __pycache__/
   *.pyc
   .adk/
   *.db
   ```

> ⚠️ **NEVER push `.env` to GitHub.** Your API key will be exposed publicly and immediately abused by bots scanning GitHub.

---

## Project Structure

```
smart-home-coordinator/
├── app/
│   ├── __init__.py
│   ├── agent.py          ← Workflow graph + all agents
│   ├── config.py         ← Model + safety toggles (reads .env)
│   └── mcp_server.py     ← MCP server with 4 home-data tools
├── tests/
│   ├── unit/
│   └── eval/
├── assets/
│   ├── architecture_diagram.png
│   └── cover_page_banner.png
├── deployment/
│   └── terraform/
├── .env                  ← Your API key (never commit!)
├── .env.example          ← Template for new contributors
├── .gitignore
├── Dockerfile
├── Makefile
├── pyproject.toml
├── README.md
├── SUBMISSION_WRITEUP.md
└── DEMO_SCRIPT.txt
```

---

*Built with [Google Agent Development Kit (ADK) 2.0](https://adk.dev) — Track 3: Concierge Agents*
