"""Central approval decision logic shared by REST, agent events and other callers."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from ai.bots import runner
from ai.bots.models import Approval, Run
from core.database.session import async_session
from core.logging import get_logger

log = get_logger(__name__)


class ApprovalNotFound(Exception):
    pass


class ApprovalAlreadyDecided(Exception):
    pass


async def apply_approval_decision(
    user_id: int,
    approval_id: int,
    *,
    approved: bool,
    remember: bool = False,
    reason: str | None = None,
    scope: str = "always",
) -> Approval:
    run_id = None
    async with async_session() as db:
        approval = (
            await db.execute(
                select(Approval).where(
                    Approval.id == approval_id,
                    Approval.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if approval is None:
            raise ApprovalNotFound("Approval not found")
        if approval.status != "pending":
            raise ApprovalAlreadyDecided("Approval already decided")

        approval.status = "approved" if approved else "denied"
        approval.reason = reason
        approval.decided_at = datetime.utcnow()

        run = (
            await db.execute(select(Run).where(Run.id == approval.run_id))
        ).scalar_one_or_none()

        if approved and remember:
            from ai.cognition.models import CapabilityGrant

            chosen_scope = scope if scope in ("once", "goal", "session", "day", "always") else "always"
            expires_at = None
            if chosen_scope == "once":
                expires_at = datetime.utcnow() + timedelta(minutes=5)
            elif chosen_scope == "day":
                expires_at = datetime.utcnow() + timedelta(days=1)
            grant_scope = {}
            if run is not None:
                if chosen_scope == "goal":
                    grant_scope["goal_id"] = run.goal_id
                elif chosen_scope == "session":
                    grant_scope["session_id"] = run.session_id
            db.add(CapabilityGrant(
                user_id=user_id,
                bot_id=approval.bot_id,
                capability_key=(approval.capability_key or approval.tool_name)[:160],
                decision="allow",
                scope=chosen_scope,
                constraints={"approval_id": approval.id},
                expires_at=expires_at,
                **grant_scope,
            ))

        if run is not None and run.status in ("waiting_approval", "queued"):
            run.status = "queued"
            run_id = run.id

        try:
            from activities.preview import preview_arguments
            from core.events.bus import record_event

            await record_event(
                db, user_id, "approval.decided", "approval", approval.id,
                f"{'批准' if approved else '拒绝'}工具调用：{approval.tool_name}",
                {
                    "approval_id": approval.id,
                    "run_id": approval.run_id,
                    "bot_id": approval.bot_id,
                    "tool_name": approval.tool_name,
                    "risk_level": approval.risk_level,
                    "approved": approved,
                    "remember": bool(remember),
                    "reason": reason,
                    "arguments_preview": preview_arguments(approval.arguments),
                },
            )
        except Exception as exc:
            log.warning(f"[approvals] activity record failed: {exc}")

        await db.commit()
        await db.refresh(approval)

    if run_id is not None:
        runner.enqueue_run(run_id)
    try:
        from core.wschannel.hub import host_channel

        await host_channel.broadcast(
            user_id,
            "approvals",
            {
                "type": "approval_decided",
                "approval_id": approval.id,
                "run_id": approval.run_id,
                "status": approval.status,
                "approved": bool(approved),
                "remember": bool(remember),
            },
        )
    except Exception as exc:
        log.warning(f"[approvals] decision broadcast failed: {exc}")
    try:
        from ai.agent_events.service import resolve_by_source

        await resolve_by_source(
            user_id,
            "approval",
            approval.id,
            resolution={
                "approved": bool(approved),
                "remember": bool(remember),
                "approval_status": approval.status,
            },
        )
    except Exception as exc:
        log.debug(f"[approvals] event resolve failed: {exc}")
    return approval
