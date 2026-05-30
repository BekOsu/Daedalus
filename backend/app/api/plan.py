from fastapi import APIRouter, HTTPException

from app.storage.postgres import get_job

router = APIRouter()


@router.get("/{job_id}/plan")
async def get_plan(job_id: str):
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.plan_json is None:
        raise HTTPException(status_code=404, detail="Plan not yet available")
    return job.plan_json
