import asyncio
from app.runner.orchestrator import orchestrator

async def start_orchestrator() -> None:
    asyncio.create_task(orchestrator.start())
