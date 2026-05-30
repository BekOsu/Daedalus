# Daedalus — Implementation Plan

**Project path:** `~/projects/daedalus/`
**Ports:** 8300 (backend) / 3300 (frontend)
**Foundation:** OpenHands V1 (1.7) — `docker.openhands.dev/openhands/openhands:1.7`
**Agent-server image:** `ghcr.io/openhands/agent-server:1.19.1-python`
**Sandbox:** Docker on VPS (Hetzner CX41 — 4 vCPU / 16 GB RAM, $18/mo)
**LLM routing:** Hermes :8200 via `sk-hermes-daedalus` ($200 safety ceiling)
**Memory:** Dify KB (per-repo outcomes) + Mem0/Qdrant for cross-session memory

---

## ⚡ STATUS — 2026-05-30

**Phase 1 infrastructure: DONE.** Backend API, frontend, GitHub App auth, Redis log buffer, PostgreSQL, docker-compose all running.

**Phase 4A (V1 runner): DONE.** `OpenHandsV1Runner` works end-to-end — stream-start → READY → event polling → terminal detection. Agent spawns, clones repo, runs bash commands. See `tasks/openhands-v1-upgrade/findings.md` for the full debugging log.

**Next:** Phase 4B (Plan Mode via Dify workflow + brief clarification agent). Stale-job recovery in orchestrator is a quick win first.

**Do not change without reading:**
- `tasks/openhands-v1-upgrade/findings.md` — all V1 config constraints with root-cause analysis
- `CHECKLIST.md` — "NEXT SESSION" block at the top with exact values for OH_SANDBOX_KIND, settings.json

---

---

## Architecture Decisions (locked)

| Decision | Choice | Reason |
|---|---|---|
| Agent loop foundation | OpenHands SDK (`openhands.agent_server`) | Pre-built tool dispatch, Docker sandbox, JSONL event stream. Not building from scratch. |
| Agent runner pattern | `JobRunner` Protocol → `OpenHandsV1Runner` impl | Thin abstraction: SWEAgentRunner / AiderRunner addable later without rewrite |
| Sandbox per job | `DockerWorkspace` (one container per job) | Isolation; agent can't escape to host; clean teardown |
| Dispatcher | No — OpenHands only for Phase 1 | No benchmark data yet. Add SWE-agent/Aider runners only after empirical evidence |
| LLM backend | Hermes virtual key (`hermes/agents` alias → claude-sonnet-4-6) | Failover, semantic cache, cost tracking centralized |
| Cost guard | $25/job hard kill + $50/day global cap | Per-job cap stops runaway; daily cap bounds total spend |
| Plan Mode | Agent generates plan → operator approves BEFORE execution | Verdant's highest-rated feature; prevents building the wrong thing |
| GitHub integration | GitHub App (not user OAuth) | Credentials don't expire; fine-grained permissions; works without browser |
| Branch convention | `daedalus/job-{job_id}` — never push to main directly | Safety; PR review trail |
| Merge policy | Auto-merge only on PASSED (all 4 validation stages) | No broken code ever reaches main |
| Memory | Mem0/Qdrant via Hermes `/v1/memory/*` | Cross-project, cross-session context accumulation |

---

## Phase 1 — File Manifest

### 1. Prerequisites (operator actions before writing code)
- Provision Hetzner VPS (CX31 or CCX12), install Docker + Compose
- Register GitHub App: contents+write, pull_requests+write, metadata+read
- Get domain + TLS (required for GitHub App OAuth callback URL)
- Add `sk-hermes-daedalus` to `~/projects/hermes/app/keys.py`
- Create `~/projects/daedalus/` repo

### 2. Backend — Control Plane (FastAPI)

| File | Responsibility |
|---|---|
| `backend/app/main.py` | FastAPI lifespan, routers mounted, CORS |
| `backend/app/config.py` | Pydantic Settings: DATABASE_URL, REDIS_URL, HERMES_URL, HERMES_VIRTUAL_KEY, GITHUB_APP_ID, GITHUB_PRIVATE_KEY_PATH, GITHUB_WEBHOOK_SECRET, OPENHANDS_WORKSPACE_DIR |
| `backend/app/models/job.py` | Job dataclass: id (uuid), repo_url, branch, brief, status (queued/planning/awaiting_approval/running/validating/passed/failed/merged), cost_usd, tokens_used, plan_json, created_at, completed_at, error_msg |
| `backend/app/storage/postgres.py` | asyncpg pool, init from `shared/init.sql` |
| `backend/app/storage/redis_store.py` | log ring buffer per job_id (LPUSH / LRANGE / EXPIRE 24h) |
| `backend/app/api/jobs.py` | POST /jobs, GET /jobs, GET /jobs/{id}, DELETE /jobs/{id}, POST /jobs/{id}/approve, POST /jobs/{id}/reject |
| `backend/app/api/plan.py` | GET /jobs/{id}/plan → structured plan JSON |
| `backend/app/api/logs.py` | GET /jobs/{id}/logs (SSE — EventSource compatible) |
| `backend/app/api/health.py` | GET /health → {"status":"healthy"} |
| `backend/app/api/github.py` | POST /webhooks/github (installation, push events) |

### 3. Backend — Agent Runner

| File | Responsibility |
|---|---|
| `backend/app/runner/job_runner.py` | `JobRunner` Protocol definition + `OpenHandsRunner` impl: starts `openhands.agent_server`, submits task via WebSocket, streams JSONL events to Redis log buffer |
| `backend/app/runner/plan_mode.py` | Before execution: calls `hermes/agents` to generate structured plan (files to change, test strategy, cost estimate), writes plan_json to DB, returns for operator approval |
| `backend/app/runner/orchestrator.py` | Pulls approved jobs from queue, calls runner.run(), manages concurrency (asyncio semaphore) |
| `backend/app/runner/cost_guard.py` | Per-job cost accumulator; kills agent loop + marks FAILED if >$25; daily tracker vs $50 cap — rejects new jobs if over |
| `backend/app/runner/portfolio_context.py` | Loads ~/projects/SERVICES.md + REFERENCE.md as agent system prompt prefix |
| `backend/app/runner/memory.py` | Before job: `GET hermes:8200/v1/memory/search` (project name); after PASSED job: `POST /v1/memory/add` (what was built, conventions discovered) |

### 4. MCP Server (Phase 1.5 — expose Daedalus to any IDE)

| File | Responsibility |
|---|---|
| `backend/app/mcp/server.py` | Streamable HTTP MCP server exposing 4 tools: `submit_task(description, repo, branch)`, `get_task_status(task_id)`, `cancel_task(task_id)`, `list_jobs()` |

Mounted at `GET /mcp` (discovery) + `POST /mcp` (Streamable HTTP transport). Auth via OAuth 2.1 bearer token (same Hermes virtual key pattern). Any IDE tool with MCP support (Cline 62K★, Continue 33K★, Kilo Code 19K★, Claude Code) can trigger Daedalus jobs directly from the editor — no IDE extension to build.

### 5. GitHub Integration

| File | Responsibility |
|---|---|
| `backend/app/github/app_auth.py` | Generate JWT from App private key (RS256), exchange for installation access token |
| `backend/app/github/repo.py` | clone(repo_url, token, dir), create_branch(daedalus/job-{id}), stage_all(), commit(msg), push(), open_pr(title, body), merge_pr(pr_number) |

### 5. Self-Validation Pipeline

The pipeline runs inside the job Docker container as part of every job. OpenHands agent executes each stage via its TerminalTool:

| Stage | What runs | Failure handling |
|---|---|---|
| 1 — Build | `docker build .` | Agent patches Dockerfile, max 3 retries, then FAILED |
| 2 — Compose | `docker compose up -d` → poll /health × 60s | FAILED if any container unhealthy after 60s |
| 3 — Tests | auto-detect: `pytest` / `npm test` / `go test ./...` | FAILED if non-zero exit |
| 4 — Smoke | call each endpoint in README / openapi.json, assert 200 | FAILED if any endpoint returns non-200 |

On PASSED: agent commits + pushes + opens PR + auto-merges.
On FAILED: structured failure report to job log, no push.

### 6. Frontend (Next.js 15, GradifyHub design system)

| File | Responsibility |
|---|---|
| `frontend/src/app/page.tsx` | Job submission form: repo URL, brief textarea, model selector, submit button |
| `frontend/src/app/jobs/page.tsx` | Jobs list: status badge, repo name, brief preview, cost meter, time, link to detail |
| `frontend/src/app/jobs/[id]/page.tsx` | Job detail: Plan view (approve/reject gate) → Pipeline DAG → Live log tail → cost graph → PR link |
| `frontend/src/components/PlanApproval.tsx` | Full-width Plan Mode gate: task breakdown table, file list, cost estimate, Approve / Edit / Reject buttons |
| `frontend/src/components/LogStream.tsx` | SSE consumer, auto-scroll, ANSI decode, search/filter |
| `frontend/src/components/CostMeter.tsx` | Live $X.XX / $25 progress bar (brand-green fill, red >$20) |
| `frontend/src/components/JobPipeline.tsx` | DAG: clone → plan → [approval gate] → implement → build → test → validate → PR → merge |
| `frontend/src/components/AgentCard.tsx` | Per-agent status card: pulsing dot, current task, last output line |

GradifyHub design tokens: Inter, `bg-background`, `text-foreground`, `text-primary` (green-600), `rounded-xl` cards, `shadow-sm`. Loading skeleton + error + empty states required on every async component.

### 7. Infrastructure

| File | Responsibility |
|---|---|
| `docker-compose.yml` | backend (8300), frontend (3300), postgres (5432), redis (6379); all env vars have `${VAR:-default}` |
| `.env.example` | All vars documented with descriptions |
| `backend/Dockerfile` | Python 3.12 + openhands + uvicorn |
| `frontend/Dockerfile` | Node 20, next build |
| `shared/init.sql` | jobs table, daily_budget_tracking table, job_plans table |
| `Makefile` | `make up`, `make down`, `make logs`, `make ps` |

---

## Hermes Extension (do alongside Phase 1)

- Add `sk-hermes-daedalus` to `~/projects/hermes/app/keys.py`: `budget_limit_usd: 200.0`, `allowed_models: ["hermes/*", "anthropic/claude-sonnet-4-6", "anthropic/claude-haiku-4-5-20251001"]`

---

## Phase 1 Definition of Done

- [ ] Submit any project from `~/projects/` → Daedalus clones, shows Plan, on approval: implements, builds, tests, merges PR
- [ ] Plan Mode: operator sees task breakdown + cost estimate before any execution token is spent
- [ ] Dashboard streams live logs; cost and status visible at all times
- [ ] $25/job hard kill enforced
- [ ] $50/day global cap enforced (new jobs rejected with message)
- [ ] Session memory: Daedalus remembers conventions per project across jobs
- [ ] All services healthy on VPS (`make ps` shows all green)

---

## OpenHands V1 — Critical Config Notes (verified 2026-05-30)

These are non-obvious constraints discovered through debugging. Violating any of them causes silent failures.

### OH_SANDBOX_KIND is required
`docker-compose.yml` must set `OH_SANDBOX_KIND=DockerSandboxServiceInjector`. Without it, OpenHands' `DiscriminatedUnionEnvParser` silently ignores ALL `OH_SANDBOX_*` env vars. Effect: `host_port` stays at 3000 → MCP URL points to wrong port → agent-server gets `McpError: Session terminated` → `stream-start` returns 500.

### Prefix alignment: OH_SANDBOX_* vs SANDBOX_*
With `OH_SANDBOX_KIND` set, the pydantic path is used and reads `OH_SANDBOX_HOST_PORT` / `OH_SANDBOX_STARTUP_GRACE_SECONDS` (with `OH_` prefix). The legacy fallback reads `SANDBOX_HOST_PORT` / `SANDBOX_STARTUP_GRACE_SECONDS` (no prefix). The two paths are mutually exclusive.

### Agent-server containers use DEFAULT bridge network
`oh-agent-server-*` containers are spawned by OpenHands via Docker socket and land on the default bridge — NOT on `daedalus-network` or `hermes-network`. They cannot resolve Docker DNS names (`hermes:8200`, `postgres:5432`). All LLM config must use `host.docker.internal:<host-port>`.

### settings.json base_url must use host.docker.internal
`backend/openhands-data/settings.json` is persisted to volume `daedalus-openhands-data` at `/.openhands/settings.json`. The `llm.base_url` field must be `http://host.docker.internal:8200/v1`, not `http://hermes:8200/v1`. The main OpenHands container can use `hermes:8200` (it's on `hermes-network`), but agent-server containers cannot.

### V1 event format
The `/api/v1/conversation/{id}/events/search` endpoint returns items with `{id, timestamp, source, key, value, kind}`. Terminal states:
- `kind='ConversationStateUpdateEvent'`, `key='execution_status'`, `value='error'|'finished'|'stopped'`
- `kind='ConversationErrorEvent'`, `code=...`, `detail=...`

The legacy V0 `action`/`observation`/`type` fields do NOT appear in V1 events.

### Startup grace: 120s minimum
Default `STARTUP_GRACE_SECONDS=15` is too short. `OH_SANDBOX_STARTUP_GRACE_SECONDS=120` is required for agent-server containers to start on development machines.

---

## Resolved Decisions

1. **VPS spec**: Hetzner CX41 — $18/mo, 4 shared vCPU / 16 GB RAM. Handles 3–4 parallel jobs.
2. **Domain**: daedalus.build
3. **GitHub App name**: "Daedalus" — register at github.com/settings/apps (operator action).

---

## Phase 2 — Web Code Editor (after Phase 1)

- Monaco editor panel in job detail page
- File browser sidebar (tree view, click to open)
- WebSocket live diff: agent writes file → browser shows change
- Inline comment from browser → fed into agent loop as continuation

## Phase 3 — Browser + Terminal + Computer-Use (after Phase 2)

- noVNC panel (headless Chromium in job container, streamed to iframe)
- xterm.js terminal panel (WebSocket → exec into container)
- Playwright inside container, agent drives via tool calls
