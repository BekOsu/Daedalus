CREATE TABLE IF NOT EXISTS jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    repo_url TEXT NOT NULL,
    branch TEXT NOT NULL DEFAULT 'main',
    brief TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    -- statuses: queued, planning, awaiting_approval, running, validating, passed, failed, merged
    cost_usd NUMERIC(10,4) NOT NULL DEFAULT 0,
    tokens_used INTEGER NOT NULL DEFAULT 0,
    plan_json JSONB,
    llm_provider TEXT NOT NULL DEFAULT 'auto',
    -- llm_provider: auto (local→cloud), local (Ollama only), cloud (cloud only)
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    error_msg TEXT
);

CREATE TABLE IF NOT EXISTS daily_budget_tracking (
    date DATE PRIMARY KEY DEFAULT CURRENT_DATE,
    total_cost_usd NUMERIC(10,4) NOT NULL DEFAULT 0,
    job_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS job_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    plan_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS jobs_status_idx ON jobs(status);
CREATE INDEX IF NOT EXISTS jobs_created_at_idx ON jobs(created_at DESC);
