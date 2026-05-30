from typing import Protocol, AsyncIterator, Optional, TYPE_CHECKING
from dataclasses import dataclass
import asyncio
import httpx
import json
from app.config import settings
from app.storage.redis_store import append_log
from app.github.app_auth import get_installation_id, get_installation_token

if TYPE_CHECKING:
    from app.runner.app_profile import AppProfile

@dataclass
class Event:
    type: str  # log, cost, status, done
    data: dict

class JobRunner(Protocol):
    async def run(self, job_id: str, repo_url: str, brief: str, plan: dict) -> AsyncIterator[Event]:
        ...

_LLM_MODEL_MAP = {
    "local": "openai/hermes/agents/local",
    "cloud": "openai/hermes/agents/cloud",
    "auto":  "openai/hermes/agents",
}

_START_TASK_TERMINAL = frozenset({
    "READY", "ERROR",
})

_AGENT_TERMINAL_STATES = frozenset({
    "stopped", "STOPPED", "finished", "FINISHED", "error", "ERROR",
})


class OpenHandsV1Runner:
    """Delegates to OpenHands V1 REST API — no Socket.IO."""

    def __init__(self, openhands_url: str):
        self.openhands_url = openhands_url.rstrip("/")

    async def _stream_start(self, job_id: str, start_body: dict) -> str | None:
        """POST stream-start, parse JSON array response, return conv_id or None on ERROR."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=90, write=10, pool=10)) as client:
                async with client.stream(
                    "POST",
                    f"{self.openhands_url}/api/v1/app-conversations/stream-start",
                    json=start_body,
                ) as resp:
                    if resp.status_code not in (200, 201):
                        body = await resp.aread()
                        await append_log(job_id, f"[runner] stream-start HTTP {resp.status_code}: {body.decode()[:200]}")
                        return None

                    raw_body = await resp.aread()

            entries = json.loads(raw_body.decode("utf-8", errors="replace"))
            if not isinstance(entries, list):
                entries = [entries]

            for task_entry in entries:
                status = task_entry.get("status", "")
                await append_log(job_id, f"[runner] start task: {status}")
                if status == "READY":
                    return (
                        task_entry.get("app_conversation_id")
                        or task_entry.get("conversation_id")
                        or task_entry.get("id")
                    )
                if status == "ERROR":
                    err = task_entry.get("detail") or task_entry.get("error") or "sandbox_error"
                    await append_log(job_id, f"[runner] sandbox ERROR: {err}")
                    return None
        except Exception as e:
            await append_log(job_id, f"[runner] stream-start exception: {e}")
        return None

    @staticmethod
    def _extract_owner_repo(repo_url: str) -> str:
        parts = repo_url.rstrip("/").rstrip(".git").split("/")
        return f"{parts[-2]}/{parts[-1]}"

    async def run(
        self,
        job_id: str,
        repo_url: str,
        brief: str,
        plan: dict,
        llm_provider: str = "auto",
        system_context: str = "",
        app_profile: Optional["AppProfile"] = None,
    ) -> AsyncIterator[Event]:
        # --- GitHub token ---
        github_token: str | None = None
        try:
            owner_repo = self._extract_owner_repo(repo_url)
            owner, repo_name = owner_repo.split("/", 1)
            installation_id = await get_installation_id(owner, repo_name)
            github_token = await get_installation_token(installation_id)
            await append_log(job_id, f"[runner] GitHub App token acquired for {owner_repo}")
        except Exception as e:
            await append_log(job_id, f"[runner] GitHub App token fetch failed: {e} — falling back to PAT")

        push_token: str | None = github_token or settings.github_pat or None

        # --- Build start request ---
        selected_repository = self._extract_owner_repo(repo_url)
        llm_model = _LLM_MODEL_MAP.get(llm_provider, _LLM_MODEL_MAP["auto"])
        await append_log(job_id, f"[runner] LLM provider: {llm_provider} → {llm_model}")

        initial_message = (
            f"Repository: {repo_url}\n\n"
            f"Task: {brief}\n\n"
            f"Plan:\n{json.dumps(plan, indent=2)}\n\n"
            "Execute this task autonomously without asking for confirmation.\n"
            "Create a feature branch, make all the changes described in the plan, "
            "commit, push, and open a pull request. Call the finish tool when done."
        )

        start_body: dict = {
            "initial_message": {"content": [{"type": "text", "text": initial_message}]},
            "llm_model": llm_model,
            "agent_type": "default",
            "selected_repository": selected_repository,
            "git_provider": "github",
        }
        if system_context:
            start_body["system_message_suffix"] = system_context
        if push_token:
            start_body["secrets"] = {"GITHUB_TOKEN": push_token}

        # --- Phase 1: stream-start — retry up to 3x for sandbox startup race ---
        conv_id: str | None = None
        start_deadline = asyncio.get_event_loop().time() + 180

        for attempt in range(3):
            if attempt > 0:
                await asyncio.sleep(10)
                await append_log(job_id, f"[runner] stream-start retry {attempt}/2...")

            conv_id = await self._stream_start(job_id, start_body)
            if conv_id is not None:
                break
            if asyncio.get_event_loop().time() > start_deadline:
                break

        if not conv_id:
            await append_log(job_id, "[runner] stream-start failed after retries")
            yield Event(type="status", data={"status": "failed", "error": "stream-start failed after retries"})
            return

        await append_log(job_id, f"[runner] conversation {conv_id} READY")
        yield Event(type="log", data={"message": f"[runner] conversation {conv_id} ready"})

        # --- Phase 2: event polling loop ---
        cursor = 0
        result: dict = {"status": "failed", "error": "timeout"}
        event_deadline = asyncio.get_event_loop().time() + 1800  # 30-minute timeout

        async with httpx.AsyncClient(timeout=20) as client:
            while True:
                if asyncio.get_event_loop().time() > event_deadline:
                    await append_log(job_id, "[runner] timeout in event polling loop")
                    break

                await asyncio.sleep(3)

                try:
                    er = await client.get(
                        f"{self.openhands_url}/api/v1/conversation/{conv_id}/events/search",
                        params={"start_id": cursor, "limit": 50},
                    )
                    if er.status_code != 200:
                        await append_log(job_id, f"[runner] events/search HTTP {er.status_code}")
                        continue

                    events_data = er.json()
                    # Normalise: may be a list directly or wrapped in {"events": [...]}
                    if isinstance(events_data, list):
                        events = events_data
                    elif isinstance(events_data, dict):
                        events = events_data.get("events") or events_data.get("items") or []
                    else:
                        events = []

                    cursor += len(events)

                    terminal = False
                    for ev in events:
                        kind = ev.get("kind", "")
                        key = ev.get("key", "")
                        value = ev.get("value", "")

                        # V1: ConversationStateUpdateEvent — execution_status field
                        if kind == "ConversationStateUpdateEvent" and key == "execution_status":
                            if value in ("error", "ERROR", "stopped", "STOPPED"):
                                result["status"] = "failed"
                                result["error"] = "agent_error"
                                terminal = True
                                break
                            if value in ("finished", "FINISHED", "completed", "COMPLETED"):
                                result["status"] = "passed"
                                result.pop("error", None)
                                terminal = True
                                break

                        # V1: ConversationErrorEvent
                        if kind == "ConversationErrorEvent":
                            err_detail = ev.get("detail") or ev.get("message") or ev.get("code") or "agent_error"
                            result["status"] = "failed"
                            result["error"] = str(err_detail)[:200]
                            await append_log(job_id, f"[runner] conversation error: {result['error']}")
                            terminal = True
                            break

                        # V1: messages from agent llm_message or tool_call
                        source = ev.get("source", "")
                        if source == "agent":
                            msg = ev.get("llm_message") or {}
                            if isinstance(msg, dict):
                                parts = msg.get("content") or []
                                for part in (parts if isinstance(parts, list) else [parts]):
                                    text = (part.get("text") or "") if isinstance(part, dict) else str(part)
                                    if text:
                                        await append_log(job_id, str(text)[:400])

                        # Legacy V0 event fields (fallback)
                        etype = ev.get("action") or ev.get("observation") or ev.get("type") or ""
                        if etype in ("AgentFinishAction", "finish"):
                            result["status"] = "passed"
                            result.pop("error", None)
                            terminal = True
                            break
                        if etype == "error":
                            content = (ev.get("args") or {}).get("content") or ev.get("message") or ""
                            result["status"] = "failed"
                            result["error"] = str(content)[:200] or "agent_error"
                            terminal = True
                            break
                        agent_state = (
                            (ev.get("extras") or {}).get("agent_state")
                            or (ev.get("args") or {}).get("agent_state")
                            or ""
                        )
                        if agent_state in _AGENT_TERMINAL_STATES:
                            if agent_state in ("error", "ERROR"):
                                result["status"] = "failed"
                                result["error"] = "agent_error"
                            else:
                                result["status"] = "passed"
                                result.pop("error", None)
                            terminal = True
                            break

                    if terminal:
                        break

                except Exception as e:
                    await append_log(job_id, f"[runner] event poll error: {e}")
                    continue

        await append_log(job_id, f"[runner] finished: {result['status']}")
        yield Event(type="log", data={"message": f"[runner] finished: {result['status']}"})
        if "error" in result:
            yield Event(type="status", data={"status": result["status"], "error": result["error"]})
        else:
            yield Event(type="status", data={"status": result["status"]})


# kept for rollback only — do not use
class OpenHandsLegacyRunner:
    """Delegates to OpenHands 0.38 via REST (create) + Socket.IO (drive)."""

    def __init__(self, openhands_url: str):
        self.openhands_url = openhands_url

    def _settings_payload(self, llm_provider: str, github_token: str | None = None) -> dict:
        payload: dict = {
            "llm_model": _LLM_MODEL_MAP.get(llm_provider, _LLM_MODEL_MAP["auto"]),
            "llm_api_key": settings.hermes_virtual_key,
            "llm_base_url": f"{settings.hermes_url}/v1",
            "sandbox_runtime_container_image": "ghcr.io/all-hands-ai/runtime:0.38-nikolaik",
            "confirmation_mode": False,
        }
        if github_token:
            payload["secrets_store"] = {
                "provider_tokens": {"github": {"token": github_token, "user_id": None}}
            }
        return payload

    async def run(self, *args, **kwargs) -> AsyncIterator[Event]:  # type: ignore[override]
        raise NotImplementedError("OpenHandsLegacyRunner is rollback-only; socketio dep removed")
        yield  # makes this an async generator for type compatibility
