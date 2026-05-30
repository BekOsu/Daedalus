# Daedalus — How It Works

## ⚡ STATUS — 2026-05-30

**What is live vs planned in this doc:**

| Stage | Status |
|---|---|
| Submit → queue job | ✅ Live |
| Clarify (Dify agent Q&A) | 🔲 Planned (Phase 4B) — Dify agent not yet created |
| Plan (Dify workflow) | ⚠️ Partial — `plan_mode.py` exists, calls Dify (not configured yet); falls back to static plan |
| Approve gate | ✅ Live — `POST /jobs/{id}/approve` endpoint works; frontend `PlanApproval.tsx` built |
| Execute (OpenHands V1 runner) | ✅ Live — V1 runner working end-to-end as of 2026-05-30 |
| Validate (self-validation pipeline) | 🔲 Planned — agent doesn't run the 4-stage pipeline automatically yet |
| Merge (GitHub App PR) | ✅ Live — GitHub App auth + repo.py built |
| Post-job summary (Dify workflow) | 🔲 Planned (Phase 4E) |
| AppProfile detection | ✅ Live — `app_profile.py` shallow-clones + detects language/framework/services |
| Dify KB context injection | ⚠️ Partial — `portfolio_context.py` queries Dify; falls back to `_FALLBACK_RULES` if unreachable |
| AgentType.PLAN parallel sub-agents | 🔲 Planned (Phase 4A remaining) |

**Critical constraints active in the live system:**
- `oh-agent-server-*` containers are on DEFAULT bridge — cannot use Docker DNS names
- `settings.json` `llm.base_url` = `http://host.docker.internal:8200/v1` (NOT `hermes:8200`)
- `OH_SANDBOX_KIND=DockerSandboxServiceInjector` must be set or all `OH_SANDBOX_*` vars are ignored
- V1 event format uses `{kind, key, value}` — not `{action, observation, type}` (V0)

---

## The Core Loop

A job goes through seven stages:

```
Submit → Clarify → Plan → [Approve] → Execute → Validate → Merge
```

1. **Submit** — operator POSTs a job: GitHub repo URL + natural language brief. Job enters `queued` state.
2. **Clarify** — a Dify agent reads the brief + detected app profile and asks up to 3 clarifying questions if the brief is ambiguous. Operator can answer or skip. Brief is enriched with answers before planning.
3. **Plan** — a Dify workflow decomposes the enriched brief into a structured task plan (files to change, test strategy, estimated cost). Plan is shaped by the app profile — standalone apps never get Keycloak/Kong tasks. Dashboard shows this plan; operator can approve, edit, or reject. Job enters `planning` state.
4. **[Approve gate]** — operator sees breakdown table + file list + cost estimate. Approve/Edit/Reject. Nothing executes until approved.
5. **Execute** — on approval, the runner spawns an OpenHands V1 agent in a Docker sandbox. Context (service map, coding conventions, CLAUDE.md) retrieved from Dify KB and injected as `system_message_suffix` — only rules relevant to this app's profile. Agent writes code, runs shell commands, streams every action to Redis log buffer. Job is `running`. Parallel sub-agents spin up for multi-task jobs (`AgentType.PLAN`).
6. **Validate** — when agent signals completion, self-validation pipeline runs: `docker build` → `compose up + health poll` → test suite (pytest/npm/go test) → HTTP smoke tests. Structured test report written to job log. Job is `validating` → `passed` or `failed`.
7. **Merge** — on PASSED only: commit to `daedalus/job-{id}` branch → push → open PR via GitHub App → auto-merge → Dify post-job summary workflow generates human-readable summary (files changed, tests added, breaking changes). On FAILED: failure reason logged, no push, no PR.

---

## Component Map

```
Browser
  │
  ▼
Frontend :3300  (Next.js 15)
  │  - Job submission form (repo URL + brief)
  │  - Clarification gate: Dify agent Q&A before plan
  │  - Jobs list + status badges
  │  - Job detail: Clarify → Plan → Approve gate → Pipeline DAG → Live logs → PR link → Summary
  │
  ▼
Backend API :8300  (FastAPI)
  │  - POST /jobs → creates job, runs app profile detection, kicks clarification
  │  - POST /jobs/{id}/clarify → stores Q&A answers, triggers plan
  │  - GET /jobs/{id}/plan → returns structured plan for operator approval
  │  - POST /jobs/{id}/approve → triggers execution
  │  - POST /jobs/{id}/reply → send message to running agent (awaiting_input state)
  │  - GET /jobs/{id}/logs → SSE stream from Redis log buffer
  │
  ├── PostgreSQL — jobs, daily_budget, job_plans tables
  ├── Redis — log ring buffer per job (LPUSH / LRANGE / EXPIRE 24h)
  │
  ▼
AppProfileDetector
  │  - Reads repo: docker-compose.yml, CLAUDE.md, package.json, go.mod, pyproject.toml
  │  - Returns: {type, uses_keycloak, uses_kong, uses_hermes, language, framework, networks}
  │  - Used by: context injection (what rules to include), plan workflow (what tasks to add),
  │             clarification agent (what questions to ask)
  │
  ▼
Dify (http://dify:80)
  │
  ├── KB: Universal rules — applies to ALL apps
  │        (no host.docker.internal, parameterized queries, health checks, ${VAR:-default})
  │
  ├── KB: Conditional rules — injected only when app_profile matches
  │        (Keycloak rules if uses_keycloak, Kong rules if uses_kong, Hermes rules if uses_hermes)
  │
  ├── KB: Project memory — per-repo outcomes from past PASSED jobs
  │        (conventions used, file patterns, test commands, preferences)
  │
  ├── Workflow: Brief clarification — brief + app_profile → clarifying questions (up to 3)
  │
  ├── Workflow: Plan generation — enriched brief + app_profile + context → structured task breakdown
  │
  └── Workflow: Post-job summary — PR diff + job logs → human-readable summary
  │
  ▼
PortfolioContext
  │  - get_system_context(repo_url, app_profile)
  │  - Queries Dify KB with profile tags — only relevant rules retrieved
  │  - Appends target repo's CLAUDE.md (fetched from GitHub API)
  │  - Appends live docker ps state (filtered to relevant services)
  │  - Static fallback if Dify unreachable: universal rules only
  │
  ▼
JobRunner (OpenHandsV1Runner)
  │  - POST /api/v1/app-conversations/stream-start
  │      body: {initial_message, system_message_suffix, llm_model, agent_type: "default",
  │             selected_repository: "owner/repo", git_provider: "github",
  │             secrets: {GITHUB_TOKEN}}
  │  - stream-start reads SSE stream of JSON objects until "READY" → extract conversation_id
  │    (states: WORKING → WAITING_FOR_SANDBOX → PREPARING_REPOSITORY → RUNNING_SETUP_SCRIPT
  │             → SETTING_UP_GIT_HOOKS → SETTING_UP_SKILLS → STARTING_CONVERSATION → READY)
  │  - Poll GET /api/v1/conversation/{id}/events/search until terminal state
  │    V1 event format: {id, timestamp, source, key, value, kind}
  │    Terminal: kind='ConversationStateUpdateEvent', key='execution_status',
  │              value in ('error','finished','stopped')
  │    Error detail: kind='ConversationErrorEvent', code=..., detail=...
  │  - oh-agent-server-* containers are on DEFAULT bridge network (not daedalus-network)
  │    → they use host.docker.internal:8200 for Hermes (NOT hermes:8200)
  │    → LLM config comes from /.openhands/settings.json (not docker-compose LLM_BASE_URL)
  │  - MCP URL: http://host.docker.internal:{OH_SANDBOX_HOST_PORT}/mcp/mcp
  │    → requires OH_SANDBOX_KIND=DockerSandboxServiceInjector in docker-compose.yml
  │    → without this, DiscriminatedUnionEnvParser silently ignores OH_SANDBOX_HOST_PORT
  │
  ├── CostGuard — accumulates per-job cost; kills loop if >$25
  │              — checks daily total; rejects new jobs if >$50
  │
  └── Hermes :8200 — all LLM calls route through sk-hermes-daedalus
                   — $200 safety ceiling; virtual key budget enforced
  │  NOTE: agent-server containers use host.docker.internal:8200, not hermes:8200
  │
  ▼
SelfValidation Pipeline
  │  - docker build (agent patches Dockerfile on failure, max 3 retries)
  │  - docker compose up -d → health poll /health × 60s
  │  - test suite (auto-detect: pytest / npm test / go test ./...)
  │  - HTTP smoke tests (call endpoints from README / openapi.json)
  │  - writes structured JSON report to job log
  │
  ▼
GitHub App
  │  - Branch: daedalus/job-{job_id}
  │  - PASSED: commit → push → open PR → auto-merge → trigger Dify summary workflow
  │  - FAILED: log failure reason, no push, no PR
```

---

## App Profile — The Key Abstraction

Daedalus is not just for Thales-style platform services. It must work on:
- A standalone FastAPI microservice with no auth
- A Next.js side project with its own auth
- A Go CLI tool with no Docker at all
- A Thales service that joins `hermes-network` and uses Keycloak JWT

`app_profile.py` detects what the target repo actually uses by reading its files — it never assumes. Everything downstream (context, plan, clarification) is conditional on this profile.

| Profile field | Detected from | Effect |
|---|---|---|
| `type: standalone` | no external networks in docker-compose | No platform networking rules injected |
| `uses_keycloak: true` | `keycloak` in docker-compose / CLAUDE.md | Keycloak JWT + realm rules injected |
| `uses_kong: true` | `kong` in networks / services | Kong route registration rules injected |
| `uses_hermes: true` | `hermes` in networks / env vars | Hermes virtual key + base_url rules injected |
| `language: python` | pyproject.toml / requirements.txt | pytest auto-selected in validation |
| `framework: fastapi` | `fastapi` in requirements | FastAPI health check pattern used |

---

## Key Design Decisions

**Why Dify for plan generation, clarification, and memory?**
Dify gives us workflow orchestration, retries, caching, rate limiting, and a visual editor — all for free on self-hosted. Writing a raw LLM chain for plan generation would mean maintaining prompt versioning, retry logic, and output parsing ourselves. Dify handles all of that. The KB feature replaces building pgvector + chunking from scratch.

**Why app_profile detection before everything else?**
Daedalus started as a Thales-specific tool and baked in assumptions about Keycloak and Kong. Every non-Thales project would get broken context. The profile detection gate ensures agents only see rules relevant to their stack — a plain FastAPI app never gets told to register a Kong route it doesn't need.

**Why OpenHands V1 (not 0.38)?**
V1 switches from Socket.IO to REST polling (simpler, no stateful connection to manage) and adds `AgentType.PLAN` which spawns parallel sub-conversations. A large task that would take 40min sequentially can run as 4 parallel agents in ~10min. V1 also accepts `system_message_suffix` directly in the start request — the cleanest injection point for portfolio context.

**Why Plan Mode before execution?**
Before any LLM tokens are spent on execution, the operator sees: what files will change, what tests will run, estimated cost bracket. Prevents the "agent ran for 20 min and built the wrong thing" failure mode.

**Why $25/job + $50/day?**
Claude Sonnet burns ~$3–15/job for typical tasks. $25 hard kill stops runaway jobs. $50/day = 3–15 jobs/day max. New job submissions that would breach the daily cap are rejected immediately with a clear message.

**Why GitHub App (not user OAuth token)?**
App credentials don't expire. One installation covers all repos. Permissions are fine-grained: contents+write, pull_requests+write, metadata+read. Works even when the operator's browser is closed.

**Why self-host on VPS?**
Predictable flat cost. Data sovereignty. No per-ACU surprise billing. Full operator control over the agent sandbox. The $50/day cap is enforced in our code, not a cloud vendor's billing system.

---

## Security Boundaries

- Agent runs in a Docker container — never on host
- Container has no access to VPS host filesystem except the cloned repo directory
- GitHub App has minimum required permissions — no org-wide admin
- All LLM calls go through Hermes (never raw provider keys in Daedalus config)
- Jobs can be cancelled mid-run (DELETE /jobs/{id}) — kills the container
- GITHUB_TOKEN passed as OpenHands `secrets` field — never written to task prompt or logs

---

## Phase Roadmap

| Phase | What it adds | Status |
|---|---|---|
| 1 | Agent loop + Plan Mode + dashboard + GitHub App + self-validation | In progress |
| 4A | OpenHands V1 + parallel sub-agents + context injection via Dify KB | **V1 working** (2026-05-30) |
| 4B | Plan Mode via Dify workflow + brief clarification agent + approval gate | Next |
| 4C | User interruption — agent pauses for key decisions, operator replies | Queued |
| 4D | Submission channels — MCP server, Slack bot, Telegram bot | Queued |
| 4E | Project memory (Dify KB) + post-job summary workflow | Queued |
| 2 | Monaco web editor + file browser + WebSocket live diff | Future |
| 3 | noVNC browser panel + xterm.js terminal + Playwright computer-use | Future |
