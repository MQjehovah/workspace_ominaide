"""Explicit, user-editable core memory blocks."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select

from ai.memory.models import MemoryBlock
from core.database.session import async_session
from core.logging import get_logger

log = get_logger(__name__)

BLOCK_TYPES = ("identity", "preference", "project", "relationship", "working", "rule")
MAX_BLOCK_CHARS = 1600


def block_out(row: MemoryBlock) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "block_type": row.block_type,
        "content": row.content,
        "importance": row.importance,
        "pinned": bool(row.pinned),
        "auto_update": bool(row.auto_update),
        "status": row.status,
        "source": row.source,
        "version": row.version,
        "data": row.data or {},
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def list_blocks(user_id: int, include_archived: bool = False) -> list[MemoryBlock]:
    async with async_session() as db:
        q = select(MemoryBlock).where(MemoryBlock.user_id == user_id)
        if not include_archived:
            q = q.where(MemoryBlock.status == "active")
        rows = list((await db.execute(
            q.order_by(
                MemoryBlock.pinned.desc(),
                MemoryBlock.importance.desc(),
                MemoryBlock.updated_at.desc(),
            ).limit(100)
        )).scalars().all())
    return rows


async def get_block(user_id: int, block_id: int) -> MemoryBlock | None:
    async with async_session() as db:
        return (await db.execute(
            select(MemoryBlock).where(
                MemoryBlock.id == block_id,
                MemoryBlock.user_id == user_id,
            )
        )).scalar_one_or_none()


async def create_block(
    user_id: int,
    *,
    title: str,
    content: str,
    block_type: str = "identity",
    importance: int = 60,
    pinned: bool = False,
    auto_update: bool = False,
    source: str = "manual",
    bot_id: int | None = None,
) -> MemoryBlock:
    block_type = block_type if block_type in BLOCK_TYPES else "identity"
    async with async_session() as db:
        row = MemoryBlock(
            user_id=user_id,
            bot_id=bot_id,
            title=title.strip()[:120] or "未命名记忆块",
            block_type=block_type,
            content=content.strip()[:MAX_BLOCK_CHARS],
            importance=max(0, min(int(importance), 100)),
            pinned=bool(pinned),
            auto_update=bool(auto_update),
            source=source,
            status="active",
            version=1,
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


async def update_block(
    user_id: int,
    block_id: int,
    *,
    title: str | None = None,
    content: str | None = None,
    block_type: str | None = None,
    importance: int | None = None,
    pinned: bool | None = None,
    auto_update: bool | None = None,
    status: str | None = None,
) -> MemoryBlock | None:
    async with async_session() as db:
        row = (await db.execute(
            select(MemoryBlock).where(
                MemoryBlock.id == block_id,
                MemoryBlock.user_id == user_id,
            )
        )).scalar_one_or_none()
        if row is None:
            return None
        if title is not None and title.strip():
            row.title = title.strip()[:120]
        if block_type is not None and block_type in BLOCK_TYPES:
            row.block_type = block_type
        if content is not None:
            new_content = content.strip()[:MAX_BLOCK_CHARS]
            if new_content != (row.content or ""):
                row.content = new_content
                row.version = int(row.version or 1) + 1
        if importance is not None:
            row.importance = max(0, min(int(importance), 100))
        if pinned is not None:
            row.pinned = bool(pinned)
        if auto_update is not None:
            row.auto_update = bool(auto_update)
        if status is not None and status in ("active", "archived"):
            row.status = status
        # Manual edits should not be silently overwritten by sleep-time unless
        # the user explicitly keeps auto-update enabled.
        row.source = "manual" if auto_update is None else row.source
        await db.commit()
        await db.refresh(row)
        return row


async def delete_block(user_id: int, block_id: int) -> bool:
    async with async_session() as db:
        row = (await db.execute(
            select(MemoryBlock).where(
                MemoryBlock.id == block_id,
                MemoryBlock.user_id == user_id,
            )
        )).scalar_one_or_none()
        if row is None:
            return False
        await db.execute(delete(MemoryBlock).where(MemoryBlock.id == block_id))
        await db.commit()
        return True


async def blocks_for_context(user_id: int, limit: int = 6) -> list[MemoryBlock]:
    async with async_session() as db:
        rows = list((await db.execute(
            select(MemoryBlock).where(
                MemoryBlock.user_id == user_id,
                MemoryBlock.status == "active",
            ).order_by(
                MemoryBlock.pinned.desc(),
                MemoryBlock.importance.desc(),
                MemoryBlock.updated_at.desc(),
            ).limit(max(1, min(limit, 12)))
        )).scalars().all())
    return rows


async def build_blocks_context(user_id: int, limit: int = 6) -> str | None:
    rows = await blocks_for_context(user_id, limit=limit)
    if not rows:
        return None
    lines = [f"- [{row.title}] {row.content}" for row in rows if (row.content or "").strip()]
    if not lines:
        return None
    return ("【核心记忆块】\n" + "\n".join(lines))[:2200]


async def apply_block_updates(
    user_id: int,
    items: list[dict],
    *,
    source: str = "sleep_time",
) -> dict:
    """Create or update auto-updatable blocks from sleep-time output."""
    created = 0
    updated = 0
    skipped = 0
    async with async_session() as db:
        existing = list((await db.execute(
            select(MemoryBlock).where(
                MemoryBlock.user_id == user_id,
                MemoryBlock.status == "active",
            )
        )).scalars().all())
        by_key = {
            ((row.block_type or "identity"), (row.title or "").strip().lower()): row
            for row in existing
        }
        for item in items[:8]:
            if not isinstance(item, dict):
                skipped += 1
                continue
            title = str(item.get("title") or "").strip()[:120]
            content = str(item.get("content") or "").strip()[:MAX_BLOCK_CHARS]
            if not title or len(content) < 4:
                skipped += 1
                continue
            block_type = str(item.get("block_type") or "identity")
            if block_type not in BLOCK_TYPES:
                block_type = "identity"
            try:
                importance = max(0, min(int(item.get("importance") or 60), 100))
            except (TypeError, ValueError):
                importance = 60
            row = by_key.get((block_type, title.lower()))
            if row is not None:
                if not row.auto_update or row.source == "manual" and row.auto_update is False:
                    skipped += 1
                    continue
                if (row.content or "").strip() == content:
                    skipped += 1
                    continue
                row.content = content
                row.importance = importance
                row.version = int(row.version or 1) + 1
                row.source = source
                updated += 1
            else:
                row = MemoryBlock(
                    user_id=user_id,
                    title=title,
                    block_type=block_type,
                    content=content,
                    importance=importance,
                    pinned=block_type in ("identity", "preference"),
                    auto_update=True,
                    status="active",
                    source=source,
                    version=1,
                )
                db.add(row)
                by_key[(block_type, title.lower())] = row
                created += 1
        await db.commit()
    return {"created": created, "updated": updated, "skipped": skipped}
