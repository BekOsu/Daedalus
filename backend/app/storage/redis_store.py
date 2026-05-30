import redis.asyncio as aioredis

from app.config import settings

_redis: aioredis.Redis | None = None


async def init_redis() -> None:
    global _redis
    _redis = aioredis.from_url(settings.redis_url, decode_responses=True)


def get_redis() -> aioredis.Redis:
    if _redis is None:
        raise RuntimeError("Redis client not initialised — call init_redis() first")
    return _redis


async def append_log(job_id: str, line: str) -> None:
    r = get_redis()
    key = f"logs:{job_id}"
    await r.lpush(key, line)
    # expire after 24 h so orphaned logs don't accumulate indefinitely
    await r.expire(key, 86400)


async def get_logs(job_id: str, limit: int = 200) -> list[str]:
    r = get_redis()
    # LPUSH prepends, so index 0 is newest; reverse the slice so callers get oldest-first
    lines = await r.lrange(f"logs:{job_id}", 0, limit - 1)
    return list(reversed(lines))


async def clear_logs(job_id: str) -> None:
    r = get_redis()
    await r.delete(f"logs:{job_id}")
