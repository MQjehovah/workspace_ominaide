"""LLM-assisted proactive intelligence over the current situation and memory blocks."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from sqlalchemy import select

from ai.cognition.models import Proposal
from ai.cognition.proposals import create_proposal
from core.config.settings import settings
from core.database.session import async_session
from core.logging import get_logger

log = get_logger(__name__)

OPEN_STATUSES = ("new", "seen", "snoozed", "accepted", "executing")
ALLOWED_KINDS = {"prepare", "reply", "todo", "schedule", "review", "follow_up"}
ALLOWED_ACTIONS = {"create_todo", "create_goal", "open", "link", "none"}

_SYSTEM = (
    "你是用户的主动智能助理。根据用户当前情境（接下来日程、待办、收件箱、最近活动）"
    "和核心记忆块/长期记忆，找出 0-2 件真正值得现在推进、且用户可能忽略的事。"
    "宁缺毋滥：不要重复已有提案，不要泛泛而谈，不要编造不存在的事实，不要打扰用户已知的日程。"
    "优先考虑：会前准备、承诺/跟进即将到期、需要回复的重要消息、跨信息关联发现、计划冲突或空档利用。"
    '只输出 JSON：{"proposals":[{"kind":"prepare|reply|todo|schedule|review|follow_up",'
    '"title":"6-20个字","reason":"具体、可执行的一句话理由","confidence":0.65,'
    '"action":{"kind":"create_todo|create_goal|open|link|none","payload":{...}}}]}。'
    "action.kind 只能是列出的值；create_todo 的 payload 可含 title/description/priority/due_date；"
    "create_goal 的 payload 可含 title/description；open/link 可含 link；没有合适动作时用 none。"
    "confidence 必须如实反映把握程度。"
)


def _norm(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", (text or "").lower())


def _similar(a: str, b: str) -> float:
    na, nb = _norm(a), _norm(b)
    if len(na) < 4 or len(nb) < 4:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def _compact(value, limit: int = 240) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _parse_dt(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


async def _existing_open_titles(user_id: int) -> list[str]:
    async with async_session() as db:
        rows = list((await db.execute(
            select(Proposal.title).where(
                Proposal.user_id == user_id,
                Proposal.status.in_(OPEN_STATUSES),
            ).order_by(Proposal.id.desc()).limit(100)
        )).scalars().all())
    return [str(title or "") for title in rows if str(title or "").strip()]


def _payload(snapshot: dict, blocks: list, existing_titles: list[str]) -> dict:
    now = datetime.now()
    calendar = []
    for event in snapshot.get("calendar") or []:
        when = _parse_dt(event.get("time") or event.get("start_time"))
        if when is not None and when < now - timedelta(hours=1):
            continue
        calendar.append({
            "time": event.get("time") or event.get("start_time"),
            "title": event.get("title"),
            "summary": _compact(event.get("summary")),
        })
    todos = [
        {
            "title": todo.get("title"),
            "due": (todo.get("meta") or {}).get("due"),
            "priority": (todo.get("meta") or {}).get("priority"),
        }
        for todo in (snapshot.get("todos") or [])[:12]
    ]
    recent = [
        {
            "summary": _compact(activity.get("summary"), 200),
            "created_at": activity.get("created_at"),
        }
        for activity in ((snapshot.get("recent") or {}).get("activities") or [])[:15]
    ]
    inbox = snapshot.get("inbox") or {}
    return {
        "now": now.isoformat(timespec="minutes"),
        "day_of_week": now.strftime("%A"),
        "memory_blocks": [
            {
                "title": block.title,
                "type": block.block_type,
                "content": _compact(block.content, 500),
            }
            for block in blocks[:8]
        ],
        "memory": [_compact(item, 200) for item in (snapshot.get("memory") or [])[:10]],
        "calendar": calendar[:10],
        "todos": todos,
        "inbox": {
            "mail_unread": inbox.get("mail_unread", 0),
            "dingtalk_unread": inbox.get("dingtalk_unread", 0),
            "recent_mail": [
                {"from": item.get("from"), "subject": item.get("title"), "summary": _compact(item.get("summary"))}
                for item in (inbox.get("recent_mail") or [])[:5]
            ],
        },
        "recent_activities": recent,
        "existing_open_proposals": existing_titles[:12],
    }


def _clean_action(value) -> dict:
    if not isinstance(value, dict):
        return {"key": "none", "label": "", "kind": "none", "payload": {}}
    kind = str(value.get("kind") or "none")
    if kind not in ALLOWED_ACTIONS:
        kind = "none"
    payload = value.get("payload") if isinstance(value.get("payload"), dict) else {}
    clean: dict = {}
    if kind == "create_todo":
        title = str(payload.get("title") or "").strip()
        if not title:
            return {"key": "none", "label": "", "kind": "none", "payload": {}}
        clean = {"title": title[:200]}
        if payload.get("description"):
            clean["description"] = str(payload["description"])[:500]
        if payload.get("due_date"):
            clean["due_date"] = str(payload["due_date"])[:40]
        try:
            clean["priority"] = max(0, min(int(payload.get("priority") or 1), 3))
        except (TypeError, ValueError):
            clean["priority"] = 1
    elif kind == "create_goal":
        title = str(payload.get("title") or "").strip()
        if not title:
            return {"key": "none", "label": "", "kind": "none", "payload": {}}
        clean = {"title": title[:200]}
        if payload.get("description"):
            clean["description"] = str(payload["description"])[:500]
    elif kind in ("open", "link"):
        link = str(payload.get("link") or payload.get("url") or "").strip()
        if link:
            clean["link"] = link[:500]
    label = {"create_todo": "创建待办", "create_goal": "创建目标", "open": "打开", "link": "查看"}.get(kind, "")
    return {"key": kind, "label": label, "kind": kind, "payload": clean}


async def _llm_proposals(payload: dict) -> list[dict]:
    if not settings.llm_api_key:
        return []
    from ai.llm import llm_json

    result = await llm_json(
        _SYSTEM,
        json.dumps(payload, ensure_ascii=False, default=str)[:14000],
        max_chars=14000,
        max_tokens=1000,
    )
    items = result.get("proposals") if isinstance(result, dict) else None
    return items if isinstance(items, list) else []


async def generate_proactive(
    user_id: int,
    *,
    trigger: str = "idle",
    max_items: int = 2,
) -> dict:
    """Run one proactive intelligence pass and create deduped proposals."""
    from ai.cognition.situation import get_situation
    from ai.memory.blocks import blocks_for_context

    try:
        snapshot = await get_situation(user_id, force=True)
        blocks = await blocks_for_context(user_id, limit=8)
        existing_titles = await _existing_open_titles(user_id)
        payload = _payload(snapshot, blocks, existing_titles)
    except Exception as e:
        log.warning(f"[proactive] snapshot failed user={user_id}: {e}")
        return {"created": 0, "skipped": 0, "error": str(e)[:200]}

    raw_items = await _llm_proposals(payload)
    created = 0
    skipped = 0
    titles: list[str] = []
    for item in raw_items:
        if created >= max_items or not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()[:120]
        reason = str(item.get("reason") or "").strip()[:400]
        if len(title) < 2 or len(reason) < 4:
            skipped += 1
            continue
        try:
            confidence = float(item.get("confidence") or 0)
        except (TypeError, ValueError):
            confidence = 0.0
        if confidence < 0.62:
            skipped += 1
            continue
        if any(_similar(title, old) >= 0.72 for old in existing_titles):
            skipped += 1
            continue
        kind = str(item.get("kind") or "follow_up")
        if kind not in ALLOWED_KINDS:
            kind = "follow_up"
        action = _clean_action(item.get("action"))
        try:
            await create_proposal(
                user_id,
                kind=kind,
                title=title,
                reason=reason,
                evidence={
                    "source": "proactive",
                    "trigger": trigger,
                    "generated_at": datetime.now().isoformat(timespec="seconds"),
                },
                confidence=max(0.0, min(confidence, 1.0)),
                actions=[action],
                channel="now",
                source="proactive",
                quality_score=max(0.0, min(confidence, 1.0)),
                dedupe_key=f"proactive:{_norm(title)[:120]}:{kind}",
                expires_at=datetime.now() + timedelta(days=7),
            )
            existing_titles.append(title)
            titles.append(title)
            created += 1
        except Exception as e:
            log.warning(f"[proactive] create failed user={user_id}: {e}")
            skipped += 1
    return {"created": created, "skipped": skipped, "titles": titles, "trigger": trigger}
