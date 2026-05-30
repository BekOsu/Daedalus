# Daedalus — Build Platform Checklist

**Name:** Daedalus (Greek master craftsman — builds things. Rule 1 match.)
**Cluster:** B (Greek mythology) — platform service
**Project path:** `~/projects/daedalus/`
**Ports:** 8300 (backend API) / 3300 (frontend)
**Foundation:** OpenHands V1 (1.7) — `docker.openhands.dev/openhands/openhands:1.7`

---

## ⚡ NEXT SESSION — READ THIS FIRST

**Date of last session:** 2026-05-30
**Current phase:** Phase 4A — OpenHands V1 runner working end-to-end. Next: Phase 4A remaining items + Phase 4B.

### What is working right now

All Phase 1 infrastructure is shipped and running. The OpenHands V1 runner (`OpenHandsV1Runner` in `backend/app/runner/job_runner.py`) successfully:
- Acquires a GitHub App installation token
- POSTs to `/api/v1/app-conversations/stream-start` and parses the JSON array response
- Extracts `conversation_id` from the `READY` entry
- Polls `/api/v1/conversation/{id}/events/search` using the V1 event format
- Detects terminal state via `kind='ConversationStateUpdateEvent'` + `key='execution_status'`
- Streams agent messages to Redis log buffer

End-to-end verified: job queued → planning → awaiting_approval → running → agent-server spawned → MCP at :3301 confirmed in logs → agent clones repo and runs bash commands.

### What was fixed in the last session (do not undo)

1. **`docker-compose.yml` — OH_SANDBOX_KIND** (CRITICAL):
   ```yaml
   OH_SANDBOX_KIND: ${OH_SANDBOX_KIND:-DockerSandboxServiceInjector}
   OH_SANDBOX_HOST_PORT: ${OH_SANDBOX_HOST_PORT:-3301}
   OH_SANDBOX_STARTUP_GRACE_SECONDS: ${OH_SANDBOX_STARTUP_GRACE_SECONDS:-120}
   ```
   Without `OH_SANDBOX_KIND`, OpenHands' `DiscriminatedUnionEnvParser` silently ignores ALL `OH_SANDBOX_*` vars. `host_port` defaults to 3000 → wrong MCP URL → `McpError: Session terminated` → 500 on stream-start.

2. **`backend/openhands-data/settings.json` — `llm.base_url`** (CRITICAL):
   Must be `http://host.docker.internal:8200/v1` — NOT `http://hermes:8200/v1`.
   Agent-server containers (`oh-agent-server-*`) land on the DEFAULT bridge network, not `daedalus-network` or `hermes-network`. They cannot resolve Docker DNS names.

3. **`backend/app/runner/job_runner.py` — V1 event parsing**:
   Old code checked `action`/`observation`/`type` fields (V0 format — never present in V1).
   New code checks `kind`/`key`/`value` fields — the only terminal detection that works in V1.

### What is next (immediate priorities)

1. **Dify KB + workflow configuration** (operator action — no code needed):
   All Phase 4B code is wired. Dify just needs to be configured:
   - Seed universal + conditional rules in Dify KB (for context injection)
   - Create plan generation workflow in Dify UI (input: repo_url/brief/app_profile → output: tasks/cost/warnings JSON)
   - Create clarification agent in Dify UI (input: brief/app_profile → output: JSON array of {id, question})
   - Set `DIFY_PLAN_WORKFLOW_ID` and `DIFY_CLARIFY_API_KEY` in `.env`
   Until configured, plan generation uses the static fallback and clarification is skipped.

2. **Full E2E test** — submit a real job against a real repo from `~/projects/` and verify the agent completes the task and opens a PR. Check Hermes health first: `docker logs hermes-litellm-1 --tail 20`.

3. **`AgentType.PLAN` parallel sub-agents** (Phase 4A — lower priority):
   V1 supports spawning a planner + N parallel sub-conversations. Not yet wired.

4. **Self-validation pipeline** — agent runs but doesn't execute the 4-stage build/test/smoke pipeline automatically after implementation.

### Known blockers

- **Hermes litellm crash loop**: Groq daily rate limit (1000 RPD) exhaustion causes LiteLLM health check failure → restart loop. This is a Hermes infra issue, not a Daedalus bug. Check `docker ps | grep litellm` — if restarting, wait for Groq RPD to reset (midnight UTC) or switch LLM provider.
- **Dify not configured**: Plan generation (`plan_mode.py`) and context injection (`portfolio_context.py`) query Dify KB. If Dify is unreachable, both fall back to static defaults. Full Dify KB seeding (Phase 4B) is pending.
- **Self-validation pipeline**: Not yet wired — agent runs but doesn't execute the 4-stage build/test/smoke pipeline automatically.

### Critical file locations

| File | What it does |
|---|---|
| `backend/app/runner/job_runner.py` | `OpenHandsV1Runner` — the core agent loop |
| `backend/app/runner/orchestrator.py` | Job queue, concurrency, status transitions |
| `backend/app/runner/plan_mode.py` | Plan generation via Dify (falls back to Hermes) |
| `backend/app/runner/portfolio_context.py` | System context assembly (Dify KB + CLAUDE.md + docker ps) |
| `backend/app/runner/cost_guard.py` | Per-job $25 kill + $50/day cap |
| `backend/openhands-data/settings.json` | OH agent LLM config — `base_url` MUST be `host.docker.internal:8200/v1` |
| `docker-compose.yml` | OH_SANDBOX_KIND + OH_SANDBOX_HOST_PORT + OH_SANDBOX_STARTUP_GRACE_SECONDS |
| `shared/init.sql` | jobs, daily_budget_tracking, job_plans tables |

### How to verify services are up
```bash
cd ~/projects/daedalus
make ps           # all containers green
curl localhost:8300/health   # {"status":"healthy"}
docker logs hermes-litellm-1 --tail 20   # check for crash loops
```

---

---

## OPEN QUESTIONS — Resolve Before Phase 1 Code

- [x] **VPS**: Hetzner CX41 ($18/mo, 4 vCPU / 16 GB shared) ✅
- [x] **Domain**: daedalus.build ✅
- [ ] **GitHub App name confirmed?** "Daedalus" — register at github.com/settings/apps

---

## Prerequisites

- [ ] Provision VPS + Docker installed
- [ ] Domain + TLS configured (Let's Encrypt) — required for GitHub App OAuth callback
- [ ] GitHub App registered: permissions: contents+write, pull_requests+write, metadata+read
- [ ] Add `sk-hermes-daedalus` key to `~/projects/hermes/app/keys.py` ($200 daily budget ceiling)
- [ ] `~/projects/daedalus/` repo initialized

---

## Phase 1 — Agent Loop + Dashboard (2–3 weeks)

### Infrastructure
- [ ] `docker-compose.yml` — backend (8300), frontend (3300), postgres, redis; all `${VAR:-default}`
- [ ] `.env.example` — all vars documented
- [ ] `backend/Dockerfile`
- [ ] `frontend/Dockerfile`
- [ ] `shared/init.sql` — jobs, daily_budget_tracking, job_plans tables
- [ ] `Makefile` — `make up`, `make down`, `make logs`, `make ps`

### Backend — Control Plane
- [ ] `backend/app/main.py` — FastAPI lifespan, routers, CORS
- [ ] `backend/app/config.py` — DATABASE_URL, REDIS_URL, HERMES_URL, HERMES_VIRTUAL_KEY, GITHUB_APP_ID, GITHUB_PRIVATE_KEY_PATH, GITHUB_WEBHOOK_SECRET, OPENHANDS_WORKSPACE_DIR
- [ ] `backend/app/models/job.py` — Job dataclass with Plan Mode status states
- [ ] `backend/app/storage/postgres.py` — asyncpg pool
- [ ] `backend/app/storage/redis_store.py` — log ring buffer per job
- [ ] `backend/app/api/jobs.py` — POST /jobs, GET /jobs, GET /jobs/{id}, DELETE /jobs/{id}, POST /jobs/{id}/approve, POST /jobs/{id}/reject
- [ ] `backend/app/api/plan.py` — GET /jobs/{id}/plan
- [ ] `backend/app/api/logs.py` — GET /jobs/{id}/logs (SSE)
- [ ] `backend/app/api/health.py` — GET /health → {"status":"healthy"}
- [ ] `backend/app/api/github.py` — POST /webhooks/github

### Backend — Agent Runner
- [ ] `backend/app/runner/job_runner.py` — `JobRunner` Protocol + `OpenHandsRunner`: starts `openhands.agent_server`, WebSocket event stream → Redis log buffer
- [ ] `backend/app/runner/plan_mode.py` — generate task plan via Hermes before execution; return for operator approval
- [ ] `backend/app/runner/orchestrator.py` — pull approved jobs from queue, asyncio semaphore for concurrency
- [ ] `backend/app/runner/cost_guard.py` — per-job $25 hard kill; daily $50 cap enforcement
- [ ] `backend/app/runner/portfolio_context.py` — load SERVICES.md + REFERENCE.md as agent system prompt
- [ ] `backend/app/runner/memory.py` — search Mem0 before job; add to Mem0 after PASSED job

### MCP Server (Phase 1.5)
- [ ] `backend/app/mcp/server.py` — Streamable HTTP MCP server: `submit_task`, `get_task_status`, `cancel_task`, `list_jobs`
- [ ] Mount at `/mcp` — Cline / Continue / Kilo Code / Claude Code can trigger jobs from any editor

### GitHub Integration
- [ ] `backend/app/github/app_auth.py` — JWT from App private key (RS256), exchange for installation token
- [ ] `backend/app/github/repo.py` — clone, create_branch (daedalus/job-{id}), stage_all, commit, push, open_pr, merge_pr

### Self-Validation Pipeline (inside job container, every job)
- [ ] Stage 1: `docker build` — agent patches Dockerfile on failure (max 3 retries)
- [ ] Stage 2: `docker compose up -d` → all containers healthy + /health 200 within 60s
- [ ] Stage 3: auto-detect + run test suite (pytest / npm test / go test ./...)
- [ ] Stage 4: HTTP smoke tests — call all endpoints from README / openapi.json, assert 200
- [ ] Stage 5: write structured test report to job log; status → validating → passed or failed
- [ ] On PASSED: commit → push → open PR → auto-merge
- [ ] On FAILED: log failure reason, mark failed, do NOT push

### Frontend
- [ ] `frontend/src/app/page.tsx` — job submission: repo URL, brief textarea, model selector, submit
- [ ] `frontend/src/app/jobs/page.tsx` — jobs list: status badge, repo, brief, cost, time, detail link
- [ ] `frontend/src/app/jobs/[id]/page.tsx` — Plan view → approve gate → Pipeline DAG → live logs → cost graph → PR link
- [ ] `frontend/src/components/PlanApproval.tsx` — full-width Plan Mode gate: breakdown table, file list, cost estimate, Approve/Edit/Reject
- [ ] `frontend/src/components/LogStream.tsx` — SSE consumer, auto-scroll, ANSI decode, search/filter
- [ ] `frontend/src/components/CostMeter.tsx` — live $X.XX / $25 bar (green, red >$20)
- [ ] `frontend/src/components/JobPipeline.tsx` — DAG: clone → plan → [gate] → implement → build → test → validate → PR → merge
- [ ] `frontend/src/components/AgentCard.tsx` — status card: pulsing dot, current task, last output
- [ ] GradifyHub design system: Inter, `bg-background`, brand-green, `rounded-xl`, `shadow-sm`
- [ ] Loading skeleton + error + empty states on every async component

### Hermes Extension
- [ ] Add `sk-hermes-daedalus` to `~/projects/hermes/app/keys.py` — $200 daily budget

---

## Phase 1 Definition of Done

- [ ] Submit any `~/projects/` project → Daedalus clones, shows Plan, implements on approval, builds, tests, merges PR
- [ ] Plan Mode: operator sees task breakdown + cost estimate before execution
- [ ] Dashboard streams live logs; cost + status visible at all times
- [ ] $25/job hard kill enforced
- [ ] $50/day global cap enforced (new jobs rejected with message)
- [ ] Hermes session memory: remembers conventions per project across jobs
- [ ] All services healthy on VPS (`make ps` all green)

---

## Phase 2 — Web Code Editor (2 weeks after Phase 1)

- [ ] Monaco editor in job detail page
- [ ] File browser sidebar (tree, click to open)
- [ ] WebSocket live diff: agent writes file → browser shows change
- [ ] Inline comment from browser → agent loop continuation

---

## Phase 3 — Browser + Terminal + Computer-Use (4 weeks after Phase 2)

- [ ] noVNC panel (headless Chromium in container, streamed to iframe)
- [ ] xterm.js terminal (WebSocket → exec into container)
- [ ] Screenshot capture: agent calls take_screenshot() → image to Hermes vision
- [ ] Playwright automation: agent drives browser via tool calls

---

## Phase 4 — Verdent Parity (gap-closing roadmap)

> Gaps identified by comparing Daedalus vs Verdent AI (https://verdent.ai).
> LLM choice NOT a gap — Daedalus uses any LLM via Hermes (Verdent locks to Claude Opus).

### 4A — OpenHands V1 + Parallel Sub-agents (Priority 1)
**Gap:** Single OpenHands 0.38 agent → Verdent runs parallel agents on isolated git worktrees

#### Pre-flight verification (do before writing any code)
- [x] **Verify V1 self-hosted API** — confirmed `/api/v1/app-conversations` exists; `AgentType` enum = `["default","plan"]`; all fields verified via `/openapi.json`
- [ ] **Verify Hermes model routing** — confirm `openai/hermes/agents` with custom `base_url` still routes correctly in V1 (or rename to `litellm_proxy/hermes/agents`)

#### App profile detection (required before context injection)
> Daedalus must work on ANY project — not just Keycloak+Kong-backed services.
> Before injecting context, detect what infrastructure the target repo actually uses.
> Never assume Keycloak, Kong, or any shared service is present.

- [x] **`backend/app/runner/app_profile.py`** — `detect_app_profile(repo_url, github_token)` shallow-clones repo, returns `AppProfile` dataclass. Detects language, framework, keycloak/kong/hermes/postgres/redis, external networks, classifies type. `pyyaml==6.0.2` added to requirements.txt.

#### Context injection via Dify KB (required before V1 ships)
> Context is assembled from Dify KB + app profile — only inject what the target repo actually uses.
> Static fallback string used only if Dify is unreachable (circuit breaker).

- [ ] **Dify KB: seed universal rules** — rules that apply to ALL apps regardless of stack:
  - No `host.docker.internal` — use Docker service names
  - All env vars must have `${VAR:-default}` in `docker-compose.yml`
  - Health checks required on all services (`GET /health`)
  - All DB access parameterized — no string interpolation
  - No AI signatures, no Co-Authored-By
- [ ] **Dify KB: seed conditional rules** — tagged by profile (only injected when `app_profile` matches):
  - `uses_keycloak=true`: JWT validation rules, Keycloak realm config, token exchange patterns
  - `uses_kong=true`: Kong service + route registration, plugin config, X-User-ID header forwarding
  - `uses_hermes=true`: virtual key format (`sk-hermes-dev`), `base_url` = `http://hermes:8200/v1`
  - `platform-service`: shared network names, inter-service URL patterns
- [x] **`backend/app/runner/portfolio_context.py`** — rewritten as `get_system_context(repo_url, app_profile)`. Queries Dify KB with profile-derived tags; fetches CLAUDE.md from GitHub API; appends filtered `docker ps`; omits docker ps for standalone apps; falls back to universal rules if Dify unreachable.
- [x] **Inject into V1 request** — `orchestrator.py` calls `get_system_context()` and passes result as `system_message_suffix` in `OpenHandsV1Runner.run()`
- [x] **Static fallback** — `_FALLBACK_RULES` constant returned when Dify unreachable; Dify-down path skips KB query but still renders CLAUDE.md + docker ps

#### V1 runner rewrite
- [x] **Upgrade `docker-compose.yml`** — swapped to `docker.openhands.dev/openhands/openhands:1.7`; `OPENHANDS_RUNTIME_CONTAINER_IMAGE=ghcr.io/openhands/agent-server:1.19.1-python`
- [x] **Rewrite `OpenHandsRunner`** → `OpenHandsV1Runner` — Socket.IO removed; two-phase REST loop: `stream-start` → poll `start-tasks` until `READY` → poll `conversation/{id}/events/search` until terminal
- [x] **Wire GitHub token via secrets field** — `secrets: {"GITHUB_TOKEN": token}` in start request; credential block removed from task prompt
- [x] **Configure LLM via settings.json** — `backend/openhands-data/settings.json` with `base_url: http://host.docker.internal:8200/v1` (NOT `hermes:8200` — agent-server containers are on default bridge, can't resolve Docker DNS); persisted to `daedalus-openhands-data` volume
- [x] **OH_SANDBOX_KIND required** — `OH_SANDBOX_KIND=DockerSandboxServiceInjector` added to docker-compose.yml; without it, `DiscriminatedUnionEnvParser` silently ignores ALL `OH_SANDBOX_*` vars → wrong MCP port → `McpError: Session terminated` → 500 on stream-start
- [x] **OH_SANDBOX_STARTUP_GRACE_SECONDS=120** — default 15s too short for agent-server startup
- [x] **End-to-end verified** — job queued → planning → awaiting_approval → running → agent-server spawned → MCP at :3301 confirmed in logs → agent runs bash commands and clones repo
- [ ] **Add `AgentType.PLAN` path** — opt-in per job: spawns planner + N sub-agents; monitor `sub_conversation_ids`
- [x] **Orchestrator stale-job recovery** — `reset_stale_jobs()` in `postgres.py` + `_recover_stale_jobs()` in `orchestrator.py`; called at startup, resets `running`/`planning` → `queued`

### 4B — Plan Mode via Dify Workflow (Priority 2)
**Gap:** Daedalus runs immediately → Verdent shows plan, user approves before any code runs

> Plan generation runs as a **Dify workflow** (not a raw Hermes call): brief → structured task breakdown with cost estimate.
> Dify gives us: retries, caching, rate limiting, and a visual workflow editor — no custom LLM chain to maintain.
> Note: Plan Mode is already in the Phase 1 checklist but was NOT implemented. This tracks it as a gap.

#### Dify workflow
- [ ] Create Dify workflow: input = `{repo_url, brief, repo_context, app_profile}` → output = `{tasks: [{title, files_affected, estimated_tokens}], total_cost_estimate, warnings}`
  - `app_profile` shapes the plan: standalone app gets no Keycloak/Kong tasks; platform-service gets network wiring tasks
  - workflow must NOT assume any shared infrastructure — only what `app_profile` declares
- [x] `backend/app/runner/plan_mode.py` — calls Dify workflow API; falls back to default plan if unconfigured/timeout/parse failure; `_fill_defaults` normalises any partial plan before storing
- [x] DB: `job_plans` table wired — `insert_job_plan()` in `postgres.py`, called from `orchestrator._plan_phase` after every plan

#### Brief clarification (Dify agent, runs BEFORE plan)
- [ ] Create Dify agent: reads brief + repo context + `app_profile` → asks up to 3 clarifying questions if brief is ambiguous
  - For standalone apps: ask about auth strategy (none / JWT / session / API key) if not clear from brief
  - For platform-services: ask which shared services to integrate (Hermes? Kong? Keycloak?)
- [x] `POST /jobs/{id}/clarify` endpoint — stores Q&A + `clarified: true` in plan_json, re-queues job; orchestrator skips clarification on second pass
- [x] Frontend: `ClarifyGate.tsx` — textarea per question, Submit/Skip; shown in job detail when `status === "awaiting_clarification"`

#### Approval gate
- [x] `POST /jobs/{id}/approve` endpoint — implemented in `api/jobs.py`; sets status `running`, re-enqueues
- [x] Frontend `PlanApproval.tsx` — shows tasks breakdown, aggregated files list, cost, warnings; Approve/Reject buttons
- [x] Job detail page: `ClarifyGate` → `PlanApproval` shown in sequence by status; `awaiting_clarification` status badge added

### 4C — User Interruption / Key Decisions (Priority 3)
**Gap:** Daedalus fires and waits → Verdent pauses agent for key decisions, user replies

- [ ] Agent sends `message` event when it needs a decision → mark job `awaiting_input`, push notification
- [ ] `POST /jobs/{id}/reply` endpoint — send user message back to running conversation
- [ ] Frontend shows input box + notification badge when job is `awaiting_input`
- [ ] Use V1 `AppSendMessageRequest` (`POST /api/v1/app-conversations/{id}/messages`) for replies

### 4D — Submission Channels (Priority 4)
**Gap:** Web UI only → Verdent supports Desktop app, VS Code, Slack, Telegram

- [ ] **MCP server** (already in Phase 1.5 spec) — `submit_task`, `get_task_status`; enables Claude Code / Cline / VS Code Copilot integration
- [ ] **Slack bot** — `/daedalus <repo> <brief>` slash command; posts status updates to thread
- [ ] **Telegram bot** — same as Slack; useful for mobile

### 4E — Project Memory + Post-job Summary via Dify (Priority 5)
**Gap:** No memory → Verdent remembers preferences + full project context across jobs

> All four Dify integration points live here or in 4A/4B:
> | Component | Dify mechanism |
> |---|---|
> | Context injection (4A) | Dify KB — service map + coding conventions |
> | Plan generation (4B) | Dify workflow — brief → task breakdown |
> | Brief clarification (4B) | Dify agent — clarifying questions |
> | Project memory (4E) | Dify KB — per-repo outcomes + preferences |
> | Post-job summary (4E) | Dify workflow — PR diff → human-readable summary |

#### Memory
- [ ] `backend/app/runner/memory.py` — Dify KB client: `search(repo, query)`, `store(repo, outcome)`
- [ ] After PASSED job: write outcome (conventions used, file patterns, test commands that passed) to Dify KB
- [ ] User preference profiles: preferred branch naming, commit style, PR template (stored in Dify KB)

#### Post-job summary (Dify workflow)
- [ ] Create Dify workflow: input = `{pr_diff, job_logs, repo_url}` → output = `{summary: "...", files_changed: [...], tests_added: [...], breaking_changes: [...]}`
- [ ] `backend/app/runner/post_job.py` — call Dify summary workflow after PASSED job; store result in job record
- [ ] Frontend: show human-readable summary card on job detail page (below PR link)
