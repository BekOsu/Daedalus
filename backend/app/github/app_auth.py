import time
import jwt
from pathlib import Path
import httpx
from app.config import settings

def _make_jwt() -> str:
    private_key = Path(settings.github_private_key_path).read_text()
    payload = {
        "iat": int(time.time()) - 60,
        "exp": int(time.time()) + 540,
        "iss": settings.github_app_id,
    }
    return jwt.encode(payload, private_key, algorithm="RS256")

async def get_installation_id(owner: str, repo: str) -> int:
    app_jwt = _make_jwt()
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"https://api.github.com/repos/{owner}/{repo}/installation",
            headers={
                "Authorization": f"Bearer {app_jwt}",
                "Accept": "application/vnd.github+json",
            },
        )
        r.raise_for_status()
        return r.json()["id"]

async def get_installation_token(installation_id: int) -> str:
    app_jwt = _make_jwt()
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"https://api.github.com/app/installations/{installation_id}/access_tokens",
            headers={
                "Authorization": f"Bearer {app_jwt}",
                "Accept": "application/vnd.github+json",
            },
        )
        r.raise_for_status()
        return r.json()["token"]
