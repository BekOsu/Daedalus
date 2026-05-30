import httpx
from app.config import settings

async def search_memory(project_name: str) -> list[dict]:
    """Search Mem0 for prior knowledge about this project."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                f"{settings.hermes_url}/v1/memory/search",
                json={"query": f"project:{project_name}", "limit": 10},
                headers={"Authorization": f"Bearer {settings.hermes_virtual_key}"},
            )
            if r.status_code == 200:
                return r.json().get("results", [])
    except Exception:
        pass
    return []

async def save_memory(project_name: str, summary: str) -> None:
    """Save what was built and conventions discovered."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"{settings.hermes_url}/v1/memory/add",
                json={"content": summary, "metadata": {"project": project_name}},
                headers={"Authorization": f"Bearer {settings.hermes_virtual_key}"},
            )
    except Exception:
        pass
