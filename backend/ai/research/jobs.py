"""Background job handler for deep research tasks."""

from __future__ import annotations

from ai.research.service import run_research
from core.jobs.service import enqueue, register_handler
from core.observability.context import set_user_id


async def enqueue_research(task_id: int, user_id: int) -> None:
    await enqueue(
        "research.run",
        {"task_id": int(task_id), "user_id": int(user_id)},
        idempotency_key=f"research:run:{int(task_id)}",
        max_attempts=1,
    )


async def research_job(job) -> dict:
    payload = job.payload or {}
    task_id = int(payload.get("task_id") or 0)
    user_id = int(payload.get("user_id") or 0)
    if not task_id:
        return {"skipped": True}
    set_user_id(user_id or None)
    try:
        return await run_research(task_id)
    finally:
        set_user_id(None)


register_handler("research.run", research_job)
