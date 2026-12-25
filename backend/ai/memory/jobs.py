"""Memory curation and idle / sleep-time consolidation jobs."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from ai.memory.curator import curate_user
from core.jobs.service import enqueue, register_handler
from core.scheduler import PeriodicJob


async def enqueue_memory_curation() -> dict:
    from core.auth.domain.models import User
    from core.database.session import async_session
    from sqlalchemy import select

    async with async_session() as db:
        user_ids = list((await db.execute(select(User.id))).scalars().all())
    bucket = datetime.now().strftime("%Y%m%d")
    for user_id in user_ids:
        await enqueue(
            "memory.curate.user",
            {"user_id": int(user_id)},
            idempotency_key=f"memory:curate:{user_id}:{bucket}",
        )
    return {"users": len(user_ids), "bucket": bucket}


async def curate_user_job(job) -> dict:
    user_id = int((job.payload or {}).get("user_id") or 0)
    if not user_id:
        return {"skipped": True}
    return await curate_user(user_id)


async def enqueue_sleep_time_users() -> dict:
    """Enqueue sleep-time consolidation for idle users."""
    from sqlalchemy import func, select

    from activities.models import UserActivity
    from ai.memory.models import MemorySleepRun
    from core.auth.domain.models import User
    from core.config.settings import settings
    from core.database.session import async_session

    now = datetime.now()
    idle_before = now - timedelta(minutes=int(settings.memory_sleep_idle_minutes or 15))
    min_interval = now - timedelta(minutes=int(settings.memory_sleep_min_interval_minutes or 120))
    enqueued = 0
    async with async_session() as db:
        user_ids = list((await db.execute(select(User.id))).scalars().all())
        for user_id in user_ids:
            last_activity = (await db.execute(
                select(func.max(UserActivity.created_at)).where(UserActivity.user_id == user_id)
            )).scalar_one_or_none()
            if last_activity is not None and last_activity > idle_before:
                continue
            last_run = (await db.execute(
                select(MemorySleepRun)
                .where(MemorySleepRun.user_id == user_id)
                .order_by(MemorySleepRun.id.desc())
                .limit(1)
            )).scalar_one_or_none()
            if last_run is not None:
                if last_run.status == "running":
                    continue
                if last_run.started_at is not None and last_run.started_at > min_interval:
                    continue
            bucket = int(time.time() // 1800)
            await enqueue(
                "memory.sleep.user",
                {"user_id": int(user_id), "trigger": "idle"},
                idempotency_key=f"memory:sleep:{user_id}:{bucket}",
            )
            enqueued += 1
    return {"users": len(user_ids), "enqueued": enqueued}


async def sleep_time_user_job(job) -> dict:
    user_id = int((job.payload or {}).get("user_id") or 0)
    if not user_id:
        return {"skipped": True}
    trigger = str((job.payload or {}).get("trigger") or "idle")
    from ai.memory.sleep_time import consolidate_user
    from core.observability.context import set_user_id

    set_user_id(user_id)
    try:
        return await consolidate_user(user_id, trigger=trigger)
    finally:
        set_user_id(None)


register_handler("memory.curate.user", curate_user_job)
register_handler("memory.sleep.user", sleep_time_user_job)

JOBS = [
    PeriodicJob(
        key="memory.curate",
        owner="core",
        handler=enqueue_memory_curation,
        interval_seconds=86400,
        timeout_seconds=300,
        run_on_start=False,
    ),
    PeriodicJob(
        key="memory.sleep",
        owner="core",
        handler=enqueue_sleep_time_users,
        interval_seconds=900,
        timeout_seconds=120,
        run_on_start=False,
    ),
]
