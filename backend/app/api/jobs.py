import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.storage.postgres import (
    create_job,
    delete_job,
    get_daily_cost,
    get_job,
    list_jobs,
    set_job_plan,
    update_job_status,
)

router = APIRouter()


class CreateJobRequest(BaseModel):
    repo_url: str
    brief: str
    branch: str = "main"
    llm_provider: str = "auto"  # auto | local | cloud


@router.post("/")
async def post_create_job(body: CreateJobRequest):
    if body.llm_provider not in ("auto", "local", "cloud"):
        raise HTTPException(status_code=400, detail="llm_provider must be auto, local, or cloud")

    daily = await get_daily_cost()
    if daily >= settings.max_daily_cost:
        raise HTTPException(
            status_code=429,
            detail=f"Daily cost cap of ${settings.max_daily_cost:.2f} reached. Try again tomorrow.",
        )

    job = await create_job(body.repo_url, body.brief, body.branch, body.llm_provider)

    # Lazy import so the backend starts even before the runner package exists
    try:
        from app.runner.orchestrator import orchestrator
        asyncio.create_task(orchestrator.enqueue(job.id))
    except ImportError:
        pass

    return job.to_dict()


@router.get("/")
async def get_list_jobs():
    jobs = await list_jobs()
    return [j.to_dict() for j in jobs]


@router.get("/{job_id}")
async def get_single_job(job_id: str):
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.to_dict()


@router.delete("/{job_id}")
async def delete_single_job(job_id: str):
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    await delete_job(job_id)
    return {"deleted": job_id}


@router.post("/{job_id}/approve")
async def approve_job(job_id: str):
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    await update_job_status(job_id, "running")

    try:
        from app.runner.orchestrator import orchestrator
        asyncio.create_task(orchestrator.enqueue(job_id))
    except ImportError:
        pass

    job = await get_job(job_id)
    return job.to_dict()


class ClarifyRequest(BaseModel):
    answers: list[dict]  # [{"id": str, "answer": str}]


@router.post("/{job_id}/clarify")
async def clarify_job(job_id: str, body: ClarifyRequest):
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != "awaiting_clarification":
        raise HTTPException(status_code=409, detail="Job is not awaiting clarification")

    existing_plan = job.plan_json or {}
    existing_plan["clarify_answers"] = body.answers
    existing_plan["clarified"] = True
    await set_job_plan(job_id, existing_plan)
    await update_job_status(job_id, "queued")

    try:
        from app.runner.orchestrator import orchestrator
        asyncio.create_task(orchestrator.enqueue(job_id))
    except ImportError:
        pass

    job = await get_job(job_id)
    return job.to_dict()


@router.post("/{job_id}/reject")
async def reject_job(job_id: str):
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    await update_job_status(job_id, "failed", error_msg="Rejected by operator")

    job = await get_job(job_id)
    return job.to_dict()
