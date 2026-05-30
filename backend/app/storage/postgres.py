import json
from datetime import datetime, timezone
from typing import Any

import asyncpg

from app.config import settings
from app.models.job import Job

_pool: asyncpg.Pool | None = None


def _jsonb_encoder(value: Any) -> str:
    return json.dumps(value)


def _jsonb_decoder(value: str) -> Any:
    return json.loads(value)


async def init_pool() -> None:
    global _pool

    async def _init_conn(conn: asyncpg.Connection) -> None:
        await conn.set_type_codec(
            "jsonb",
            encoder=_jsonb_encoder,
            decoder=_jsonb_decoder,
            schema="pg_catalog",
        )

    _pool = await asyncpg.create_pool(settings.database_url, init=_init_conn)
    # Idempotent migration — adds column if running against an older schema
    async with _pool.acquire() as conn:
        await conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS llm_provider TEXT NOT NULL DEFAULT 'auto'"
        )


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Postgres pool not initialised — call init_pool() first")
    return _pool


def _row_to_job(row: asyncpg.Record) -> Job:
    return Job(
        id=str(row["id"]),
        repo_url=row["repo_url"],
        branch=row["branch"],
        brief=row["brief"],
        status=row["status"],
        cost_usd=float(row["cost_usd"]),
        tokens_used=row["tokens_used"],
        plan_json=row["plan_json"],
        llm_provider=row["llm_provider"],
        created_at=row["created_at"],
        completed_at=row["completed_at"],
        error_msg=row["error_msg"],
    )


async def create_job(repo_url: str, brief: str, branch: str = "main", llm_provider: str = "auto") -> Job:
    pool = get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO jobs (repo_url, branch, brief, llm_provider)
        VALUES ($1, $2, $3, $4)
        RETURNING *
        """,
        repo_url,
        branch,
        brief,
        llm_provider,
    )
    return _row_to_job(row)


async def get_job(job_id: str) -> Job | None:
    pool = get_pool()
    row = await pool.fetchrow("SELECT * FROM jobs WHERE id = $1", job_id)
    return _row_to_job(row) if row else None


async def list_jobs() -> list[Job]:
    pool = get_pool()
    rows = await pool.fetch("SELECT * FROM jobs ORDER BY created_at DESC")
    return [_row_to_job(r) for r in rows]


async def update_job_status(job_id: str, status: str, error_msg: str | None = None) -> None:
    pool = get_pool()
    await pool.execute(
        "UPDATE jobs SET status = $1, error_msg = $2 WHERE id = $3",
        status,
        error_msg,
        job_id,
    )


async def update_job_cost(job_id: str, cost_usd: float, tokens_used: int) -> None:
    pool = get_pool()
    await pool.execute(
        "UPDATE jobs SET cost_usd = $1, tokens_used = $2 WHERE id = $3",
        cost_usd,
        tokens_used,
        job_id,
    )


async def set_job_plan(job_id: str, plan_json: dict[str, Any]) -> None:
    pool = get_pool()
    await pool.execute(
        "UPDATE jobs SET plan_json = $1 WHERE id = $2",
        plan_json,
        job_id,
    )


async def set_job_completed(job_id: str, status: str) -> None:
    pool = get_pool()
    await pool.execute(
        "UPDATE jobs SET status = $1, completed_at = $2 WHERE id = $3",
        status,
        datetime.now(timezone.utc),
        job_id,
    )


async def delete_job(job_id: str) -> None:
    pool = get_pool()
    await pool.execute("DELETE FROM jobs WHERE id = $1", job_id)


async def get_daily_cost() -> float:
    pool = get_pool()
    row = await pool.fetchrow(
        "SELECT total_cost_usd FROM daily_budget_tracking WHERE date = CURRENT_DATE"
    )
    return float(row["total_cost_usd"]) if row else 0.0


async def add_daily_cost(amount_usd: float) -> None:
    pool = get_pool()
    await pool.execute(
        """
        INSERT INTO daily_budget_tracking (date, total_cost_usd, job_count)
        VALUES (CURRENT_DATE, $1, 0)
        ON CONFLICT (date) DO UPDATE
            SET total_cost_usd = daily_budget_tracking.total_cost_usd + EXCLUDED.total_cost_usd
        """,
        amount_usd,
    )


async def insert_job_plan(job_id: str, plan_json: dict[str, Any]) -> None:
    """Write a plan snapshot to job_plans table for audit history."""
    pool = get_pool()
    await pool.execute(
        "INSERT INTO job_plans (job_id, plan_json) VALUES ($1, $2)",
        job_id,
        plan_json,
    )


async def reset_stale_jobs() -> list[str]:
    """Reset jobs stuck mid-run after a backend restart. Returns recovered job IDs."""
    pool = get_pool()
    rows = await pool.fetch(
        """
        UPDATE jobs
        SET status = 'queued', error_msg = NULL
        WHERE status IN ('running', 'planning')
        RETURNING id
        """
    )
    return [str(r["id"]) for r in rows]


async def increment_daily_job_count() -> None:
    """Call once per job at execution start, not on every cost event."""
    pool = get_pool()
    await pool.execute(
        """
        INSERT INTO daily_budget_tracking (date, total_cost_usd, job_count)
        VALUES (CURRENT_DATE, 0, 1)
        ON CONFLICT (date) DO UPDATE
            SET job_count = daily_budget_tracking.job_count + 1
        """,
    )
