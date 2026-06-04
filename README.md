# Daedalus

Autonomous coding agent platform. Submit a GitHub repository URL and a natural language brief — Daedalus plans the work, asks clarifying questions when needed, waits for your approval, then dispatches an AI coding agent that clones the repo, implements the changes, and opens a pull request.

Built to demonstrate end-to-end multi-agent orchestration: Dify workflow agents for planning, OpenHands for code execution, Mem0 for persistent project memory, and LiteLLM for LLM routing — all coordinated by a Python control plane with human-in-the-loop gates and cost enforcement.

---

## Core AI/ML Engineering

### Multi-Agent Orchestration

The control plane (`backend/app/runner/orchestrator.py`) coordinates three AI subsystems:

1. **Clarification gate** — a Dify chat agent inspects the brief and repo profile; if the brief is ambiguous it returns structured questions before any planning begins.
2. **Plan mode** — a Dify workflow agent decomposes the brief into a structured task list with per-task token estimates and a total cost estimate. The operator approves or rejects the plan before execution.
3. **OpenHands coding agent** — dispatched after approval via the V1 REST API. Works inside a Docker sandbox, clones the target repo, implements changes on a dedicated branch (`daedalus/job-{id}`), and opens a pull request.

### LLM Routing via Hermes

All LLM calls route through [Hermes](../hermes/), a self-hosted LiteLLM gateway shared across the portfolio. Daedalus authenticates with a per-project virtual key (`sk-hermes-daedalus`) and never holds raw provider keys. Three routing modes are supported per job:

| Mode | Behaviour |
|------|-----------|
| `auto` | Local model first (Devstral on port 8400), falls back to cloud on failure |
| `local` | Local model only — zero cloud cost |
| `cloud` | Cloud providers only via LiteLLM failover chain |

OpenHands is configured to call `hermes:8200/v1` as its LLM base URL, making the agent's own LLM calls subject to the same routing and fallback logic.

### App Profile Detection

Before planning, `app_profile.py` shallow-clones the target repository and infers its type (web app, API, CLI), primary language, framework, and which shared platform services it uses (Keycloak, Kong, Hermes, PostgreSQL, Redis). The detected profile is passed to both the clarification agent and the plan workflow as structured inputs, and drives the system context injected into the coding agent.

### Context Injection

`portfolio_context.py` assembles the coding agent's system prompt suffix from three sources:
- **Dify knowledge base** — semantic retrieval of coding conventions keyed by app profile tags
- **CLAUDE.md** — fetched directly from the target repo via the GitHub API
- **Live infrastructure** — `docker ps` output filtered to containers relevant to the target project

If Dify is unreachable, a static fallback rules string is used.

### Persistent Memory

Before each job, `memory.py` queries Hermes's Mem0 endpoint for prior knowledge about the target project. After a job reaches `passed`, the orchestrator saves a summary back to Mem0. This gives the agent accumulated context about the project's conventions, past failures, and architectural decisions across runs.

### Cost Enforcement

`cost_guard.py` enforces two hard limits checked during the agent's event stream:
- **Per-job cap** — kills the agent conversation when cumulative cost exceeds `MAX_COST_PER_JOB` (default $25)
- **Daily cap** — rejects new job submissions when `daily_budget_tracking` exceeds `MAX_DAILY_COST` (default $50)

Concurrency is controlled with an `asyncio.Semaphore(MAX_CONCURRENT_JOBS)`.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Daedalus                                │
│                                                                 │
│  ┌──────────────┐     ┌──────────────────────────────────────┐  │
│  │  Next.js 15  │────▶│          FastAPI Backend             │  │
│  │  :3300       │     │          :8300                       │  │
│  │              │◀────│                                      │  │
│  │  Job submit  │ SSE │  Orchestrator  ─▶  Cost Guard        │  │
│  │  Plan review │     │  Plan Mode     ─▶  App Profile       │  │
│  │  Live logs   │     │  Clarify Gate  ─▶  Memory            │  │
│  └──────────────┘     └───────┬──────────────────────────────┘  │
│                               │                                 │
│                    ┌──────────▼──────────┐                      │
│                    │  OpenHands V1       │                      │
│                    │  :3301              │                      │
│                    │  Docker Sandbox     │                      │
│                    │  clone → edit →     │                      │
│                    │  commit → PR        │                      │
│                    └─────────────────────┘                      │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌─────────────────────┐   │
│  │ PostgreSQL   │  │   Redis 7    │  │   MCP Server        │   │
│  │ Job storage  │  │ Log buffer   │  │  /mcp  (IDE tools)  │   │
│  └──────────────┘  └──────────────┘  └─────────────────────┘   │
└─────────────────────────────┬───────────────────────────────────┘
                              │  hermes-network
              ┌───────────────▼───────────────┐
              │  Hermes  :8200                │
              │  LiteLLM proxy + Dify agents  │
              │  + Mem0 memory + tool registry│
              └───────────────────────────────┘
```

---

## Job State Machine

```
queued ──▶ planning ──▶ awaiting_clarification ──▶ awaiting_approval
                                                          │
                                                       approve
                                                          │
                                                       running ──▶ validating ──▶ passed ──▶ merged
                                                          │                           │
                                                        reject                      failed
```

---

## Services

| Service | Port | Stack | Role |
|---------|------|-------|------|
| backend | 8300 | FastAPI + asyncpg | Control plane: job queue, orchestrator, GitHub integration |
| frontend | 3300 | Next.js 15 | Dashboard: submission form, plan approval, pipeline view, live logs |
| openhands | 3301 | OpenHands V1.7 | Coding agent running in Docker sandbox |
| postgres | 5432 | PostgreSQL 16 | Job records, plan JSON, daily budget tracking |
| redis | 6379 | Redis 7 | SSE log ring buffer per job (24-hour TTL) |
| hermes | 8200 | LiteLLM + Dify + Mem0 | Shared AI gateway — external, started separately |

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Control plane | Python 3.12, FastAPI, asyncpg, httpx, Pydantic Settings |
| Frontend | Next.js 15, TypeScript, Tailwind CSS, Server-Sent Events |
| Coding agent | OpenHands V1 (Docker sandbox with agent-server runtime) |
| LLM routing | Hermes / LiteLLM — local (Devstral) and cloud (Anthropic, OpenAI, Groq) |
| Agent workflows | Dify — plan generation workflow, clarification chat agent, rules knowledge base |
| Memory | Mem0 via Hermes — persistent per-project context |
| GitHub integration | GitHub App, RS256 JWT, short-lived installation tokens |
| Storage | PostgreSQL 16 + Redis 7 |
| IDE integration | MCP server (Streamable HTTP) at `/mcp` |
| Infrastructure | Docker Compose, external `hermes-network` |

---

## API Reference

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Health check |
| `POST` | `/jobs` | Submit a job: `{repo_url, brief, branch, llm_provider}` |
| `GET` | `/jobs` | List all jobs |
| `GET` | `/jobs/{id}` | Job detail |
| `DELETE` | `/jobs/{id}` | Cancel job |
| `GET` | `/jobs/{id}/plan` | Structured plan JSON |
| `POST` | `/jobs/{id}/approve` | Approve plan — triggers code execution |
| `POST` | `/jobs/{id}/reject` | Reject plan — marks job failed |
| `GET` | `/jobs/{id}/logs` | SSE stream of agent logs |
| `POST` | `/webhooks/github` | GitHub App webhook receiver |
| `GET/POST` | `/mcp` | MCP server for IDE tool integration |

---

## Quick Start

**Prerequisites:** Hermes must be running on `hermes-network` before starting Daedalus.

```bash
# Start shared infrastructure first
cd ~/projects/hermes && docker compose up -d

# Create the shared network if it doesn't exist
docker network create hermes-network 2>/dev/null || true
docker network create daedalus-network 2>/dev/null || true

# Start Daedalus
cd ~/projects/daedalus
cp .env.example .env   # fill in GitHub App credentials and Hermes virtual key
make up

# Verify
curl localhost:8300/health
# {"status":"healthy"}
```

Open `http://localhost:3300` and submit a job.

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `postgresql://daedalus:daedalus@postgres:5432/daedalus` | PostgreSQL connection |
| `REDIS_URL` | `redis://redis:6379` | Redis connection |
| `HERMES_URL` | `http://hermes:8200` | Hermes AI gateway URL |
| `HERMES_VIRTUAL_KEY` | — | Per-project virtual key issued by Hermes |
| `GITHUB_APP_ID` | — | GitHub App ID |
| `GITHUB_PRIVATE_KEY_PATH` | `/app/daedalus-app.pem` | Path to RSA private key PEM |
| `GITHUB_WEBHOOK_SECRET` | — | Webhook HMAC secret |
| `GITHUB_PAT` | — | Personal access token (fallback when App not installed on target repo) |
| `OPENHANDS_URL` | `http://openhands:3000` | OpenHands internal URL |
| `MAX_COST_PER_JOB` | `25.0` | Per-job cost kill switch (USD) |
| `MAX_DAILY_COST` | `50.0` | Daily spending cap (USD) |
| `MAX_CONCURRENT_JOBS` | `3` | Parallel agent concurrency limit |
| `DIFY_API_KEY` | — | Dify rules knowledge base API key |
| `DIFY_RULES_DATASET_ID` | — | Dify dataset ID for coding conventions |
| `DIFY_PLAN_WORKFLOW_ID` | — | Dify plan generation workflow ID |
| `DIFY_CLARIFY_API_KEY` | — | Dify clarification chat agent API key |

---

## Database Schema

```sql
jobs (
    id UUID PRIMARY KEY,
    repo_url TEXT,
    branch TEXT,
    brief TEXT,
    status TEXT,           -- queued | planning | awaiting_clarification |
                           --   awaiting_approval | running | validating |
                           --   passed | failed | merged
    cost_usd NUMERIC,
    tokens_used INTEGER,
    plan_json JSONB,
    llm_provider TEXT,     -- auto | local | cloud
    created_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    error_msg TEXT
)

daily_budget_tracking (date DATE, total_cost_usd NUMERIC, job_count INTEGER)

job_plans (id UUID, job_id UUID → jobs, plan_json JSONB, created_at TIMESTAMPTZ)
```

---

## Makefile

```bash
make up      # docker compose up -d --build
make down    # docker compose down
make logs    # docker compose logs -f
make ps      # docker compose ps
```

---

## IDE Integration (MCP)

Any MCP-compatible editor (Cline, Continue, Kilo Code) can submit jobs without opening the browser. Add the following to your MCP client config:

```json
{
  "mcpServers": {
    "daedalus": {
      "url": "http://localhost:8300/mcp"
    }
  }
}
```

Available tools: `submit_task`, `get_task_status`, `cancel_task`, `list_jobs`.
