import json
import logging

import httpx

from app.config import settings
from app.runner.app_profile import AppProfile
from app.storage.redis_store import append_log

logger = logging.getLogger(__name__)

_DIFY_URL = "http://dify-dify-api-1:5001/v1/workflows/run"

_REQUIRED_KEYS = {"tasks", "total_cost_estimate", "warnings"}


def _default_plan(brief: str, warnings: list[str] | None = None) -> dict:
    return {
        "tasks": [{"title": brief, "files_affected": [], "estimated_tokens": 5000}],
        "total_cost_estimate": 0.05,
        "warnings": warnings or ["Plan workflow not configured — using default plan"],
    }


def _fill_defaults(plan: dict, brief: str) -> dict:
    if "tasks" not in plan or not isinstance(plan["tasks"], list):
        plan["tasks"] = [{"title": brief, "files_affected": [], "estimated_tokens": 5000}]
    else:
        for task in plan["tasks"]:
            if "title" not in task:
                task["title"] = brief
            if "files_affected" not in task:
                task["files_affected"] = []
            if "estimated_tokens" not in task:
                task["estimated_tokens"] = 5000
    if "total_cost_estimate" not in plan:
        plan["total_cost_estimate"] = 0.05
    if "warnings" not in plan or not isinstance(plan["warnings"], list):
        plan["warnings"] = []
    return plan


async def generate_plan(
    job_id: str,
    repo_url: str,
    brief: str,
    app_profile: AppProfile,
    clarify_answers: list[dict] | None = None,
) -> dict:
    """
    Returns plan dict:
    {
        "tasks": [{"title": str, "files_affected": [str], "estimated_tokens": int}],
        "total_cost_estimate": float,
        "warnings": [str]
    }
    """
    if not settings.dify_plan_workflow_id:
        return _default_plan(brief)

    payload = {
        "inputs": {
            "repo_url": repo_url,
            "brief": brief,
            "app_type": app_profile.type,
            "language": app_profile.language,
            "framework": app_profile.framework,
            "uses_keycloak": str(app_profile.uses_keycloak).lower(),
            "uses_kong": str(app_profile.uses_kong).lower(),
            "uses_hermes": str(app_profile.uses_hermes).lower(),
            "clarify_qa": json.dumps(clarify_answers) if clarify_answers else "",
        },
        "response_mode": "blocking",
        "user": "daedalus",
    }

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                _DIFY_URL,
                json=payload,
                headers={
                    "Authorization": f"Bearer {settings.dify_api_key}",
                    "Content-Type": "application/json",
                },
            )
            r.raise_for_status()
            body = r.json()
    except httpx.TimeoutException:
        await append_log(job_id, "[plan] Dify workflow timed out — using default plan")
        return _default_plan(brief, warnings=["Plan workflow timed out — using default plan"])
    except Exception as exc:
        await append_log(job_id, f"[plan] Dify workflow request failed: {exc}")
        return _default_plan(brief, warnings=[f"Plan workflow request failed: {exc}"])

    data = body.get("data", {})
    if data.get("status") != "succeeded":
        err = data.get("error", "unknown error")
        await append_log(job_id, f"[plan] Dify workflow returned status={data.get('status')}: {err}")
        return _default_plan(brief, warnings=[f"Plan workflow failed: {err}"])

    raw_result = data.get("outputs", {}).get("result", "")
    try:
        plan = json.loads(raw_result)
    except Exception as exc:
        await append_log(job_id, f"[plan] Failed to parse Dify plan output: {exc}")
        return _default_plan(brief, warnings=["Plan output parse failed — using default plan"])

    return _fill_defaults(plan, brief)
