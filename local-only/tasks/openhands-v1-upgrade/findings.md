# OpenHands V1 Upgrade — Research Findings

**Research date:** 2026-05-30
**Current version:** 1.7 (docker.openhands.dev/openhands/openhands:1.7)
**Agent-server image:** `ghcr.io/openhands/agent-server:1.19.1-python`
**Status:** Working — confirmed end-to-end 2026-05-30

---

## ⚡ NEXT SESSION — KEY FACTS

This document is the authoritative record of all V1 debugging discoveries. The five critical constraints are:

1. **`OH_SANDBOX_KIND=DockerSandboxServiceInjector`** must be set in docker-compose.yml or ALL `OH_SANDBOX_*` vars are silently ignored → wrong MCP port → 500 on stream-start.
2. **Prefix alignment**: with KIND set, use `OH_SANDBOX_HOST_PORT` / `OH_SANDBOX_STARTUP_GRACE_SECONDS` (with `OH_` prefix). Without KIND (legacy path), use `SANDBOX_*` (no prefix). Mutually exclusive.
3. **`settings.json` `llm.base_url`** must be `http://host.docker.internal:8200/v1` — agent-server containers are on DEFAULT bridge, cannot resolve `hermes:8200`.
4. **V1 event format** is `{kind, key, value}` not `{action, observation, type}`. Terminal via `kind='ConversationStateUpdateEvent'` + `key='execution_status'` + `value in ('error','finished','stopped')`.
5. **Startup grace 120s** — default 15s too short for agent-server containers to start.

Quick lookup: see **Error → Root cause map** section below for symptom → fix table.

---

---

## What changes in V1

### API prefix
| 0.38 | V1 |
|---|---|
| `/api/conversations` | `/api/v1/app-conversations/stream-start` |
| `/api/settings` | `/api/v1/settings` |
| `/api/conversations/{id}` | `/api/v1/conversation/{id}` |
| events via Socket.IO | events via REST polling |

### Transport: Socket.IO → stream-start + REST polling
- **0.38**: drive conversation via `socketio.AsyncClient`, listen for `oh_event`
- **V1 stream-start flow**:
  1. `POST /api/v1/app-conversations/stream-start` with full start body → SSE stream of JSON objects
  2. Read stream until `"status": "READY"` object → extract `conversation_id`
  3. On `"status": "ERROR"` → retry (max 3×, 10s delay)
  4. After `READY`: poll `GET /api/v1/conversation/{id}/events/search?start_id=0&limit=50` until terminal state
  5. Terminal states: `finished`, `error`, `stuck`, `waiting_for_confirmation`

### Create conversation request (V1 stream-start body)
```json
{
  "initial_message": {"role": "user", "content": [{"type": "text", "text": "..."}]},
  "llm_model": "openai/hermes/agents",
  "agent_type": "default",
  "selected_repository": "github.com/owner/repo",
  "selected_branch": "main",
  "git_provider": "github",
  "secrets": {"GITHUB_TOKEN": "<token>"}
}
```

### Runtime image
| 0.38 | V1 |
|---|---|
| `ghcr.io/all-hands-ai/runtime:0.38-nikolaik` | `ghcr.io/openhands/agent-server:1.19.1-python` |

Published image exists at `docker.openhands.dev/openhands/openhands:1.7` — no need to build from source.

---

## Critical: Oh-agent-server network isolation

`oh-agent-server-*` containers are spawned via Docker socket by the OpenHands main container. They land on the **default bridge network** — NOT on `daedalus-network` or `hermes-network`. This means:

- They **cannot** resolve Docker service DNS names: `hermes:8200`, `postgres:5432`, etc.
- They **can** reach host services via `host.docker.internal:<host-port>`
- The `extra_hosts: {host.docker.internal: host-gateway}` is set automatically by `DockerSandboxServiceInjector`

**Fix**: All LLM config that agent-server containers read must use `host.docker.internal` not service names.

**File**: `backend/openhands-data/settings.json`
- `llm.base_url` must be `http://host.docker.internal:8200/v1` (not `http://hermes:8200/v1`)
- This file is persisted in volume `daedalus-openhands-data` at `/.openhands/settings.json`

---

## Critical: DiscriminatedUnionEnvParser — OH_SANDBOX_KIND is REQUIRED

OpenHands uses a custom env parser for Pydantic `Union` types. For `AppServerConfig.sandbox: SandboxServiceInjector | None` (which has 3 concrete subclasses: Docker/Process/Remote), the parser requires `OH_SANDBOX_KIND=<ClassName>` to be set explicitly. Otherwise **ALL `OH_SANDBOX_*` env vars are silently ignored**.

Source: `/app/openhands/agent_server/env_parser.py`
```python
def from_env(self, key: str) -> JsonType:
    kind = os.environ.get(f"{key}_KIND", MISSING)
    if kind is MISSING:
        if len(self.parsers) == 1:
            kind = next(iter(self.parsers.keys()))
        else:
            return MISSING  # ← SILENTLY DROPS all OH_SANDBOX_* if KIND not set
```

**Fix**: Always set `OH_SANDBOX_KIND=DockerSandboxServiceInjector` in docker-compose.yml.

The legacy fallback path (lines 307-361 in `config.py`) is only reached when `config.sandbox is None` after `from_env()`. The legacy path reads DIFFERENT env var names (without `OH_` prefix): `SANDBOX_HOST_PORT`, `SANDBOX_STARTUP_GRACE_SECONDS`. With `OH_SANDBOX_KIND` set, the pydantic path is used instead, reading `OH_SANDBOX_HOST_PORT` and `OH_SANDBOX_STARTUP_GRACE_SECONDS`.

---

## Critical: MCP URL depends on sandbox.host_port

`/app/openhands/app_server/app_conversation/live_status_app_conversation_service.py:1034`:
```python
mcp_url = f'{self.web_url}/mcp/mcp'
```

`web_url` is built from `sandbox_service.host_port`. If `OH_SANDBOX_KIND` is NOT set, `host_port` stays at the default `3000` → MCP URL = `http://host.docker.internal:3000/mcp/mcp` → agent-server tries to connect to host port 3000 → nothing there → `McpError: Session terminated` → `POST /api/conversations` returns 500.

With `OH_SANDBOX_KIND` + `OH_SANDBOX_HOST_PORT=3301`, MCP URL becomes `http://host.docker.internal:3301/mcp/mcp` → correct.

**Confirmed in logs**: `Final MCP configuration: {'mcpServers': {'default': {'url': 'http://host.docker.internal:3301/mcp/mcp', ...}}}`

---

## sandbox_spec — No KIND required

`AppServerConfig.sandbox_spec` uses the same discriminated union pattern but has automatic fallback logic in `config_from_env()` (lines 363-369):
```python
if config.sandbox_spec is None:
    if os.getenv('RUNTIME') == 'remote':
        config.sandbox_spec = RemoteSandboxSpecServiceInjector()
    elif os.getenv('RUNTIME') in ('local', 'process'):
        config.sandbox_spec = ProcessSandboxSpecServiceInjector()
    else:
        config.sandbox_spec = DockerSandboxSpecServiceInjector()  # default
```

No `OH_SANDBOX_SPEC_KIND` needed.

---

## Correct docker-compose.yml openhands service block

```yaml
openhands:
  image: docker.openhands.dev/openhands/openhands:1.7
  ports:
    - "3301:3000"
  environment:
    OPENHANDS_RUNTIME_CONTAINER_IMAGE: ${OPENHANDS_RUNTIME_CONTAINER_IMAGE:-ghcr.io/openhands/agent-server:1.19.1-python}
    LLM_MODEL: ${LLM_MODEL:-openai/hermes/agents}
    LLM_BASE_URL: ${LLM_BASE_URL:-http://hermes:8200/v1}   # main container on hermes-network, OK
    LLM_API_KEY: ${LLM_API_KEY:-sk-hermes-daedalus}
    OH_SANDBOX_KIND: ${OH_SANDBOX_KIND:-DockerSandboxServiceInjector}  # REQUIRED — activates pydantic path
    OH_SANDBOX_HOST_PORT: ${OH_SANDBOX_HOST_PORT:-3301}                # MCP + webhook callback port
    OH_SANDBOX_STARTUP_GRACE_SECONDS: ${OH_SANDBOX_STARTUP_GRACE_SECONDS:-120}  # 15s default too short
  volumes:
    - /var/run/docker.sock:/var/run/docker.sock
    - daedalus-openhands-data:/.openhands
  networks:
    - daedalus-network
    - hermes-network
```

---

## Correct settings.json (persisted to volume)

`backend/openhands-data/settings.json` key fields:
```json
{
  "v1_enabled": true,
  "sandbox_grouping_strategy": "NO_GROUPING",
  "agent_settings": {
    "agent": "CodeActAgent",
    "llm": {
      "model": "openai/hermes/agents",
      "api_key": "sk-hermes-daedalus",
      "base_url": "http://host.docker.internal:8200/v1"  // host.docker.internal, NOT hermes
    }
  },
  "secrets_store": {
    "provider_tokens": {
      "github": {"token": "<PAT>"}
    }
  }
}
```

Copy into container after changes:
```bash
docker cp backend/openhands-data/settings.json daedalus-openhands-1:/.openhands/settings.json
```
(Or restart openhands — volume is always mounted.)

---

## Error → Root cause map

| Error | Root cause | Fix |
|---|---|---|
| `AssertionError` on `get_user_settings` | Missing `/.openhands/settings.json` in volume | Create and copy `settings.json` |
| `AssertionError` on `get_provider_handler` | Missing `secrets_store.provider_tokens.github` in settings | Add GitHub PAT to `settings.json` |
| `500 Internal Server Error` on `POST /api/conversations` (stream-start) | `McpError: Session terminated` — agent-server can't reach MCP at port 3000 | Add `OH_SANDBOX_KIND=DockerSandboxServiceInjector` to activate correct host_port |
| LLM calls fail from agent-server | `hermes` DNS unresolvable from default bridge network | Change `settings.json` `base_url` to `http://host.docker.internal:8200/v1` |
| Sandbox startup timeout / ERROR after 15s | Default startup grace too short for agent-server | Set `OH_SANDBOX_STARTUP_GRACE_SECONDS=120` |

---

## Working flow (verified 2026-05-30)

```
POST /jobs/              → status: queued
                         → orchestrator picks up, runs plan_mode.py
POST /jobs/{id}/approve  → status: running
                         → OpenHandsV1Runner calls POST /api/v1/app-conversations/stream-start
                         → OpenHands spawns oh-agent-server-<name> container
                         → agent-server starts, connects to MCP at :3301
                         → skills loaded (43 skills from agent-server)
                         → agent clones repo, runs bash commands, writes code
                         → polls events until terminal state
```

Confirmed in logs: `Final MCP configuration: {'mcpServers': {'default': {'url': 'http://host.docker.internal:3301/mcp/mcp', ...}}}`  
No `McpError: Session terminated`.  
Agent-server receiving `GET /api/bash/...` and `POST /api/bash/start_bash_command` at 200.
