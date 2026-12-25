"""Deep research API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ai.research.models import ResearchTask
from ai.research.service import (
    cancel_task,
    create_task,
    delete_task,
    get_task,
    list_tasks,
    task_out,
)
from core.auth.dependencies import get_current_user
from core.config.settings import settings
from core.database.session import async_session

router = APIRouter(prefix="/api/research", tags=["research"])


class ResearchCreate(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    depth: str = Field(default="standard", pattern="^(quick|standard|deep)$")
    save_note: bool = True


@router.get("")
async def research_list(
    limit: int = Query(30, ge=1, le=100),
    user: dict = Depends(get_current_user),
):
    rows = await list_tasks(user["id"], limit)
    return {"items": [task_out(row) for row in rows]}


@router.post("", status_code=201)
async def research_create(
    req: ResearchCreate,
    user: dict = Depends(get_current_user),
):
    if not settings.llm_api_key:
        raise HTTPException(status_code=400, detail="LLM API key not configured")
    async with async_session() as db:
        active = int((await db.execute(
            select(func.count()).select_from(ResearchTask).where(
                ResearchTask.user_id == user["id"],
                ResearchTask.status.in_(("queued", "running")),
            )
        )).scalar_one() or 0)
    max_active = int(settings.research_max_concurrent_per_user or 2)
    if active >= max_active:
        raise HTTPException(status_code=429, detail=f"同时最多运行 {max_active} 个研究任务")
    row = await create_task(user["id"], req.query, req.depth, req.save_note)
    from ai.research.jobs import enqueue_research

    await enqueue_research(row.id, user["id"])
    return task_out(row)


@router.get("/{task_id}")
async def research_detail(task_id: int, user: dict = Depends(get_current_user)):
    row = await get_task(user["id"], task_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research task not found")
    return task_out(row)


@router.post("/{task_id}/cancel")
async def research_cancel(task_id: int, user: dict = Depends(get_current_user)):
    row = await cancel_task(user["id"], task_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research task not found")
    return task_out(row)


@router.delete("/{task_id}")
async def research_delete(task_id: int, user: dict = Depends(get_current_user)):
    ok = await delete_task(user["id"], task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Research task not found")
    return {"message": "Deleted"}
