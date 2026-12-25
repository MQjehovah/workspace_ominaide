"""Deep research pipeline.

Plan -> multi-source web search + page reading + personal note retrieval ->
cited synthesis -> optional save to notes.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime

from sqlalchemy import delete, select

from ai.llm import llm_json
from ai.llm.clients import get_openai_client
from ai.llm.usage import tracked_create
from ai.research.models import ResearchTask
from core.config.settings import settings
from core.database.session import async_session
from core.logging import get_logger

log = get_logger(__name__)

DEPTH_CONFIG = {
    "quick": {"questions": 3, "sources": 4, "results": 4},
    "standard": {"questions": 5, "sources": 6, "results": 5},
    "deep": {"questions": 7, "sources": 10, "results": 6},
}

_PLAN_SYSTEM = (
    "你是研究规划助手。把用户的研究问题拆解成 3-7 个互补、具体、可检索的子问题，"
    "覆盖核心概念、现状/数据、案例、风险与不同观点。"
    '只输出 JSON：{"sub_questions":["..."]}。'
)

_REPORT_SYSTEM = (
    "你是严谨的研究分析助手。请仅依据给定资料（网页与用户笔记）撰写中文 Markdown 研究报告。"
    "结构要求：\n"
    "# 研究主题\n"
    "## 摘要\n（3-5句核心结论）\n"
    "## 关键发现\n（分点，每条给出来源编号引用，如 [1]）\n"
    "## 详细分析\n（按子问题展开，对比不同来源、指出分歧与证据强弱）\n"
    "## 风险与不确定性\n"
    "## 建议下一步\n"
    "## 参考来源\n（按 [编号] 标题 - URL 列出；笔记来源注明 [笔记 #id]）\n"
    "禁止编造来源或 URL；资料不足时明确说明。引用编号必须来自给定资料。"
)


def task_out(row: ResearchTask) -> dict:
    return {
        "id": row.id,
        "query": row.query,
        "depth": row.depth,
        "status": row.status,
        "progress": row.progress,
        "stage": row.stage,
        "plan": row.plan or [],
        "sources": row.sources or [],
        "report": row.report or "",
        "save_note": bool(row.save_note) if row.save_note is not None else True,
        "note_id": row.note_id,
        "error": row.error,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _update_task(task_id: int, **values) -> None:
    async with async_session() as db:
        row = await db.get(ResearchTask, task_id)
        if row is None:
            return
        for key, value in values.items():
            if value is not None or key in ("error", "plan", "sources", "report", "note_id", "stage", "started_at", "finished_at"):
                setattr(row, key, value)
        await db.commit()


async def _is_cancelled(task_id: int) -> bool:
    async with async_session() as db:
        row = await db.get(ResearchTask, task_id)
        return row is None or row.status == "cancelled"


async def create_task(user_id: int, query: str, depth: str = "standard", save_note: bool = True) -> ResearchTask:
    depth = depth if depth in DEPTH_CONFIG else "standard"
    async with async_session() as db:
        row = ResearchTask(
            user_id=user_id,
            query=query.strip()[:500],
            depth=depth,
            status="queued",
            progress=0,
            stage="排队中",
            plan=[],
            sources=[],
            save_note=bool(save_note),
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return row


async def list_tasks(user_id: int, limit: int = 30) -> list[ResearchTask]:
    async with async_session() as db:
        rows = list((await db.execute(
            select(ResearchTask)
            .where(ResearchTask.user_id == user_id)
            .order_by(ResearchTask.id.desc())
            .limit(max(1, min(limit, 100)))
        )).scalars().all())
    return rows


async def get_task(user_id: int, task_id: int) -> ResearchTask | None:
    async with async_session() as db:
        return (await db.execute(
            select(ResearchTask).where(
                ResearchTask.id == task_id,
                ResearchTask.user_id == user_id,
            )
        )).scalar_one_or_none()


async def cancel_task(user_id: int, task_id: int) -> ResearchTask | None:
    async with async_session() as db:
        row = (await db.execute(
            select(ResearchTask).where(
                ResearchTask.id == task_id,
                ResearchTask.user_id == user_id,
            )
        )).scalar_one_or_none()
        if row is None:
            return None
        if row.status in ("queued", "running"):
            row.status = "cancelled"
            row.stage = "已取消"
            row.finished_at = datetime.now()
            await db.commit()
            await db.refresh(row)
        return row


async def delete_task(user_id: int, task_id: int) -> bool:
    async with async_session() as db:
        row = (await db.execute(
            select(ResearchTask).where(
                ResearchTask.id == task_id,
                ResearchTask.user_id == user_id,
            )
        )).scalar_one_or_none()
        if row is None:
            return False
        if row.status == "running":
            row.status = "cancelled"
            await db.commit()
            return True
        await db.execute(delete(ResearchTask).where(ResearchTask.id == task_id))
        await db.commit()
        return True


async def _plan_questions(query: str, count: int) -> list[str]:
    result = await llm_json(
        _PLAN_SYSTEM,
        json.dumps({"query": query, "sub_question_count": count}, ensure_ascii=False),
        max_chars=4000,
        max_tokens=500,
    )
    items = result.get("sub_questions") if isinstance(result, dict) else None
    questions: list[str] = []
    if isinstance(items, list):
        for item in items:
            text = str(item or "").strip()
            if len(text) >= 4 and text not in questions:
                questions.append(text[:200])
    if not questions:
        questions = [query]
    return questions[:count]


async def _internal_notes(user_id: int, query: str, limit: int = 4) -> list[dict]:
    try:
        from plugins.notes.backend.rag import ensure_indexed, hybrid_search

        await ensure_indexed(user_id)
        async with async_session() as db:
            hits = await hybrid_search(db, user_id, query, top_k=limit)
        out = []
        for hit in hits[:limit]:
            content = str(hit.get("content") or hit.get("context") or "").strip()
            title = str(hit.get("title") or "").strip()
            note_id = hit.get("note_id")
            if not content and not title:
                continue
            out.append({
                "type": "note",
                "note_id": note_id,
                "title": title or f"笔记 #{note_id}",
                "url": f"/notes/{note_id}" if note_id else "/notes",
                "snippet": " ".join(content.split())[:300],
                "content": content[:1800],
            })
        return out
    except Exception as e:
        log.warning(f"[research] internal notes search failed: {e}")
        return []


async def _fetch_sources(task_id: int, user_id: int, questions: list[str], cfg: dict) -> tuple[list[dict], list[dict]]:
    from ai.mcp.tools.web import search_web_results, web_fetch

    sem = asyncio.Semaphore(4)
    seen_urls: set[str] = set()
    raw_results: list[dict] = []
    for idx, question in enumerate(questions):
        try:
            results = await search_web_results(
                question,
                max_results=int(cfg.get("results") or 5),
            )
        except Exception as e:
            log.warning(f"[research] search failed q={question[:40]}: {e}")
            results = []
        for item in results:
            url = str(item.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            raw_results.append({
                "question": question,
                "question_index": idx,
                "title": str(item.get("title") or "").strip()[:200],
                "url": url,
                "snippet": str(item.get("snippet") or "").strip()[:400],
                "site": str(item.get("site") or "").strip()[:120],
            })

    targets = raw_results[: max(1, int(cfg.get("sources") or 6))]

    async def fetch_one(item: dict) -> dict:
        async with sem:
            if await _is_cancelled(task_id):
                return {**item, "content": item.get("snippet") or ""}
            try:
                resp = await web_fetch(user_id, {
                    "url": item["url"],
                    "max_chars": int(settings.research_fetch_chars or 6000),
                })
                text = ""
                if getattr(resp, "content", None):
                    text = "\n".join(
                        str(getattr(part, "text", "") or "") for part in resp.content
                    ).strip()
                if getattr(resp, "isError", False) or not text:
                    text = item.get("snippet") or ""
                # Drop the URL/标题 header emitted by web_fetch.
                lines = text.splitlines()
                body_lines = []
                for line in lines:
                    if line.startswith("URL: ") or line.startswith("标题: "):
                        continue
                    body_lines.append(line)
                body = "\n".join(body_lines).strip()
                return {**item, "content": (body or item.get("snippet") or "")[:6000]}
            except Exception:
                return {**item, "content": item.get("snippet") or ""}

    sources = await asyncio.gather(*(fetch_one(item) for item in targets)) if targets else []
    return list(sources), raw_results


async def _synthesize(query: str, questions: list[str], sources: list[dict], notes: list[dict]) -> str:
    if not settings.llm_api_key:
        raise RuntimeError("LLM API key not configured")
    lines = [
        f"研究问题：{query}",
        "子问题：",
        *[f"- {q}" for q in questions],
        "",
        "可引用资料（引用时使用编号）：",
    ]
    all_sources = []
    for idx, source in enumerate([*sources, *notes], start=1):
        source["_ref"] = idx
        all_sources.append(source)
        lines.append(f"[{idx}] {source.get('title') or '未命名来源'}")
        if source.get("type") == "note":
            lines.append(f"    来源：用户笔记 #{source.get('note_id')}")
        else:
            lines.append(f"    URL：{source.get('url')}")
        snippet = str(source.get("content") or source.get("snippet") or "").strip()
        if snippet:
            lines.append("    正文摘录：")
            lines.append(snippet[:2200])
        lines.append("")
    prompt = "\n".join(lines)[:24000]
    client = get_openai_client(settings.llm_base_url, settings.llm_api_key)
    resp = await tracked_create(
        client,
        model=settings.llm_model,
        messages=[
            {"role": "system", "content": _REPORT_SYSTEM},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
        max_tokens=2600,
    )
    report = (resp.choices[0].message.content or "").strip()
    if not report:
        raise RuntimeError("Empty research report")
    # Guarantee a complete source list even if the model omitted it.
    if "参考来源" not in report:
        report += "\n\n## 参考来源\n"
        for source in all_sources:
            if source.get("type") == "note":
                report += f"\n[{source['_ref']}] {source.get('title')}（笔记 #{source.get('note_id')}）"
            else:
                report += f"\n[{source['_ref']}] {source.get('title')} - {source.get('url')}"
    # Store back clean public source rows.
    for source in all_sources:
        source["ref"] = source.pop("_ref")
    return report


def _fallback_report(query: str, questions: list[str], sources: list[dict], notes: list[dict]) -> str:
    lines = [f"# {query}", "", "## 摘要", "已完成多源检索，自动综合暂不可用，以下为检索到的资料摘要。", "", "## 检索到的资料"]
    ref = 1
    for source in [*sources, *notes]:
        title = source.get("title") or "未命名来源"
        url = source.get("url") or ""
        snippet = " ".join(str(source.get("content") or source.get("snippet") or "").split())
        lines.append(f"- [{ref}] {title}：{snippet[:260]}")
        ref += 1
    lines.extend(["", "## 子问题"])
    lines.extend(f"- {q}" for q in questions)
    lines.append("\n## 参考来源")
    ref = 1
    for source in [*sources, *notes]:
        if source.get("type") == "note":
            lines.append(f"[{ref}] {source.get('title')}（笔记 #{source.get('note_id')}）")
        else:
            lines.append(f"[{ref}] {source.get('title')} - {source.get('url')}")
        ref += 1
    return "\n".join(lines)


async def _save_report_note(user_id: int, title: str, content: str) -> int | None:
    try:
        from plugins.notes.backend import service as notes_service
        from plugins.notes.backend.schemas import NoteCreate

        async with async_session() as db:
            note = await notes_service.create_note(
                db,
                user_id,
                NoteCreate(title=title[:200], content=content, icon="🔎"),
            )
            await db.commit()
            return note.id
    except Exception as e:
        log.warning(f"[research] save note failed: {e}")
        return None


async def run_research(task_id: int) -> dict:
    async with async_session() as db:
        row = await db.get(ResearchTask, task_id)
        if row is None or row.status in ("cancelled", "done", "failed"):
            return {"skipped": True}
        user_id = row.user_id
        query = row.query
        depth = row.depth or "standard"
        save_note = bool(row.save_note) if row.save_note is not None else True
        row.status = "running"
        row.stage = "拆解研究问题"
        row.progress = 5
        row.started_at = datetime.now()
        row.plan = []
        await db.commit()

    cfg = DEPTH_CONFIG.get(depth, DEPTH_CONFIG["standard"])
    try:
        if await _is_cancelled(task_id):
            return {"cancelled": True}
        questions = await _plan_questions(query, int(cfg["questions"]))
        await _update_task(task_id, plan=questions, stage="检索网页与笔记", progress=15)
        if await _is_cancelled(task_id):
            return {"cancelled": True}

        notes, sources = await asyncio.gather(
            _internal_notes(user_id, query, limit=4),
            _fetch_sources(task_id, user_id, questions, cfg),
        )
        web_sources, _raw = sources
        if await _is_cancelled(task_id):
            return {"cancelled": True}

        public_web = [
            {
                "type": "web",
                "title": item.get("title") or item.get("url"),
                "url": item.get("url"),
                "snippet": item.get("snippet") or "",
                "site": item.get("site") or "",
                "question": item.get("question") or "",
            }
            for item in web_sources
        ]
        public_notes = [
            {
                "type": "note",
                "note_id": item.get("note_id"),
                "title": item.get("title") or "",
                "url": item.get("url") or "/notes",
                "snippet": item.get("snippet") or "",
            }
            for item in notes
        ]

        await _update_task(
            task_id,
            sources=[*public_web, *public_notes],
            stage="综合分析并撰写报告",
            progress=65,
        )
        if await _is_cancelled(task_id):
            return {"cancelled": True}

        try:
            report = await _synthesize(query, questions, web_sources, notes)
        except Exception as e:
            log.warning(f"[research] synthesis failed task={task_id}: {e}")
            report = _fallback_report(query, questions, web_sources, notes)

        if await _is_cancelled(task_id):
            return {"cancelled": True}
        note_id = None
        if save_note:
            note_id = await _save_report_note(user_id, f"研究：{query[:80]}", report)
        await _update_task(
            task_id,
            status="done",
            progress=100,
            stage="已完成",
            report=report,
            note_id=note_id,
            sources=[*public_web, *public_notes],
            finished_at=datetime.now(),
        )
        return {"research_id": task_id, "sources": len(public_web) + len(public_notes), "note_id": note_id}
    except Exception as e:
        await _update_task(
            task_id,
            status="failed",
            stage="失败",
            error=str(e)[:1000],
            finished_at=datetime.now(),
        )
        raise
