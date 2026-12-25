"""Idle / sleep-time consolidation: curate memories, refresh blocks and mine proactive work."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime

from sqlalchemy import select

from ai.memory.blocks import apply_block_updates, blocks_for_context
from ai.memory.curator import curate_user
from ai.memory.models import MemorySleepRun
from ai.memory.service import consolidate as consolidate_candidates
from ai.memory.service import list_records
from core.config.settings import settings
from core.database.session import async_session
from core.logging import get_logger

log = get_logger(__name__)
_locks: dict[int, asyncio.Lock] = {}

_BLOCK_SYSTEM = (
    "你是用户的长期记忆整理器。把给定记忆与已有记忆块整理成 3-6 个核心记忆块，"
    "供助手每次对话前读取。块类型只能是 identity（身份/角色）、preference（偏好/习惯）、"
    "project（当前项目/目标）、relationship（重要关系）、working（当前上下文/工作方式）、rule（规则/约束）。"
    "每个块 content 用简洁中文条目（可含换行），200-600字，只写稳定、可复用、具体的信息；"
    "不要写一次性操作或猜测；不要编造；已有自动记忆块尽量沿用相同 block_type 和 title 并更新内容。"
    '只输出 JSON：{"blocks":[{"block_type":"identity","title":"...","content":"...","importance":70}]}。'
)


def _run_out(row: MemorySleepRun | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": row.id,
        "trigger": row.trigger,
        "status": row.status,
        "summary": row.summary or {},
        "error": row.error,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
    }


async def latest_runs(user_id: int, limit: int = 5) -> dict:
    async with async_session() as db:
        rows = list((await db.execute(
            select(MemorySleepRun)
            .where(MemorySleepRun.user_id == user_id)
            .order_by(MemorySleepRun.id.desc())
            .limit(max(1, min(limit, 20)))
        )).scalars().all())
    return {
        "latest": _run_out(rows[0]) if rows else None,
        "runs": [_run_out(row) for row in rows],
    }


def _has_llm() -> bool:
    return bool(settings.llm_api_key)


async def _synthesize_blocks(user_id: int, records: list, blocks: list) -> list[dict]:
    if not _has_llm() or (not records and not blocks):
        return []
    from ai.llm import llm_json

    payload = {
        "existing_blocks": [
            {
                "block_type": block.block_type,
                "title": block.title,
                "content": (block.content or "")[:900],
                "auto_update": bool(block.auto_update),
                "source": block.source,
            }
            for block in blocks[:10]
        ],
        "memories": [
            {
                "kind": row.kind,
                "content": (row.content or "")[:400],
                "importance": row.importance,
                "confidence": row.confidence,
            }
            for row in records[:45]
        ],
    }
    result = await llm_json(
        _BLOCK_SYSTEM,
        json.dumps(payload, ensure_ascii=False)[:14000],
        max_chars=14000,
        max_tokens=1400,
    )
    items = result.get("blocks") if isinstance(result, dict) else None
    return items if isinstance(items, list) else []


async def consolidate_user(user_id: int, *, trigger: str = "idle") -> dict:
    lock = _locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        async with async_session() as db:
            run = MemorySleepRun(
                user_id=user_id,
                trigger=trigger,
                status="running",
            )
            db.add(run)
            await db.commit()
            await db.refresh(run)
            run_id = run.id
        try:
            curated = await curate_user(user_id)
            consolidated = await consolidate_candidates(
                user_id,
                auto_approve_threshold=int(settings.memory_auto_approve_threshold or 85),
            )
            records = await list_records(user_id, "", 50)
            blocks = await blocks_for_context(user_id, limit=12)
            generated = await _synthesize_blocks(user_id, records, blocks)
            block_stats = await apply_block_updates(user_id, generated, source="sleep_time")
            proactive = {"created": 0, "skipped": 0}
            try:
                from ai.cognition.proactive import generate_proactive

                proactive = await generate_proactive(user_id, trigger=f"sleep:{trigger}")
            except Exception as e:
                log.warning(f"[sleep] proactive failed user={user_id}: {e}")
            summary = {
                "user_id": user_id,
                "trigger": trigger,
                "curated": curated,
                "candidates": consolidated,
                "blocks": block_stats,
                "proactive": proactive,
                "records": len(records),
                "completed_at": datetime.now().isoformat(timespec="seconds"),
            }
            async with async_session() as db:
                row = await db.get(MemorySleepRun, run_id)
                if row is not None:
                    row.status = "done"
                    row.summary = summary
                    row.finished_at = datetime.now()
                    await db.commit()
            try:
                from ai.cognition.situation import invalidate

                await invalidate(user_id)
            except Exception:
                pass
            return summary
        except Exception as e:
            async with async_session() as db:
                row = await db.get(MemorySleepRun, run_id)
                if row is not None:
                    row.status = "failed"
                    row.error = str(e)[:1000]
                    row.finished_at = datetime.now()
                    await db.commit()
            raise

async def should_run_sleep(
    user_id: int,
    *,
    idle_minutes: int | None = None,
    min_interval_minutes: int | None = None,
) -> tuple[bool, str]:
    """Return whether an idle consolidation should run for this user."""
    from datetime import timedelta

    from sqlalchemy import func

    from activities.models import UserActivity

    idle = int(idle_minutes if idle_minutes is not None else (settings.memory_sleep_idle_minutes or 15))
    interval = int(
        min_interval_minutes
        if min_interval_minutes is not None
        else (settings.memory_sleep_min_interval_minutes or 120)
    )
    now = datetime.now()
    async with async_session() as db:
        last_activity = (await db.execute(
            select(func.max(UserActivity.created_at)).where(UserActivity.user_id == user_id)
        )).scalar_one_or_none()
        if last_activity is not None and last_activity > now - timedelta(minutes=max(1, idle)):
            return False, "user_active"
        last_run = (await db.execute(
            select(MemorySleepRun)
            .where(MemorySleepRun.user_id == user_id)
            .order_by(MemorySleepRun.id.desc())
            .limit(1)
        )).scalar_one_or_none()
        if last_run is not None:
            if last_run.status == "running":
                return False, "already_running"
            if last_run.started_at is not None and last_run.started_at > now - timedelta(minutes=max(1, interval)):
                return False, "recently_consolidated"
    return True, "ok"

