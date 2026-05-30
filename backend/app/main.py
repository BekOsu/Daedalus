import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.storage.postgres import init_pool
from app.storage.redis_store import init_redis
from app.api import health, jobs, plan, logs, github


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_pool()
    await init_redis()
    # Start the orchestrator background drain loop — the orchestrator module
    # documents this must be called exactly once at startup.
    try:
        from app.runner.orchestrator import orchestrator
        asyncio.create_task(orchestrator.start())
    except ImportError:
        pass
    yield


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=False,
)

app.include_router(health.router)
app.include_router(jobs.router, prefix="/jobs")
app.include_router(plan.router, prefix="/jobs")
app.include_router(logs.router, prefix="/jobs")
app.include_router(github.router, prefix="/webhooks")
