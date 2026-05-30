"""
Per-job $25 hard kill and daily $50 cap.
Called by the runner after every token usage event.
"""
from app.config import settings
from app.storage import postgres as db

class CostGuard:
    def __init__(self, job_id: str):
        self.job_id = job_id
        self._job_cost = 0.0
        self._killed = False

    async def record(self, cost_delta: float, tokens_delta: int = 0) -> bool:
        """Returns True if job should continue, False if hard-killed."""
        if self._killed:
            return False
        self._job_cost += cost_delta
        await db.update_job_cost(self.job_id, self._job_cost, tokens_delta)
        await db.add_daily_cost(cost_delta)
        if self._job_cost >= settings.max_cost_per_job:
            self._killed = True
            return False
        return True

    async def check_daily_cap() -> bool:
        """Returns True if new jobs are allowed (daily cap not reached)."""
        spent = await db.get_daily_cost()
        return spent < settings.max_daily_cost
