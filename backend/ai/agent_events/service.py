"""Unified agent event service.

Every surface that blocks on the user (tool approval, OpenCode permission,
ask-user form) or finishes work (task complete/failed) emits one normalized
event. Clients can list pending events, act on them, and receive realtime
updates on the shared host channel (`channel: "agent_events"`).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from ai.agent_events.models import AgentEvent
from core.database.session import async_session
from core.logging import get_logger

log = get_logger(__name__)

CHANNEL = "agent_events"
PENDING = "pending"
RESOLVED = "resolved"
DISMISSED = "dismissed"
EXPIRED = "expired"

ACTION_SPECS = {
    "approval": [
        {"key": "approve", "label": "允许"},
        {"key": "always", "label": "总是允许"},
        {"key": "reject", "label": "拒绝"},
    ],
    "permission": [
        {"key": "once", "label": "允许一次"},
        {"key": "always", "label": "总是允许"},
        {"key": "reject", "label": "拒绝"},
    ],
    "form": [
        {"key": "submit", "label": "提交"},
        {"key": "cancel", "label": "取消"},
    ],
    "task_completed": [
        {"key": "ack", "label": "知道了"},
        {"key": "open", "label": "查看"},
    ],
    "task_failed": [
        {"key": "ack", "label": "知道了"},
        {"key": "open", "label": "查看"},
    ],
}


def _iso(value) -> str | None:
    if value is None:
        return None
    try:
        return value.isoformat()
    except Exception:
        return str(value)


def event_out(row: AgentEvent) -> dict:
    return {
        "id": row.id,
        "event_type": row.event_type,
        "status": row.status,
        "title": row.title,
        "body": row.body or "",
        "source": row.source,
        "source_id": row.source_id,
        "session_id": row.session_id,
        "run_id": row.run_id,
        "machine_id": row.machine_id,
        "payload": row.payload or {},
        "resolution": row.resolution or {},
        "requires_action": bool(row.requires_action),
        "priority": row.priority,
        "actions": ACTION_SPECS.get(row.event_type, []),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "resolved_at": _iso(row.resolved_at),
    }


async def _broadcast(user_id: int, event_type: str, event: dict) -> None:
    try:
        import json

        from core.wschannel.hub import host_channel

        payload = json.loads(
            json.dumps(
                {"type": event_type, "event": event},
                ensure_ascii=False,
                default=str,
            )
        )
        await host_channel.broadcast(user_id, CHANNEL, payload)
    except Exception as exc:
        log.debug(f"[agent_events] broadcast failed: {exc}")


async def emit_event(
    user_id: int,
    event_type: str,
    *,
    title: str,
    body: str | None = None,
    source: str = "system",
    source_id: str | int | None = None,
    session_id: str | None = None,
    run_id: int | None = None,
    machine_id: str | None = None,
    payload: dict | None = None,
    dedupe_key: str | None = None,
    requires_action: bool | None = None,
    priority: int | None = None,
) -> dict | None:
    """Create or update a unified agent event and broadcast it to viewers."""
    source_id_text = str(source_id) if source_id is not None else None
    if requires_action is None:
        requires_action = event_type in ("approval", "permission", "form")
    if priority is None:
        priority = {"approval": 90, "permission": 95, "form": 95, "task_failed": 40, "task_completed": 30}.get(event_type, 50)
    try:
        async with async_session() as db:
            row = None
            if dedupe_key:
                row = (await db.execute(
                    select(AgentEvent).where(
                        AgentEvent.user_id == user_id,
                        AgentEvent.dedupe_key == dedupe_key,
                        AgentEvent.status == PENDING,
                    ).order_by(AgentEvent.id.desc()).limit(1)
                )).scalar_one_or_none()
            if row is not None:
                row.title = title[:240]
                row.body = (body or "")[:4000] or None
                row.payload = payload or {}
                row.session_id = session_id or row.session_id
                row.run_id = run_id or row.run_id
                row.machine_id = machine_id or row.machine_id
                row.source_id = source_id_text or row.source_id
                row.requires_action = bool(requires_action)
                row.priority = int(priority)
            else:
                row = AgentEvent(
                    user_id=user_id,
                    event_type=event_type,
                    status=PENDING,
                    title=title[:240],
                    body=(body or "")[:4000] or None,
                    source=source,
                    source_id=source_id_text,
                    session_id=session_id,
                    run_id=run_id,
                    machine_id=machine_id,
                    payload=payload or {},
                    requires_action=bool(requires_action),
                    priority=int(priority),
                    dedupe_key=dedupe_key,
                )
                db.add(row)
            await db.commit()
            await db.refresh(row)
            data = event_out(row)
        await _broadcast(user_id, "agent_event", data)
        return data
    except Exception as exc:
        log.warning(f"[agent_events] emit failed {event_type}: {exc}")
        return None


async def _finish_event(row: AgentEvent, status: str, resolution: dict | None = None) -> dict:
    row.status = status
    row.resolution = resolution or {}
    row.resolved_at = datetime.now()
    return event_out(row)


async def resolve_by_dedupe(user_id: int, dedupe_key: str, *, status: str = RESOLVED, resolution: dict | None = None) -> dict | None:
    if not dedupe_key:
        return None
    try:
        async with async_session() as db:
            rows = list((await db.execute(
                select(AgentEvent).where(
                    AgentEvent.user_id == user_id,
                    AgentEvent.dedupe_key == dedupe_key,
                    AgentEvent.status == PENDING,
                )
            )).scalars().all())
            if not rows:
                return None
            data = None
            for row in rows:
                data = await _finish_event(row, status, resolution)
            await db.commit()
        if data:
            await _broadcast(user_id, "agent_event_resolved", data)
        return data
    except Exception as exc:
        log.warning(f"[agent_events] resolve_by_dedupe failed: {exc}")
        return None


async def resolve_by_source(
    user_id: int,
    source: str,
    source_id: str | int,
    *,
    status: str = RESOLVED,
    resolution: dict | None = None,
) -> dict | None:
    try:
        async with async_session() as db:
            rows = list((await db.execute(
                select(AgentEvent).where(
                    AgentEvent.user_id == user_id,
                    AgentEvent.source == source,
                    AgentEvent.source_id == str(source_id),
                    AgentEvent.status == PENDING,
                )
            )).scalars().all())
            if not rows:
                return None
            data = None
            for row in rows:
                data = await _finish_event(row, status, resolution)
            await db.commit()
        if data:
            await _broadcast(user_id, "agent_event_resolved", data)
        return data
    except Exception as exc:
        log.warning(f"[agent_events] resolve_by_source failed: {exc}")
        return None


async def _sync_approvals(user_id: int) -> None:
    """Backfill unified events for approvals created before the event pipeline."""
    try:
        from ai.bots.models import Approval

        async with async_session() as db:
            pending = list((await db.execute(
                select(Approval).where(
                    Approval.user_id == user_id,
                    Approval.status == "pending",
                ).order_by(Approval.id.desc()).limit(50)
            )).scalars().all())
            existing_keys = set((await db.execute(
                select(AgentEvent.dedupe_key).where(
                    AgentEvent.user_id == user_id,
                    AgentEvent.event_type == "approval",
                    AgentEvent.source_id.in_([str(row.id) for row in pending]) if pending else [],
                )
            )).scalars().all()) if pending else set()
            now = datetime.now()
        pending_ids = {str(row.id) for row in pending}
        for row in pending:
            if f"approval:{row.id}" in existing_keys:
                continue
            await emit_event(
                user_id,
                "approval",
                title=f"需要审批 · {row.tool_name}",
                body=row.reason or "工具调用需要你的确认",
                source="approval",
                source_id=row.id,
                run_id=row.run_id,
                payload={
                    "approval_id": row.id,
                    "run_id": row.run_id,
                    "bot_id": row.bot_id,
                    "tool": row.tool_name,
                    "arguments": row.arguments,
                    "risk": row.risk_level,
                    "reason": row.reason or "",
                },
                dedupe_key=f"approval:{row.id}",
                requires_action=True,
                priority=90,
            )
        # Resolve approval events whose underlying approval is no longer pending.
        async with async_session() as db:
            stale = list((await db.execute(
                select(AgentEvent).where(
                    AgentEvent.user_id == user_id,
                    AgentEvent.event_type == "approval",
                    AgentEvent.status == PENDING,
                )
            )).scalars().all())
            for event in stale:
                if event.source_id and event.source_id not in pending_ids:
                    # Leave events that were just emitted by another path for
                    # a different user; here pending_ids is authoritative.
                    approval = None
                    if event.source_id.isdigit():
                        approval = await db.get(Approval, int(event.source_id))
                    if approval is None or approval.status != "pending":
                        await _finish_event(
                            event,
                            RESOLVED,
                            {"approval_status": approval.status if approval is not None else "missing"},
                        )
            await db.commit()
    except Exception as exc:
        log.debug(f"[agent_events] sync approvals failed: {exc}")


async def list_events(user_id: int, *, status: str = "pending", limit: int = 50, event_type: str | None = None) -> dict:
    await _sync_approvals(user_id)
    async with async_session() as db:
        q = select(AgentEvent).where(AgentEvent.user_id == user_id)
        if status != "all":
            q = q.where(AgentEvent.status == status)
        if event_type:
            q = q.where(AgentEvent.event_type == event_type)
        rows = list((await db.execute(
            q.order_by(
                AgentEvent.status.asc(),
                AgentEvent.priority.desc(),
                AgentEvent.id.desc(),
            ).limit(max(1, min(limit, 200)))
        )).scalars().all())
        pending_rows = list((await db.execute(
            select(AgentEvent).where(
                AgentEvent.user_id == user_id,
                AgentEvent.status == PENDING,
            )
        )).scalars().all())
    counts: dict[str, int] = {}
    for row in pending_rows:
        counts[row.event_type] = counts.get(row.event_type, 0) + 1
    return {
        "items": [event_out(row) for row in rows],
        "pending_count": len(pending_rows),
        "counts": counts,
    }


async def pending_count(user_id: int) -> dict:
    await _sync_approvals(user_id)
    async with async_session() as db:
        rows = list((await db.execute(
            select(AgentEvent.event_type).where(
                AgentEvent.user_id == user_id,
                AgentEvent.status == PENDING,
            )
        )).scalars().all())
    counts: dict[str, int] = {}
    for event_type in rows:
        counts[event_type] = counts.get(event_type, 0) + 1
    return {"pending_count": len(rows), "counts": counts}


async def get_event(user_id: int, event_id: int) -> AgentEvent | None:
    async with async_session() as db:
        return (await db.execute(
            select(AgentEvent).where(
                AgentEvent.id == event_id,
                AgentEvent.user_id == user_id,
            )
        )).scalar_one_or_none()


async def act_event(
    user_id: int,
    event_id: int,
    *,
    action: str,
    data: dict | None = None,
) -> dict:
    """Apply a client action to a unified event and route to its source."""
    event = await get_event(user_id, event_id)
    if event is None:
        raise LookupError("Event not found")
    if event.status != PENDING:
        raise RuntimeError("Event already resolved")
    event_type = event.event_type
    payload = event.payload if isinstance(event.payload, dict) else {}
    data = data if isinstance(data, dict) else {}
    result: dict = {"event_id": event.id, "event_type": event_type, "action": action}
    status = RESOLVED
    resolution: dict = {"action": action, "data": data}

    try:
        if event_type == "approval":
            from ai.bots.approvals import apply_approval_decision

            approval_id = int(payload.get("approval_id") or event.source_id or 0)
            if not approval_id:
                raise ValueError("Missing approval id")
            approved = action in ("approve", "allow", "always", "yes")
            remember = action == "always" or bool(data.get("remember"))
            reason = data.get("reason")
            approval = await apply_approval_decision(
                user_id,
                approval_id,
                approved=approved,
                remember=remember,
                reason=reason,
                scope="always",
            )
            result.update({
                "approval_id": approval_id,
                "approved": approved,
                "approval_status": approval.status,
            })
            resolution.update({"approved": approved, "remember": remember, "approval_status": approval.status})

        elif event_type == "permission":
            from core.wschannel.vibecoding import machine_request

            machine_id = str(payload.get("machine_id") or event.machine_id or "")
            session_id = str(payload.get("session_id") or event.session_id or "")
            permission_id = str(payload.get("permission_id") or payload.get("request_id") or "")
            decision = action if action in ("once", "always", "reject") else "reject"
            if not machine_id or not session_id or not permission_id:
                raise ValueError("Permission event is missing machine/session/permission id")
            response = await machine_request(
                user_id,
                machine_id,
                "session.permission.reply",
                {
                    "session_id": session_id,
                    "permission_id": permission_id,
                    "decision": decision,
                },
                timeout=20,
            )
            if response.get("ok") is False:
                raise RuntimeError(str(response.get("error") or "桌面端拒绝请求"))
            result.update({"machine_id": machine_id, "session_id": session_id, "decision": decision})
            resolution.update({"decision": decision})

        elif event_type == "form":
            from core.wschannel.vibecoding import machine_request

            if action in ("cancel", "reject", "dismiss"):
                result.update({"cancelled": True})
                resolution.update({"cancelled": True})
            else:
                machine_id = str(payload.get("machine_id") or event.machine_id or "")
                session_id = str(payload.get("session_id") or event.session_id or "")
                form_id = str(payload.get("form_id") or payload.get("id") or "")
                answer = data.get("answer") if isinstance(data.get("answer"), dict) else data
                if not machine_id or not session_id or not form_id:
                    raise ValueError("Form event is missing machine/session/form id")
                if not isinstance(answer, dict) or not answer:
                    raise ValueError("Form answer is required")
                response = await machine_request(
                    user_id,
                    machine_id,
                    "session.form.reply",
                    {
                        "session_id": session_id,
                        "form_id": form_id,
                        "answer": answer,
                    },
                    timeout=20,
                )
                if response.get("ok") is False:
                    raise RuntimeError(str(response.get("error") or "桌面端拒绝请求"))
                result.update({"machine_id": machine_id, "session_id": session_id, "answer": answer})
                resolution.update({"answer": answer})

        elif event_type in ("task_completed", "task_failed"):
            if action == "dismiss":
                status = DISMISSED
            elif action == "open":
                status = DISMISSED
            result.update({"acknowledged": status == RESOLVED})
            resolution.update({"acknowledged": status == RESOLVED})

        else:
            result.update({"status": status})

        # Persist resolution and notify other viewers.
        async with async_session() as db:
            row = await db.get(AgentEvent, event_id)
            if row is not None and row.status == PENDING:
                await _finish_event(row, status, resolution)
                await db.commit()
                await db.refresh(row)
                event_out_data = event_out(row)
            else:
                event_out_data = None
        if event_out_data:
            await _broadcast(user_id, "agent_event_resolved", event_out_data)
        result["event"] = event_out_data
        return result
    except RuntimeError as exc:
        if "already resolved" in str(exc).lower():
            raise
        raise
