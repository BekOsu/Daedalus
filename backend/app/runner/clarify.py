import json
import logging

import httpx

from app.config import settings
from app.runner.app_profile import AppProfile
from app.storage.redis_store import append_log

logger = logging.getLogger(__name__)

_DIFY_CHAT_URL = "http://dify-dify-api-1:5001/v1/chat-messages"


async def generate_clarifications(
    job_id: str, repo_url: str, brief: str, app_profile: AppProfile
) -> list[dict]:
    """
    Calls the Dify clarification agent.
    Returns [{"id": str, "question": str}, ...], or [] if not configured or on any error.
    Never raises.
    """
    if not settings.dify_clarify_api_key:
        return []

    payload = {
        "inputs": {
            "repo_url": repo_url,
            "app_type": app_profile.type,
            "language": app_profile.language,
            "uses_keycloak": str(app_profile.uses_keycloak).lower(),
            "uses_kong": str(app_profile.uses_kong).lower(),
            "uses_hermes": str(app_profile.uses_hermes).lower(),
        },
        "query": brief,
        "response_mode": "blocking",
        "user": "daedalus",
        "conversation_id": "",
    }

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                _DIFY_CHAT_URL,
                json=payload,
                headers={
                    "Authorization": f"Bearer {settings.dify_clarify_api_key}",
                    "Content-Type": "application/json",
                },
            )
            r.raise_for_status()
            answer = r.json().get("answer", "")

        questions = json.loads(answer)
        if isinstance(questions, list):
            return [
                q for q in questions
                if isinstance(q, dict) and "id" in q and "question" in q
            ]
        return []
    except Exception as exc:
        await append_log(job_id, f"[clarify] Dify clarification agent failed (skipping): {exc}")
        return []
