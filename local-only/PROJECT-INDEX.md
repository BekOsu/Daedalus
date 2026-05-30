# Daedalus — Project Index (Agent Quick Reference)

> **How to use:** `grep -i "<keyword>" local-only/PROJECT-INDEX.md`
> Then open only the files listed.
> Before changing any config read `tasks/openhands-v1-upgrade/findings.md` — silent failures await.

---

## ⚡ NEXT SESSION — READ THIS FIRST

**Last updated:** 2026-05-30 | **Current phase:** Phase 4B (Plan Mode via Dify workflow)

### What is complete
- All Phase 1 infrastructure running: backend API, frontend, PostgreSQL, Redis, OpenHands V1
- `OpenHandsV1Runner` working end-to-end: stream-start → READY → event polling → terminal detection
- Agent spawns, clones repo, runs bash commands — verified 2026-05-30
- GitHub App auth: installation token acquisition working (`app_auth.py`, `repo.py`)
- App profile detection: `app_profile.py` shallow-clones repo, returns language/framework/services
- Context injection: `portfolio_context.py` queries Dify KB with profile tags, falls back to static rules
- Plan mode: `plan_mode.py` exists, calls Dify workflow, falls back to static plan if Dify unconfigured
- Cost guard: per-job $25 kill + $50/day cap enforced
- All frontend pages and components built (GradifyHub light theme)

### What is next (priority order)
1. **Orchestrator stale-job recovery** (quick win) — on startup reset stuck `running` jobs to `queued` — file: `backend/app/runner/orchestrator.py`
2. **Phase 4B** — wire Dify plan workflow + brief clarification agent + frontend approval gate
3. **Full E2E test** — submit a real job against a real `~/projects/` repo and verify PR is opened
4. **Self-validation pipeline** — agent doesn't yet automatically run docker build → compose → tests → smoke

### Known blockers
- **Hermes litellm crash loop**: Groq daily RPD (1000/day) exhaustion → litellm restart loop. Check with `docker logs hermes-litellm-1 --tail 20`. Wait for midnight UTC reset or switch provider in Hermes config.
- **Dify not configured**: `plan_mode.py` and `portfolio_context.py` fall back to static defaults when Dify unreachable. Dify KB seeding (Phase 4B) is pending.

### Critical config — do not change without reading findings.md
```
OH_SANDBOX_KIND=DockerSandboxServiceInjector   ← REQUIRED in docker-compose.yml
OH_SANDBOX_HOST_PORT=3301                       ← MCP port; must match port mapping
OH_SANDBOX_STARTUP_GRACE_SECONDS=120            ← 15s default causes sandbox timeout
settings.json llm.base_url=host.docker.internal:8200/v1   ← NOT hermes:8200
```

### Start a session
```bash
cd ~/projects/daedalus
make up && make ps
curl localhost:8300/health   # {"status":"healthy"}
docker logs hermes-litellm-1 --tail 5   # check for crash loops
```

---

## RULES

- No git commands — founder runs git manually
- No AI signatures, no Co-Authored-By, no 🤖 anywhere
- All env vars must have `${VAR:-default}` in docker-compose.yml
- Do NOT change `OH_SANDBOX_KIND`, `settings.json base_url`, or V1 event parsing without reading findings.md first
- `shared/init.sql` changes require founder approval
- GitHub token goes in OpenHands `secrets` field — never in task prompt or logs
- Agent runs in Docker container — never on host filesystem

---

## BACKEND — CONTROL PLANE
**keywords:** FastAPI, API, jobs, logs, plan, health, webhook, config, port 8300

| What | File |
|---|---|
| Entry point + lifespan + routers | `backend/app/main.py` |
| All env var config (Pydantic Settings) | `backend/app/config.py` |
| Job dataclass (all status states) | `backend/app/models/job.py` |
| asyncpg pool + DB init | `backend/app/storage/postgres.py` |
| Redis log ring buffer (LPUSH/LRANGE/EXPIRE 24h) | `backend/app/storage/redis_store.py` |
| POST /jobs, GET /jobs, GET /jobs/{id}, DELETE, approve, reject | `backend/app/api/jobs.py` |
| GET /jobs/{id}/plan | `backend/app/api/plan.py` |
| GET /jobs/{id}/logs (SSE) | `backend/app/api/logs.py` |
| GET /health | `backend/app/api/health.py` |
| POST /webhooks/github | `backend/app/api/github.py` |

**Critical facts:**
- Port: 8300
- Job status states: `queued → planning → awaiting_approval → running → validating → passed/failed/merged`
- SSE logs: Redis LPUSH per job, streamed to browser via EventSource

---

## BACKEND — AGENT RUNNER
**keywords:** runner, orchestrator, job_runner, OpenHands, plan, cost, profile, context, memory

| What | File |
|---|---|
| `JobRunner` Protocol + `OpenHandsV1Runner` impl | `backend/app/runner/job_runner.py` |
| Job queue + concurrency (asyncio semaphore) + status transitions | `backend/app/runner/orchestrator.py` |
| Startup stale-job reset (TODO) | `backend/app/runner/startup.py` |
| Plan generation via Dify workflow (falls back to static) | `backend/app/runner/plan_mode.py` |
| Per-job $25 kill + $50/day cap | `backend/app/runner/cost_guard.py` |
| App profile detection (language, framework, keycloak/kong/hermes) | `backend/app/runner/app_profile.py` |
| System context assembly (Dify KB + CLAUDE.md + docker ps) | `backend/app/runner/portfolio_context.py` |
| Mem0/Dify KB search before job + store after PASSED job | `backend/app/runner/memory.py` |

**Critical facts — V1 runner (`job_runner.py`):**
- `POST /api/v1/app-conversations/stream-start` → JSON array response → look for `"status": "READY"` entry
- Extract `conversation_id` from READY entry (key: `app_conversation_id` or `conversation_id` or `id`)
- Poll `GET /api/v1/conversation/{id}/events/search?start_id=<cursor>&limit=50` every 3s
- Terminal: `kind='ConversationStateUpdateEvent'` + `key='execution_status'` + `value='finished'|'error'|'stopped'`
- Error detail: `kind='ConversationErrorEvent'`
- V0 fields (`action`, `observation`, `type`) do NOT appear in V1 — checking them does nothing
- Agent messages: `source='agent'` events with `llm_message.content[].text`

---

## GITHUB INTEGRATION
**keywords:** github, app, token, clone, branch, PR, merge, installation

| What | File |
|---|---|
| JWT from App private key (RS256) → installation token | `backend/app/github/app_auth.py` |
| clone, create_branch, stage, commit, push, open_pr, merge_pr | `backend/app/github/repo.py` |
| GitHub App private key (PEM) | `backend/daedalus-app.pem` |

**Critical facts:**
- Branch naming: `daedalus/job-{job_id}` — never push to main directly
- GitHub token passed as `secrets: {"GITHUB_TOKEN": token}` in stream-start body — never in prompt
- Credentials in `backend/openhands-data/secrets.json` (separate from settings.json)

---

## OPENHANDS CONFIG
**keywords:** openhands, settings, sandbox, MCP, grace, host_port, agent-server, bridge

| What | File |
|---|---|
| Agent LLM config + GitHub PAT + v1_enabled | `backend/openhands-data/settings.json` |
| Docker socket + volume mounts + OH_SANDBOX_* env vars | `docker-compose.yml` (openhands service block) |

**Critical facts (from `tasks/openhands-v1-upgrade/findings.md`):**
- `OH_SANDBOX_KIND=DockerSandboxServiceInjector` — REQUIRED. Without it all OH_SANDBOX_* vars ignored.
- `OH_SANDBOX_HOST_PORT=3301` — MCP URL is `host.docker.internal:{HOST_PORT}/mcp/mcp`
- `OH_SANDBOX_STARTUP_GRACE_SECONDS=120` — default 15s causes agent-server startup timeout
- `settings.json` `llm.base_url` MUST be `http://host.docker.internal:8200/v1` — agent-server containers are on DEFAULT bridge, cannot resolve `hermes:8200`
- To update settings: edit file then restart openhands container (volume auto-syncs)

---

## MCP SERVER
**keywords:** MCP, IDE, Cline, Continue, Claude Code, submit_task, list_jobs

| What | File |
|---|---|
| Streamable HTTP MCP server — submit_task, get_task_status, cancel_task, list_jobs | `backend/app/mcp/server.py` |

Mounted at `/mcp`. Any MCP-compatible IDE (Cline, Continue, Kilo Code, Claude Code) can submit jobs directly from the editor.

---

## FRONTEND
**keywords:** frontend, Next.js, jobs, logs, plan, approval, cost, pipeline, port 3300, GradifyHub

| What | File |
|---|---|
| Job submission form (repo URL, brief, model selector) | `frontend/src/app/page.tsx` |
| Jobs list (status badge, cost, time, link to detail) | `frontend/src/app/jobs/page.tsx` |
| Job detail (Plan → approve gate → Pipeline DAG → live logs → PR link) | `frontend/src/app/jobs/[id]/page.tsx` |
| Root layout + nav | `frontend/src/app/layout.tsx` |
| Plan Mode approval gate (breakdown table, cost estimate, Approve/Edit/Reject) | `frontend/src/components/PlanApproval.tsx` |
| SSE log consumer (auto-scroll, ANSI decode, search) | `frontend/src/components/LogStream.tsx` |
| Live cost bar ($X.XX / $25, green → red >$20) | `frontend/src/components/CostMeter.tsx` |
| Pipeline DAG (clone → plan → gate → implement → build → test → validate → PR → merge) | `frontend/src/components/JobPipeline.tsx` |
| Per-agent status card (pulsing dot, current task, last output) | `frontend/src/components/AgentCard.tsx` |
| API client (fetch wrapper pointing at :8300) | `frontend/src/lib/api.ts` |
| GradifyHub design tokens | `frontend/src/app/globals.css` |

**Critical facts:**
- Port: 3300
- **Light theme (GradifyHub)** — `bg-background`, `text-foreground`, brand-green accents — do NOT revert to dark
- API target: backend at `http://localhost:8300` (or `NEXT_PUBLIC_API_URL` env var)
- Loading skeleton + error + empty states required on every async component

---

## INFRASTRUCTURE
**keywords:** docker, compose, makefile, init.sql, schema, postgres, redis, ports

| What | File |
|---|---|
| All services (backend, frontend, postgres, redis, openhands) | `docker-compose.yml` |
| Database schema (jobs, daily_budget_tracking, job_plans) | `shared/init.sql` |
| `make up`, `make down`, `make logs`, `make ps` | `Makefile` |
| Backend Python deps | `backend/requirements.txt` |
| Backend container | `backend/Dockerfile` |

**Service ports:**
```
8300  backend API        FastAPI + uvicorn
3300  frontend           Next.js 15
5432  postgres           Job storage
6379  redis              Log ring buffer
3301  openhands          OpenHands V1 (maps to internal 3000)
```

**Hermes (external — shared service, not in this docker-compose):**
```
8200  hermes             LiteLLM proxy — all LLM calls route through sk-hermes-daedalus
```

---

## API REFERENCE (backend :8300)
**keywords:** endpoints, REST, API, routes

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check → `{"status":"healthy"}` |
| POST | `/jobs` | Submit job: `{repo_url, brief, llm_provider}` |
| GET | `/jobs` | List all jobs |
| GET | `/jobs/{id}` | Job detail |
| DELETE | `/jobs/{id}` | Cancel job (kills container) |
| GET | `/jobs/{id}/plan` | Structured plan JSON |
| POST | `/jobs/{id}/approve` | Approve plan → triggers execution |
| POST | `/jobs/{id}/reject` | Reject plan → job marked failed |
| GET | `/jobs/{id}/logs` | SSE stream of job logs |
| POST | `/webhooks/github` | GitHub App webhook (installation, push events) |
| GET/POST | `/mcp` | MCP server (IDE tool integration) |

---

## TASK PLANNING
**keywords:** task, plan, checklist, implementation, findings

All planning docs in `local-only/tasks/`:

| Directory | What it contains | Status |
|---|---|---|
| `tasks/coding-platform/` | Main Phase 1–4 checklist, implementation plan, howitworks | Active |
| `tasks/openhands-v1-upgrade/` | Full V1 debugging findings — critical config constraints | Reference — read before changing OH config |
