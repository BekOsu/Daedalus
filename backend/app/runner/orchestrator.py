import asyncio
from app.config import settings
from app.storage import postgres as db
from app.storage.redis_store import append_log
from app.runner.job_runner import OpenHandsV1Runner
from app.runner.plan_mode import generate_plan
from app.runner.clarify import generate_clarifications
from app.runner.portfolio_context import get_system_context
from app.runner.app_profile import detect_app_profile
from app.runner.memory import search_memory, save_memory
from app.models.job import Job

class Orchestrator:
    def __init__(self):
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_jobs)
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._runner = OpenHandsV1Runner(settings.openhands_url)

    async def enqueue(self, job_id: str) -> None:
        await self._queue.put(job_id)

    async def start(self) -> None:
        """Background loop — call once on startup."""
        await self._recover_stale_jobs()
        while True:
            job_id = await self._queue.get()
            asyncio.create_task(self._run_with_semaphore(job_id))

    async def _recover_stale_jobs(self) -> None:
        recovered = await db.reset_stale_jobs()
        for job_id in recovered:
            await append_log(job_id, "[orchestrator] Job recovered after backend restart — re-queued")
            await self._queue.put(job_id)

    async def _run_with_semaphore(self, job_id: str) -> None:
        async with self._semaphore:
            await self._run_job(job_id)

    async def _run_job(self, job_id: str) -> None:
        job = await db.get_job(job_id)
        if not job:
            return

        if job.status == "queued":
            await self._plan_phase(job)
        elif job.status == "running":
            await self._execute_phase(job)

    async def _plan_phase(self, job: Job) -> None:
        await db.update_job_status(job.id, "planning")
        await append_log(job.id, "[orchestrator] Detecting app profile...")

        try:
            github_token: str | None = None
            try:
                from app.github.app_auth import get_installation_id, get_installation_token
                parts = job.repo_url.rstrip("/").rstrip(".git").split("/")
                owner, repo_name = parts[-2], parts[-1]
                installation_id = await get_installation_id(owner, repo_name)
                github_token = await get_installation_token(installation_id)
            except Exception:
                github_token = settings.github_pat or None

            app_profile = await detect_app_profile(job.repo_url, github_token)
            await append_log(job.id, f"[orchestrator] App profile: {app_profile.type} / {app_profile.language} / {app_profile.framework}")

            existing_plan = job.plan_json or {}
            is_clarified = existing_plan.get("clarified", False)
            clarify_answers = existing_plan.get("clarify_answers", [])

            if not is_clarified:
                await append_log(job.id, "[orchestrator] Checking if clarification needed...")
                questions = await generate_clarifications(job.id, job.repo_url, job.brief, app_profile)
                if questions:
                    await db.set_job_plan(job.id, {"clarify_questions": questions, "clarified": False})
                    await db.update_job_status(job.id, "awaiting_clarification")
                    await append_log(job.id, f"[orchestrator] {len(questions)} question(s) — awaiting operator answers")
                    return

            await append_log(job.id, "[orchestrator] Generating plan...")
            plan = await generate_plan(
                job.id, job.repo_url, job.brief, app_profile,
                clarify_answers=clarify_answers if clarify_answers else None,
            )
            if clarify_answers:
                plan["clarify_answers"] = clarify_answers
                plan["clarified"] = True

            await db.set_job_plan(job.id, plan)
            await db.insert_job_plan(job.id, plan)
            await db.update_job_status(job.id, "awaiting_approval")
            await append_log(job.id, "[orchestrator] Plan ready — awaiting operator approval")
        except Exception as e:
            await db.update_job_status(job.id, "failed", error_msg=str(e))
            await append_log(job.id, f"[orchestrator] Planning failed: {e}")

    async def _execute_phase(self, job: Job) -> None:
        await db.increment_daily_job_count()
        await append_log(job.id, "[orchestrator] Starting agent execution...")

        try:
            plan = job.plan_json or {}

            github_token: str | None = None
            try:
                from app.github.app_auth import get_installation_id, get_installation_token
                parts = job.repo_url.rstrip("/").rstrip(".git").split("/")
                owner, repo_name = parts[-2], parts[-1]
                installation_id = await get_installation_id(owner, repo_name)
                github_token = await get_installation_token(installation_id)
            except Exception:
                github_token = settings.github_pat or None

            app_profile = await detect_app_profile(job.repo_url, github_token)
            system_context = await get_system_context(job.repo_url, app_profile)

            final_status = "failed"
            error = None

            async for event in self._runner.run(
                job.id, job.repo_url, job.brief, plan, job.llm_provider,
                system_context=system_context, app_profile=app_profile,
            ):
                if event.type == "status":
                    final_status = event.data.get("status", "failed")
                    error = event.data.get("error")

            await db.set_job_completed(job.id, final_status)
            if error:
                await db.update_job_status(job.id, final_status, error_msg=error)

            if final_status == "passed":
                project_name = job.repo_url.split("/")[-1].replace(".git", "")
                await save_memory(project_name, f"Completed: {job.brief[:200]}")

            await append_log(job.id, f"[orchestrator] Job {final_status}")
        except Exception as e:
            await db.set_job_completed(job.id, "failed")
            await db.update_job_status(job.id, "failed", error_msg=str(e))
            await append_log(job.id, f"[orchestrator] Execution error: {e}")

# Singleton — imported by api/jobs.py
# main.py lifespan must call: asyncio.create_task(orchestrator.start())
orchestrator = Orchestrator()
