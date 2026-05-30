import asyncio

from fastapi import APIRouter, HTTPException
from sse_starlette.sse import EventSourceResponse

from app.storage.postgres import get_job
from app.storage.redis_store import get_logs

router = APIRouter()

_TERMINAL_STATUSES = {"passed", "failed", "merged"}


@router.get("/{job_id}/logs")
async def stream_logs(job_id: str):
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    async def generator():
        seen = 0
        while True:
            lines = await get_logs(job_id, limit=500)
            new_lines = lines[seen:]
            for line in new_lines:
                yield {"data": line}
            seen = len(lines)

            job = await get_job(job_id)
            if job and job.status in _TERMINAL_STATUSES:
                # Flush any final lines added between the last fetch and terminal status
                lines = await get_logs(job_id, limit=500)
                for line in lines[seen:]:
                    yield {"data": line}
                break

            await asyncio.sleep(0.5)

    return EventSourceResponse(generator())
