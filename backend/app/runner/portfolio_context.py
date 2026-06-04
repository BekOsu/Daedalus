import asyncio
import base64
import re
from pathlib import Path

import httpx

from app.config import settings
from app.runner.app_profile import AppProfile

_PROJECTS_ROOT = Path.home() / "projects"

_FALLBACK_RULES = """\
## Coding conventions (universal)
- Never use `host.docker.internal` — use Docker service names
- All env vars must have `${VAR:-default}` in docker-compose.yml
- Health checks required: GET /health returns {"status":"healthy"}
- All DB queries parameterized — no string interpolation
- Commits must not include AI attribution markers or generated-by notices"""

_DIFY_BASE = "http://dify-dify-api-1:5001"


def load_portfolio_context() -> str:
    parts = []
    for fname in ["SERVICES.md", "REFERENCE.md"]:
        fpath = _PROJECTS_ROOT / fname
        if fpath.exists():
            parts.append(f"# {fname}\n{fpath.read_text()}")
    if not parts:
        return ""
    return "\n\n---\n\n".join(parts)


async def get_system_context(repo_url: str, app_profile: AppProfile) -> str:
    """Returns system_message_suffix for OpenHands AppConversationStartRequest."""
    rules, dify_ok = await _fetch_dify_rules(app_profile)
    if not dify_ok:
        return _FALLBACK_RULES

    claude_md = await _fetch_claude_md(repo_url)
    docker_section = await _build_docker_section(repo_url, app_profile)

    uses_list = [
        svc for svc, flag in [
            ("keycloak", app_profile.uses_keycloak),
            ("kong", app_profile.uses_kong),
            ("hermes", app_profile.uses_hermes),
            ("postgres", app_profile.uses_postgres),
            ("redis", app_profile.uses_redis),
        ] if flag
    ]
    uses_str = ", ".join(uses_list) if uses_list else "none"

    return (
        f"## Architecture context for {repo_url}\n\n"
        f"**App type:** {app_profile.type}\n"
        f"**Stack:** {app_profile.language} / {app_profile.framework}\n"
        f"**Uses:** {uses_str}\n\n"
        f"## Coding rules\n{rules}\n\n"
        f"## Project-specific conventions (CLAUDE.md)\n{claude_md}\n\n"
        f"## Live infrastructure\n{docker_section}"
    )


async def _fetch_dify_rules(profile: AppProfile) -> tuple[str, bool]:
    """Returns (rules_text, dify_was_reachable).

    dify_was_reachable=False triggers full fallback in the caller;
    =True with empty dataset config returns the fallback text but still
    allows CLAUDE.md + docker ps to be included.
    """
    api_key = settings.dify_api_key
    dataset_id = settings.dify_rules_dataset_id

    if not api_key or not dataset_id:
        return _FALLBACK_RULES, True

    query = _build_dify_query(profile)

    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.post(
                f"{_DIFY_BASE}/v1/datasets/{dataset_id}/retrieve",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "query": query,
                    "retrieval_model": {
                        "search_method": "semantic_similarity",
                        "top_k": 5,
                        "score_threshold_enabled": False,
                    },
                },
            )
            r.raise_for_status()
            records = r.json().get("records", [])
            snippets = [
                rec["segment"]["content"]
                for rec in records
                if isinstance(rec, dict)
                and isinstance(rec.get("segment"), dict)
                and rec["segment"].get("content")
            ]
            return ("\n\n".join(snippets) if snippets else _FALLBACK_RULES), True
    except (httpx.ConnectError, httpx.TimeoutException):
        return _FALLBACK_RULES, False
    except Exception:
        return _FALLBACK_RULES, True


def _build_dify_query(profile: AppProfile) -> str:
    parts = [profile.type, profile.language, profile.framework]
    for svc, flag in [
        ("keycloak", profile.uses_keycloak),
        ("kong", profile.uses_kong),
        ("hermes", profile.uses_hermes),
        ("postgres", profile.uses_postgres),
        ("redis", profile.uses_redis),
    ]:
        if flag:
            parts.append(svc)
    return " ".join(p for p in parts if p and p != "unknown")


async def _fetch_claude_md(repo_url: str) -> str:
    owner_repo = _parse_owner_repo(repo_url)
    if not owner_repo or not settings.github_pat:
        return "(none found)"

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(
                f"https://api.github.com/repos/{owner_repo}/contents/CLAUDE.md",
                headers={"Authorization": f"token {settings.github_pat}"},
            )
            if r.status_code == 404:
                return "(none found)"
            r.raise_for_status()
            data = r.json()
            return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
    except Exception:
        return "(none found)"


def _parse_owner_repo(repo_url: str) -> str | None:
    # Strip token injection (https://x-access-token:TOKEN@github.com/...)
    clean = re.sub(r"https?://[^@]+@", "https://", repo_url)
    clean = clean.rstrip("/").removesuffix(".git")
    m = re.search(r"github\.com[:/](.+/.+)$", clean)
    return m.group(1) if m else None


async def _build_docker_section(repo_url: str, profile: AppProfile) -> str:
    if profile.type == "standalone":
        return "(standalone app — no shared infrastructure)"

    try:
        proc = await asyncio.create_subprocess_exec(
            "docker", "ps", "--format", "{{.Names}}\t{{.Status}}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
        lines = stdout.decode("utf-8", errors="replace").splitlines()
    except Exception:
        return "(docker ps unavailable)"

    repo_slug = _parse_owner_repo(repo_url)
    repo_name = repo_slug.split("/")[-1] if repo_slug else ""

    filters: list[str] = []
    if repo_name:
        filters.append(repo_name.lower())
    if profile.uses_hermes:
        filters.append("hermes")
    if profile.uses_keycloak:
        filters.append("keycloak")
    if profile.uses_kong:
        filters.append("kong")

    if not filters:
        return "(no relevant containers identified)"

    matched = [
        line for line in lines
        if any(f in line.lower() for f in filters)
    ]
    return "\n".join(matched) if matched else "(no matching containers running)"
