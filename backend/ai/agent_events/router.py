"""Unified agent event API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ai.agent_events.service import act_event, list_events, pending_count
from core.auth.dependencies import get_current_user

router = APIRouter(prefix="/api/agent-events", tags=["agent-events"])


class EventAction(BaseModel):
    action: str = "ack"
    data: dict | None = None


@router.get("")
async def agent_events(
    status: str = Query("pending"),
    limit: int = Query(50, ge=1, le=200),
    event_type: str | None = Query(None),
    user: dict = Depends(get_current_user),
):
    return await list_events(user["id"], status=status, limit=limit, event_type=event_type)


@router.get("/pending-count")
async def agent_event_count(user: dict = Depends(get_current_user)):
    return await pending_count(user["id"])


@router.post("/{event_id}/act")
async def act_agent_event(
    event_id: int,
    payload: EventAction,
    user: dict = Depends(get_current_user),
):
    try:
        return await act_event(
            user["id"],
            event_id,
            action=payload.action.strip().lower(),
            data=payload.data,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Event not found")
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
