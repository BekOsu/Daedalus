from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
import uuid


@dataclass
class Job:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    repo_url: str = ""
    branch: str = "main"
    brief: str = ""
    status: str = "queued"  # queued/planning/awaiting_clarification/awaiting_approval/running/validating/passed/failed/merged
    cost_usd: float = 0.0
    tokens_used: int = 0
    plan_json: dict[str, Any] | None = None
    llm_provider: str = "auto"  # auto | local | cloud
    created_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: datetime | None = None
    error_msg: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "repo_url": self.repo_url,
            "branch": self.branch,
            "brief": self.brief,
            "status": self.status,
            "cost_usd": float(self.cost_usd),
            "tokens_used": self.tokens_used,
            "plan_json": self.plan_json,
            "llm_provider": self.llm_provider,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "error_msg": self.error_msg,
        }
