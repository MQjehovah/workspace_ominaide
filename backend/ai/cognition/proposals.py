"""Proposal lifecycle and action execution."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import func, select, update

from ai.cognition.models import Proposal, ProposalFeedback
from core.database.session import async_session
from core.logging import get_logger

log = get_logger(__name__)

OPEN_STATUSES = ("new", "seen", "snoozed")
_NON_WORD = re.compile(r"[\s\W_]+", re.UNICODE)


def _normalize_title(value: str | None) -> str:
    return _NON_WORD.sub("", (value or "").lower())


def _similarity(left: str | None, right: str | None) -> float:
    a = _normalize_title(left)
    b = _normalize_title(right)
    if len(a) < 6 or len(b) < 6:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _normalize_actions(
    actions: list[dict] | None = None,
    action: dict | None = None,
) -> list[dict]:
    raw = actions if isinstance(actions, list) else []
    if not raw and isinstance(action, dict):
        raw = [action]
    normalized: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or item.get("type") or "none")[:40]
        payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        normalized.append({
            "key": str(item.get("key") or kind)[:60],
            "label": str(item.get("label") or "")[:80],
            "kind": kind,
            "payload": payload,
        })
    return normalized


def _primary(actions: list[dict] | None) -> dict | None:
    return actions[0] if actions else None


def _feedback_thread(row: Proposal) -> list[dict]:
    feedback = row.feedback if isinstance(row.feedback, dict) else {}
    thread = feedback.get("thread") if isinstance(feedback, dict) else None
    if not isinstance(thread, list):
        return []
    return [item for item in thread if isinstance(item, dict)]


def _out(row: Proposal) -> dict:
    actions = row.actions if isinstance(row.actions, list) else []
    return {
        "id": row.id,
        "user_id": row.user_id,
        "bot_id": row.bot_id,
        "kind": row.kind,
        "title": row.title,
        "reason": row.reason,
        "evidence": row.evidence,
        "confidence": row.confidence,
        "actions": actions,
        "primary_action": _primary(actions),
        "status": row.status,
        "channel": row.channel,
        "source": getattr(row, "source", "activity") or "activity",
        "quality_score": float(getattr(row, "quality_score", 0.0) or 0.0),
        "dedupe_key": row.dedupe_key,
        "expires_at": row.expires_at,
        "snooze_until": row.snooze_until,
        "goal_id": row.goal_id,
        "feedback": row.feedback,
        "thread": _feedback_thread(row),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _apply_update(
    row: Proposal,
    *,
    title: str,
    reason: str | None,
    evidence: dict | None,
    confidence: float,
    actions: list[dict],
    channel: str,
    source: str,
    quality_score: float,
    expires_at: datetime | None,
) -> None:
    row.title = title[:200]
    row.reason = (reason or "")[:500] or None
    row.evidence = evidence
    row.confidence = max(float(row.confidence or 0), float(confidence))
    row.actions = actions
    row.channel = channel
    row.source = source[:20]
    row.quality_score = max(
        float(getattr(row, "quality_score", 0.0) or 0.0),
        float(quality_score or 0.0),
    )
    row.expires_at = expires_at


async def create_proposal(
    user_id: int,
    *,
    bot_id: int | None = None,
    kind: str = "follow_up",
    title: str,
    reason: str | None = None,
    evidence: dict | None = None,
    confidence: float = 0.5,
    actions: list[dict] | None = None,
    action: dict | None = None,
    channel: str = "now",
    source: str = "activity",
    quality_score: float = 0.0,
    dedupe_key: str | None = None,
    expires_at: datetime | None = None,
) -> Proposal:
    normalized = _normalize_actions(actions, action)
    async with async_session() as db:
        from ai.cognition.interruptions import decide_channel

        channel, interruption = await decide_channel(db, user_id, channel)
        if interruption:
            evidence = {**(evidence or {}), "interruption": interruption}
        if dedupe_key:
            existing = (
                await db.execute(
                    select(Proposal).where(
                        Proposal.user_id == user_id,
                        Proposal.dedupe_key == dedupe_key,
                        Proposal.status.in_(OPEN_STATUSES),
                    ).order_by(Proposal.id.desc()).limit(1)
                )
            ).scalar_one_or_none()
            if existing is not None:
                _apply_update(
                    existing,
                    title=title,
                    reason=reason,
                    evidence=evidence,
                    confidence=confidence,
                    actions=normalized,
                    channel=channel,
                    source=source,
                    quality_score=quality_score,
                    expires_at=expires_at,
                )
                await db.commit()
                await db.refresh(existing)
                return existing

        # Semantic dedupe: merge near-identical open proposals even when the
        # caller cannot supply a stable dedupe_key.
        recent = list(
            (await db.execute(
                select(Proposal)
                .where(
                    Proposal.user_id == user_id,
                    Proposal.kind == kind[:24],
                    Proposal.status.in_(OPEN_STATUSES),
                    Proposal.created_at >= datetime.now() - timedelta(days=7),
                )
                .order_by(Proposal.id.desc())
                .limit(20)
            )).scalars().all()
        )
        for existing in recent:
            if source == "memory":
                continue
            if _similarity(existing.title, title) >= 0.86:
                _apply_update(
                    existing,
                    title=title,
                    reason=reason,
                    evidence=evidence,
                    confidence=confidence,
                    actions=normalized,
                    channel=channel,
                    source=source,
                    quality_score=quality_score,
                    expires_at=expires_at,
                )
                await db.commit()
                await db.refresh(existing)
                return existing

        row = Proposal(
            user_id=user_id,
            bot_id=bot_id,
            kind=kind[:24],
            title=title[:200],
            reason=(reason or "")[:500] or None,
            evidence=evidence,
            confidence=float(confidence),
            actions=normalized,
            status="new",
            channel=channel,
            source=source[:20],
            quality_score=float(quality_score or 0.0),
            dedupe_key=dedupe_key,
            expires_at=expires_at,
        )
        db.add(row)
        await db.flush()
        if channel in ("notification", "voice"):
            try:
                from plugins.notifications.backend.service import create_notification

                await create_notification(
                    db,
                    user_id,
                    title[:200],
                    (reason or "")[:500] or None,
                    "proposal",
                    "/proposals",
                    actions=[
                        {"key": "accept", "label": "接受", "kind": "proposal_accept", "proposal_id": row.id},
                        {"key": "dismiss", "label": "忽略", "kind": "proposal_dismiss", "proposal_id": row.id},
                    ],
                    dedupe_key=dedupe_key or f"proposal:{row.id}",
                )
            except Exception as exc:
                log.warning(f"[proposal] notification failed: {exc}")
        await db.commit()
        await db.refresh(row)
        return row


async def expire_old(user_id: int) -> None:
    async with async_session() as db:
        await db.execute(
            update(Proposal)
            .where(
                Proposal.user_id == user_id,
                Proposal.status.in_(OPEN_STATUSES),
                Proposal.expires_at.is_not(None),
                Proposal.expires_at < datetime.now(),
            )
            .values(status="expired")
        )
        await db.commit()


async def _feedback_weights(db, user_id: int) -> dict[str, float]:
    """Per-kind preference from the last 90 days of feedback."""
    cutoff = datetime.now() - timedelta(days=90)
    rows = list((await db.execute(
        select(Proposal.kind, ProposalFeedback.action, func.count())
        .join(Proposal, Proposal.id == ProposalFeedback.proposal_id)
        .where(
            ProposalFeedback.user_id == user_id,
            ProposalFeedback.created_at >= cutoff,
        )
        .group_by(Proposal.kind, ProposalFeedback.action)
    )).all())
    stats: dict[str, list[int]] = {}
    for kind, action, count in rows:
        bucket = stats.setdefault(str(kind), [0, 0])
        bucket[0] += int(count)
        if action in ("accept", "execute"):
            bucket[1] += int(count)
    return {
        kind: (positive + 1) / (total + 2) - 0.5
        for kind, (total, positive) in stats.items()
    }


async def list_proposals(
    user_id: int,
    *,
    status: str = "new",
    limit: int = 20,
) -> list[dict]:
    await expire_old(user_id)
    async with async_session() as db:
        weights = await _feedback_weights(db, user_id)
        q = select(Proposal).where(Proposal.user_id == user_id)
        if status == "open":
            q = q.where(Proposal.status.in_(OPEN_STATUSES))
        elif status and status != "all":
            q = q.where(Proposal.status == status)
        rows = list(
            (await db.execute(
                q.order_by(Proposal.created_at.desc(), Proposal.id.desc())
                .limit(max(1, min(limit * 3, 200)))
            )).scalars().all()
        )

    now = datetime.now()

    def score(row: Proposal) -> float:
        age_hours = max(
            0.0,
            (now - (row.created_at or now)).total_seconds() / 3600,
        )
        recency = max(0.0, 1.0 - age_hours / 72)
        return (
            float(row.confidence or 0.5) * 0.6
            + weights.get(str(row.kind), 0.0) * 0.3
            + recency * 0.1
            + (0.05 if row.status == "new" else 0.0)
        )

    rows.sort(key=score, reverse=True)
    return [_out(row) for row in rows[: max(1, min(limit, 100))]]


async def get_proposal(user_id: int, proposal_id: int) -> dict | None:
    async with async_session() as db:
        row = (
            await db.execute(
                select(Proposal).where(
                    Proposal.id == proposal_id,
                    Proposal.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        return _out(row) if row is not None else None


async def _execute_action(
    db,
    user_id: int,
    row: Proposal,
    action: dict,
) -> dict:
    kind = str(action.get("kind") or "")
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}

    if kind == "create_todo":
        from plugins.todo.backend.schemas import TodoCreate
        from plugins.todo.backend.service import create_todo

        todo = await create_todo(
            db,
            user_id,
            TodoCreate(
                title=str(payload.get("title") or row.title)[:200],
                description=str(payload.get("description") or row.reason or "")[:500] or None,
                priority=int(payload.get("priority") or 1),
                due_date=payload.get("due_date"),
            ),
        )
        return {"action": kind, "status": "executed", "todo_id": todo.id}

    if kind == "create_goal":
        from ai.cognition.models import Goal

        goal = Goal(
            user_id=user_id,
            bot_id=row.bot_id,
            title=str(payload.get("title") or row.title)[:200],
            description=str(payload.get("description") or row.reason or ""),
            status="draft",
            priority=int(payload.get("priority") or 50),
            context={"proposal_id": row.id, **(payload.get("context") or {})},
            success_criteria=payload.get("success_criteria"),
            created_by="proposal",
        )
        db.add(goal)
        await db.flush()
        return {"action": kind, "status": "executed", "goal_id": goal.id}

    if kind in ("link", "open", "none", ""):
        result = {"action": kind or "none", "status": "accepted"}
        link = payload.get("link") or payload.get("url")
        if link:
            result["link"] = str(link)[:500]
        return result

    # Other action kinds are recorded but not auto-executed in this phase.
    return {"action": kind, "status": "accepted", "note": "action kind not executed"}


async def act_proposal(
    user_id: int,
    proposal_id: int,
    *,
    action: str,
    snooze_minutes: int = 60,
) -> dict | None:
    async with async_session() as db:
        row = (
            await db.execute(
                select(Proposal).where(
                    Proposal.id == proposal_id,
                    Proposal.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return None

        now = datetime.now()
        result: dict[str, Any] = {"proposal_id": proposal_id}

        if action == "seen":
            if row.status == "new":
                row.status = "seen"
            result.update(status=row.status, action=action)
        elif action == "dismiss":
            row.status = "dismissed"
            result.update(status=row.status, action=action)
        elif action == "snooze":
            row.status = "snoozed"
            row.snooze_until = now + timedelta(minutes=max(5, int(snooze_minutes)))
            result.update(status=row.status, action=action, snooze_until=row.snooze_until)
        elif action in ("accept", "execute"):
            row.status = "accepted"
            actions = row.actions if isinstance(row.actions, list) else []
            primary = _primary(actions)
            if primary:
                executed = await _execute_action(db, user_id, row, primary)
                result.update(executed)
                if executed.get("status") == "executed":
                    row.status = "executed"
                else:
                    result["status"] = row.status
            else:
                from ai.cognition.models import Goal

                goal = Goal(
                    user_id=user_id,
                    bot_id=row.bot_id,
                    title=row.title,
                    description=row.reason,
                    status="draft",
                    context={"proposal_id": row.id},
                    created_by="proposal",
                )
                db.add(goal)
                await db.flush()
                result.update(status=row.status, action="create_goal", goal_id=goal.id)
            if action == "execute":
                result["requested"] = "execute"
        else:
            return None

        row.feedback = {
            **(row.feedback or {}),
            "last_action": action,
            "acted_at": now.isoformat(timespec="seconds"),
        }
        db.add(ProposalFeedback(
            proposal_id=row.id,
            user_id=user_id,
            action=action,
            note=None,
        ))
        await db.commit()
        await db.refresh(row)
        result["status"] = row.status
        return result

def _proposal_context(row: Proposal) -> str:
    actions = row.actions if isinstance(row.actions, list) else []
    action_lines = []
    for action in actions[:6]:
        if not isinstance(action, dict):
            continue
        label = action.get("label") or action.get("kind") or action.get("key")
        kind = action.get("kind") or ""
        payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
        detail = ""
        if payload:
            try:
                detail = " " + json.dumps(payload, ensure_ascii=False)[:300]
            except Exception:
                detail = ""
        action_lines.append(f"- {label}（{kind}）{detail}")
    evidence = row.evidence if isinstance(row.evidence, dict) else {}
    evidence_text = ""
    if evidence:
        try:
            evidence_text = json.dumps(evidence, ensure_ascii=False)[:1500]
        except Exception:
            evidence_text = str(evidence)[:1500]
    lines = [
        "用户正在「提案」卡片下直接回复你，请你根据提案内容和用户回复直接处理。",
        "如果系统工具可以完成用户意图，请直接调用工具执行；需要补充信息时简洁追问；不需要工具时直接给出明确答复。",
        f"提案标题：{row.title}",
        f"提案类型：{row.kind}；来源：{getattr(row, 'source', 'activity') or 'activity'}；当前状态：{row.status}",
    ]
    if row.reason:
        lines.append(f"提案原因：{row.reason}")
    if evidence_text:
        lines.append(f"提案证据：{evidence_text}")
    if action_lines:
        lines.append("建议动作：\n" + "\n".join(action_lines))
    return "\n".join(lines)[:6000]


async def reply_proposal(
    user_id: int,
    proposal_id: int,
    *,
    message: str,
    bot_id: int | None = None,
    client_kind: str = "web",
) -> dict | None:
    """Let the user reply directly under a proposal and have the assistant handle it."""
    from ai.agent.loop import run_agent
    from ai.bots.context import (
        reset_current_bot_id,
        reset_current_client_kind,
        reset_current_session_id,
        set_current_bot_id,
        set_current_client_kind,
        set_current_session_id,
    )
    from ai.bots.registry import get_active_bot
    from core.config.settings import settings
    from plugins.chat.backend.router import build_messages
    from plugins.chat.backend.schemas import ChatMessage, ChatRequest

    async with async_session() as db:
        row = (
            await db.execute(
                select(Proposal).where(
                    Proposal.id == proposal_id,
                    Proposal.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        thread = _feedback_thread(row)
        history = [
            {
                "role": str(item.get("role") or "user"),
                "content": str(item.get("content") or ""),
            }
            for item in thread[-20:]
            if str(item.get("content") or "").strip()
        ]
        proposal_context = _proposal_context(row)
        row_id = row.id
        proposal_bot_id = row.bot_id

    bot = await get_active_bot(user_id, bot_id or proposal_bot_id)
    session_id = f"proposal-{row_id}"
    req = ChatRequest(
        message=message.strip(),
        history=[ChatMessage(**item) for item in history],
        session_id=session_id,
        bot_id=bot.id,
        client_kind=client_kind,
    )
    bot_token = set_current_bot_id(bot.id)
    session_token = set_current_session_id(session_id)
    client_token = set_current_client_kind(client_kind or "web")
    try:
        messages = await build_messages(
            req,
            user_id,
            bot=bot,
            extra_system=proposal_context,
        )
        reply = await run_agent(
            user_id,
            messages,
            tools_filter=bot.allowed_tools,
            max_turns=bot.max_turns or 60,
            model=bot.model,
            temperature=bot.temperature if bot.temperature is not None else 0.7,
            bot=bot,
            session_id=session_id,
        )
    finally:
        reset_current_client_kind(client_token)
        reset_current_session_id(session_token)
        reset_current_bot_id(bot_token)

    now = datetime.now()
    async with async_session() as db:
        row = (
            await db.execute(
                select(Proposal).where(
                    Proposal.id == row_id,
                    Proposal.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        feedback = dict(row.feedback) if isinstance(row.feedback, dict) else {}
        thread = _feedback_thread(row)
        stamp = now.isoformat(timespec="seconds")
        thread.append({
            "role": "user",
            "content": message.strip(),
            "created_at": stamp,
        })
        thread.append({
            "role": "assistant",
            "content": reply or "（无回复）",
            "created_at": stamp,
        })
        feedback.update({
            "thread": thread[-40:],
            "last_action": "reply",
            "replied_at": stamp,
        })
        row.feedback = feedback
        # Replying is a handling flow, not a comment thread: once the assistant
        # has answered/executed the request, move the proposal out of pending.
        if row.status not in ("dismissed", "expired"):
            awaiting_approval = "需要你确认" in (reply or "")
            row.status = "accepted" if awaiting_approval else "executed"
        db.add(ProposalFeedback(
            proposal_id=row.id,
            user_id=user_id,
            action="reply",
            note=message.strip()[:500],
        ))
        await db.commit()
        await db.refresh(row)
        return {
            "reply": reply or "",
            "proposal": _out(row),
            "thread": _feedback_thread(row),
        }

