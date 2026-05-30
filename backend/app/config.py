from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://daedalus:daedalus@postgres:5432/daedalus"
    redis_url: str = "redis://redis:6379"
    hermes_url: str = "http://hermes:8200"
    hermes_virtual_key: str = "sk-hermes-daedalus"
    github_app_id: str = ""
    github_private_key_path: str = "/run/secrets/github_private_key"
    github_webhook_secret: str = ""
    openhands_url: str = "http://openhands:3000"
    openhands_workspace_dir: str = "/workspace"
    github_pat: str = ""  # personal access token for push when GitHub App isn't installed
    max_cost_per_job: float = 25.0
    max_daily_cost: float = 50.0
    max_concurrent_jobs: int = 3
    dify_api_key: str = ""
    dify_rules_dataset_id: str = ""
    dify_plan_workflow_id: str = ""
    dify_clarify_api_key: str = ""

    class Config:
        env_file = ".env"


settings = Settings()
