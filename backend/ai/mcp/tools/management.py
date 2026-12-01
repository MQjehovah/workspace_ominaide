"""CRUD and management tools for the assistant.

These complement the existing create/read tools with update/delete/manage
operations. Handlers import plugin services lazily so startup order stays
simple and plugins can be loaded independently.
"""
import asyncio
import smtplib
from email.message import EmailMessage

from sqlalchemy import func, select

from ai.mcp.core import MCPCallResponse, MCPContent, MCPTool
from core.database.session import async_session


def _ok(text: str) -> MCPCallResponse:
    return MCPCallResponse(content=[MCPContent(text=text)])


def _err(text: str) -> MCPCallResponse:
    return MCPCallResponse(isError=True, content=[MCPContent(text=text)])


async def _reindex_note_later(note_id: int, user_id: int, title: str, content: str) -> None:
    """Fire-and-forget RAG backfill for a note that was never indexed."""
    try:
        from plugins.notes.backend.rag import index_note_rag
        await index_note_rag(user_id, note_id, title, content)
    except Exception:
        pass


def _int(args: dict, key: str, required: bool = True) -> int:
    try:
        value = int(args.get(key) or 0)
    except (TypeError, ValueError):
        value = 0
    if required and value <= 0:
        raise ValueError(f"{key} 必填")
    return value


async def _bot_id(user_id: int) -> int:
    from ai.bots.context import get_current_bot_id
    from ai.bots.registry import get_or_create_default_bot

    bot_id = get_current_bot_id()
    if bot_id:
        return bot_id
    bot = await get_or_create_default_bot(user_id)
    return bot.id


# ---------------------------------------------------------------------------
# Todos
# ---------------------------------------------------------------------------

async def todo_update(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.todo.backend.schemas import TodoUpdate
    from plugins.todo.backend.service import update_todo

    try:
        todo_id = _int(args, "todo_id")
    except ValueError as e:
        return _err(str(e))
    fields = {
        key: args[key]
        for key in ("title", "description", "status", "priority", "due_date", "tags")
        if args.get(key) is not None
    }
    if not fields:
        return _err("没有要更新的字段")
    async with async_session() as db:
        try:
            todo = await update_todo(db, user_id, todo_id, TodoUpdate(**fields))
        except ValueError as e:
            return _err(str(e))
        await db.commit()
    return _ok(f"已更新待办 #{todo.id}：{todo.title}（状态 {todo.status}）")


async def todo_complete(user_id: int, args: dict) -> MCPCallResponse:
    args = {**args, "status": "done"}
    return await todo_update(user_id, args)


async def todo_delete(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.todo.backend.service import delete_todo

    try:
        todo_id = _int(args, "todo_id")
    except ValueError as e:
        return _err(str(e))
    async with async_session() as db:
        try:
            await delete_todo(db, user_id, todo_id)
        except ValueError as e:
            return _err(str(e))
        await db.commit()
    return _ok(f"已删除待办 #{todo_id}")


# ---------------------------------------------------------------------------
# Schedule
# ---------------------------------------------------------------------------

async def event_update(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.schedule.backend.schemas import EventUpdate
    from plugins.schedule.backend.service import update_event

    try:
        event_id = _int(args, "event_id")
    except ValueError as e:
        return _err(str(e))
    fields = {
        key: args[key]
        for key in ("title", "start_time", "end_time", "notes", "color", "remind_before")
        if args.get(key) is not None
    }
    if not fields:
        return _err("没有要更新的字段")
    async with async_session() as db:
        ev = await update_event(db, user_id, event_id, EventUpdate(**fields))
        if ev is None:
            return _err(f"日程 #{event_id} 不存在")
        await db.commit()
    return _ok(f"已更新日程 #{ev.id}：{ev.title} {ev.start_time:%Y-%m-%d %H:%M}")


async def event_delete(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.schedule.backend.service import delete_event

    try:
        event_id = _int(args, "event_id")
    except ValueError as e:
        return _err(str(e))
    async with async_session() as db:
        ok = await delete_event(db, user_id, event_id)
        await db.commit()
    if not ok:
        return _err(f"日程 #{event_id} 不存在")
    return _ok(f"已删除日程 #{event_id}")


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------

async def note_list(user_id: int, args: dict) -> MCPCallResponse:
    """List recent notes with their ids so the agent can pick one to read."""
    from sqlalchemy import select
    from plugins.notes.backend.models import NoteChunk, PluginNote
    from core.database.session import async_session

    try:
        limit = min(max(int(args.get("limit") or 20), 1), 50)
    except (TypeError, ValueError):
        limit = 20
    async with async_session() as db:
        rows = await db.execute(
            select(PluginNote)
            .where(PluginNote.user_id == user_id, PluginNote.is_folder == 0)
            .order_by(PluginNote.updated_at.desc(), PluginNote.id.desc())
            .limit(limit)
        )
        notes = list(rows.scalars().all())
    if not notes:
        return _ok("还没有笔记。")
    lines = [f"最近 {len(notes)} 篇笔记（先用 note_get 读取全文，再修改）："]
    for n in notes:
        snippet = " ".join((n.content or "").split())[:60]
        stamp = n.updated_at.strftime("%m-%d %H:%M") if n.updated_at else ""
        suffix = f" · {snippet}" if snippet else ""
        lines.append(f"#{n.id} 《{n.title or '无标题'}》 {stamp}{suffix}".rstrip())
    return _ok("\n".join(lines))


async def note_get(user_id: int, args: dict) -> MCPCallResponse:
    """Read a note's full content by id, or look it up by (partial) title.

    Parent notes often only contain a title + TOC; their chapters are child
    notes. ``include_children`` appends those children's bodies so the agent
    can work on a whole document instead of an empty index page.
    """
    from sqlalchemy import select
    from plugins.notes.backend.models import NoteChunk, PluginNote
    from plugins.notes.backend.service import get_note
    from core.database.session import async_session

    raw_id = args.get("note_id")
    title = str(args.get("title") or "").strip()
    include_children = bool(args.get("include_children"))
    notes: list = []
    async with async_session() as db:
        if raw_id not in (None, ""):
            try:
                note_id = int(raw_id)
            except (TypeError, ValueError):
                return _err("note_id 必须是整数")
            note = await get_note(db, user_id, note_id)
            if not note or note.is_folder:
                return _err(f"笔记 #{note_id} 不存在")
            notes = [note]
        elif title:
            rows = await db.execute(
                select(PluginNote)
                .where(
                    PluginNote.user_id == user_id,
                    PluginNote.is_folder == 0,
                    PluginNote.title.ilike(f"%{title}%"),
                )
                .order_by(PluginNote.updated_at.desc())
                .limit(10)
            )
            notes = list(rows.scalars().all())
            if not notes:
                return _err(f"没有找到标题包含「{title}」的笔记")
        else:
            return _err("请提供 note_id 或 title")

        if len(notes) > 1:
            lines = ["匹配到多篇笔记，请用 note_id 指定具体一篇："]
            for n in notes:
                stamp = n.updated_at.strftime("%m-%d %H:%M") if n.updated_at else ""
                lines.append(f"#{n.id} 《{n.title or '无标题'}》 {stamp}".rstrip())
            return _ok("\n".join(lines))

        note = notes[0]
        content = note.content or ""

        # Direct child notes = chapters of an index/parent note.
        child_rows = await db.execute(
            select(PluginNote)
            .where(PluginNote.user_id == user_id, PluginNote.parent_id == note.id)
            .order_by(PluginNote.sort_order, PluginNote.id)
        )
        children = [c for c in child_rows.scalars().all() if not c.is_folder]

        # If the note is missing from the RAG index, backfill it in the
        # background so later searches can see this chapter.
        try:
            chunk_count = (await db.execute(
                select(func.count(NoteChunk.id)).where(NoteChunk.note_id == note.id)
            )).scalar() or 0
            if chunk_count == 0 and content.strip():
                asyncio.create_task(_reindex_note_later(note.id, user_id, note.title or "", content))
        except Exception:
            pass

    try:
        offset = max(0, int(args.get("offset") or 0))
    except (TypeError, ValueError):
        offset = 0
    try:
        limit = int(args.get("limit") or 20000)
    except (TypeError, ValueError):
        limit = 20000
    limit = min(max(limit, 1000), 28000)

    total = len(content)
    start = min(offset, total)
    end = min(start + limit, total)
    body = content[start:end]
    lines = [
        f"#{note.id} 《{note.title or '无标题'}》",
        f"（正文共 {total} 字，本次返回第 {start}–{end} 字）",
        "",
        body,
    ]
    if end < total:
        lines.append("")
        lines.append(f"（还有 {total - end} 字未读，继续调用 note_get 并传 offset={end}）")

    if children:
        lines.append("")
        lines.append(f"## 子笔记（{len(children)} 篇）")
        for c in children[:40]:
            lines.append(f"#{c.id} 《{c.title or '无标题'}》")
        lines.append("")
        lines.append(
            "说明：这一类父页面的正文通常就是目录，实际内容在子笔记里。"
            "需要整篇内容时再次调用 note_get 并传 include_children=true（或逐个读取子笔记）。"
        )
        if include_children:
            budget = 20000
            used = 0
            skipped: list[str] = []
            lines.append("")
            lines.append("## 子笔记正文")
            for c in children[:40]:
                child_body = c.content or ""
                if used + len(child_body) > budget:
                    skipped.append(f"#{c.id} 《{c.title or '无标题'}》")
                    continue
                lines.append("")
                lines.append(f"### 《{c.title or '无标题'}》 (#{c.id})")
                lines.append("")
                lines.append(child_body)
                used += len(child_body)
            if skipped:
                lines.append("")
                lines.append("（以下子笔记超出本次篇幅，请按 id 单独读取：" + "、".join(skipped[:10]) + "）")
    return _ok("\n".join(lines))


async def note_update(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.notes.backend.schemas import NoteUpdate
    from plugins.notes.backend.service import update_note

    try:
        note_id = _int(args, "note_id")
    except ValueError as e:
        return _err(str(e))
    fields = {
        key: args[key]
        for key in ("title", "content", "parent_id", "is_folder", "icon", "sort_order")
        if args.get(key) is not None
    }
    if not fields:
        return _err("没有要更新的字段")
    async with async_session() as db:
        note = await update_note(db, user_id, note_id, NoteUpdate(**fields))
        if note is None:
            return _err(f"笔记 #{note_id} 不存在")
        await db.commit()
    return _ok(f"已更新笔记 #{note.id}：{note.title}")


async def note_delete(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.notes.backend.service import delete_note

    try:
        note_id = _int(args, "note_id")
    except ValueError as e:
        return _err(str(e))
    async with async_session() as db:
        await delete_note(db, user_id, note_id)
        await db.commit()
    return _ok(f"已删除笔记 #{note_id}")


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------

async def notification_mark_read(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.notifications.backend import service

    try:
        notification_id = _int(args, "notification_id")
    except ValueError as e:
        return _err(str(e))
    async with async_session() as db:
        ok = await service.mark_read(db, user_id, notification_id)
        await db.commit()
    if not ok:
        return _err(f"通知 #{notification_id} 不存在")
    return _ok(f"通知 #{notification_id} 已标记为已读")


async def notification_mark_all_read(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.notifications.backend import service

    async with async_session() as db:
        await service.mark_all_read(db, user_id)
        await db.commit()
    return _ok("所有通知已标记为已读")


async def notification_send(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.notifications.backend import service
    from plugins.notifications.backend.router import notify_user

    title = (args.get("title") or "").strip()
    body = (args.get("body") or "").strip() or None
    link = (args.get("link") or "").strip() or None
    if not title:
        return _err("title 必填")
    async with async_session() as db:
        n = await service.create_notification(db, user_id, title, body, "info", link)
        await db.commit()
        nid = n.id
    try:
        await notify_user(
            user_id,
            {"type": "new_notification", "id": nid, "title": title, "body": body or "", "link": link},
        )
    except Exception:
        pass
    return _ok(f"已发送通知 #{nid}：{title}")


# ---------------------------------------------------------------------------
# Memory
# ---------------------------------------------------------------------------

async def memory_list(user_id: int, args: dict) -> MCPCallResponse:
    from ai.bots.memory import list_memories

    bot_id = await _bot_id(user_id)
    try:
        limit = min(max(int(args.get("limit") or 50), 1), 200)
    except (TypeError, ValueError):
        limit = 50
    memories = await list_memories(user_id, bot_id, limit, args.get("kind") or None)
    if not memories:
        return _ok("当前 Bot 还没有长期记忆。")
    lines = ["当前 Bot 的记忆："]
    for mem in memories:
        lines.append(f"- #{mem.id} [{mem.kind}] {mem.content[:300]}")
    return _ok("\n".join(lines))


async def memory_delete(user_id: int, args: dict) -> MCPCallResponse:
    from ai.bots.memory import delete_memory

    try:
        memory_id = _int(args, "memory_id")
    except ValueError as e:
        return _err(str(e))
    bot_id = await _bot_id(user_id)
    ok = await delete_memory(user_id, bot_id, memory_id)
    if not ok:
        return _err(f"记忆 #{memory_id} 不存在")
    return _ok(f"已删除记忆 #{memory_id}")


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

async def file_delete(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.files.backend import service

    try:
        file_id = _int(args, "file_id")
    except ValueError as e:
        return _err(str(e))
    permanent = bool(args.get("permanent"))
    async with async_session() as db:
        try:
            if permanent:
                await service.permanent_delete(db, user_id, file_id)
            else:
                await service.trash_file(db, user_id, file_id)
        except ValueError as e:
            return _err(str(e))
        await db.commit()
    return _ok(f"已{'永久删除' if permanent else '移入回收站'}文件 #{file_id}")


async def file_rename(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.files.backend import service

    try:
        file_id = _int(args, "file_id")
    except ValueError as e:
        return _err(str(e))
    new_name = (args.get("new_name") or "").strip()
    if not new_name:
        return _err("new_name 必填")
    async with async_session() as db:
        try:
            f = await service.rename_file(db, user_id, file_id, new_name)
        except ValueError as e:
            return _err(str(e))
        await db.commit()
    return _ok(f"已重命名 #{f.id} 为 {f.original_name}")


async def file_move(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.files.backend import service

    try:
        file_id = _int(args, "file_id")
    except ValueError as e:
        return _err(str(e))
    folder = (args.get("folder_path") or "/").strip() or "/"
    async with async_session() as db:
        try:
            f = await service.move_file(db, user_id, file_id, folder)
        except ValueError as e:
            return _err(str(e))
        await db.commit()
    return _ok(f"已移动 #{f.id} 到 {f.folder_path}")


async def file_create_folder(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.files.backend import service
    from plugins.files.backend.schemas import CreateFolderRequest

    name = (args.get("name") or "").strip()
    if not name:
        return _err("name 必填")
    parent = (args.get("parent_path") or "/").strip() or "/"
    async with async_session() as db:
        folder = await service.create_folder(db, user_id, CreateFolderRequest(name=name, parent_path=parent))
        await db.commit()
    return _ok(f"已创建文件夹 #{folder.id}：{folder.original_name}")


async def read_file_content(user_id: int, args: dict) -> MCPCallResponse:
    from core.minio.client import minio_client
    from plugins.files.backend import service
    from plugins.notes.backend.importers import ImportFailed, extract_document

    try:
        file_id = _int(args, "file_id")
    except ValueError as e:
        return _err(str(e))
    if minio_client is None:
        return _err("MinIO 未配置，无法读取文件")
    async with async_session() as db:
        record = await service.get_file(db, user_id, file_id)
    if record is None:
        return _err(f"文件 #{file_id} 不存在")
    if record.is_folder:
        return _err("这是文件夹，不能读取正文")
    try:
        obj = await asyncio.to_thread(minio_client.get_object, record.bucket, record.object_key)
        data = await asyncio.to_thread(obj.read)
        obj.close()
        obj.release_conn()
        title, text = await asyncio.to_thread(extract_document, record.original_name, data)
    except ImportFailed as e:
        return _err(str(e))
    except Exception as e:
        return _err(f"读取文件失败：{str(e)[:160]}")
    try:
        limit = min(max(int(args.get("max_chars") or 15000), 500), 50000)
    except (TypeError, ValueError):
        limit = 15000
    truncated = len(text) > limit
    return _ok(
        f"文件：{record.original_name}\n标题：{title}\n\n{text[:limit]}"
        + ("\n\n…（已截断）" if truncated else "")
    )


# ---------------------------------------------------------------------------
# Mail
# ---------------------------------------------------------------------------

async def mail_read(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.mail.backend.models import MailEvent, MailMessage

    try:
        mail_id = _int(args, "mail_id")
    except ValueError as e:
        return _err(str(e))
    async with async_session() as db:
        message = (
            await db.execute(
                select(MailMessage).where(
                    MailMessage.id == mail_id, MailMessage.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if message is None:
            # Backward compatibility with emails reported by older desktop clients.
            event = (
                await db.execute(
                    select(MailEvent).where(
                        MailEvent.id == mail_id, MailEvent.user_id == user_id
                    )
                )
            ).scalar_one_or_none()
            if event is None:
                return _err(f"邮件 #{mail_id} 不存在")
            return _ok(
                "\n".join(
                    [
                        f"主题：{event.subject or '(无主题)'}",
                        f"发件人：{event.from_address or '-'}",
                        f"时间：{event.date or '-'}",
                        "",
                        (event.content or event.preview or "(无正文)")[:15000],
                    ]
                )
            )
    return _ok(
        "\n".join(
            [
                f"主题：{message.subject or '(无主题)'}",
                f"发件人：{message.from_address or '-'}",
                f"时间：{message.date or '-'}",
                f"摘要：{message.ai_summary or '-'}",
                "",
                (message.content or message.preview or "(无正文)")[:15000],
            ]
        )
    )


def _send_mail_sync(account, to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = account.email
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if account.smtp_tls and account.smtp_port == 465:
        server = smtplib.SMTP_SSL(account.smtp_host, account.smtp_port, timeout=20)
    else:
        server = smtplib.SMTP(account.smtp_host, account.smtp_port, timeout=20)
        if account.smtp_tls:
            server.starttls()
    try:
        server.login(account.username, account.password)
        server.send_message(msg)
    finally:
        server.quit()


async def mail_send(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.mail.backend import service

    to = (args.get("to") or "").strip()
    subject = (args.get("subject") or "").strip()
    body = (args.get("body") or "").strip()
    if not to or not subject:
        return _err("to 和 subject 必填")
    async with async_session() as db:
        accounts = await service.list_accounts(db, user_id)
    if not accounts:
        return _err("还没有配置邮件账户")
    account = None
    if args.get("account_id"):
        account = next((a for a in accounts if a.id == int(args["account_id"])), None)
    account = account or accounts[0]
    try:
        await asyncio.to_thread(_send_mail_sync, account, to, subject, body)
    except Exception as e:
        return _err(f"发送失败：{str(e)[:200]}")
    return _ok(f"邮件已发送到 {to}")


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

async def project_create(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.projects.backend import service
    from plugins.projects.backend.schemas import ProjectCreate

    name = (args.get("name") or "").strip()
    if not name:
        return _err("name 必填")
    try:
        project = await service.create_project(
            user_id,
            ProjectCreate(
                name=name,
                path=(args.get("path") or "").strip(),
                description=args.get("description"),
            ),
        )
    except ValueError as e:
        return _err(str(e))
    return _ok(f"已添加项目 #{project.id}：{project.name} -> {project.path}")


async def project_update(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.projects.backend import service
    from plugins.projects.backend.schemas import ProjectUpdate

    try:
        project_id = _int(args, "project_id")
    except ValueError as e:
        return _err(str(e))
    fields = {
        key: args[key]
        for key in ("name", "path", "description", "status")
        if args.get(key) is not None
    }
    if not fields:
        return _err("没有要更新的字段")
    try:
        project = await service.update_project(user_id, project_id, ProjectUpdate(**fields))
    except ValueError as e:
        return _err(str(e))
    if project is None:
        return _err(f"项目 #{project_id} 不存在")
    return _ok(f"已更新项目 #{project.id}：{project.name}")


async def project_delete(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.projects.backend import service

    try:
        project_id = _int(args, "project_id")
    except ValueError as e:
        return _err(str(e))
    try:
        ok = await service.delete_project(user_id, project_id)
    except ValueError as e:
        return _err(str(e))
    if not ok:
        return _err(f"项目 #{project_id} 不存在")
    return _ok(f"已删除项目 #{project_id}（包含项目目录）")


# ---------------------------------------------------------------------------
# Routines
# ---------------------------------------------------------------------------

async def routine_list(user_id: int, args: dict) -> MCPCallResponse:
    from ai.bots.routines import list_routines

    bot_id = await _bot_id(user_id)
    routines = await list_routines(user_id, bot_id)
    if not routines:
        return _ok("当前 Bot 还没有例程。")
    lines = ["当前 Bot 的例程："]
    for r in routines:
        when = r.cron_expr or r.event_type or "manual"
        lines.append(
            f"- #{r.id} {r.name} · {r.trigger_type}/{when} · "
            f"{'启用' if r.enabled else '停用'} · 下次 {r.next_run_at or '-'}"
        )
    return _ok("\n".join(lines))


async def routine_create(user_id: int, args: dict) -> MCPCallResponse:
    from ai.bots.routines import create_routine

    name = (args.get("name") or "").strip()
    if not name:
        return _err("name 必填")
    bot_id = await _bot_id(user_id)
    try:
        routine = await create_routine(
            user_id,
            bot_id,
            name,
            trigger_type=(args.get("trigger_type") or "cron"),
            cron_expr=args.get("cron_expr"),
            event_type=args.get("event_type"),
            event_filter=args.get("event_filter"),
            prompt=args.get("prompt"),
            enabled=bool(args.get("enabled", True)),
        )
    except ValueError as e:
        return _err(str(e))
    return _ok(f"已创建例程 #{routine.id}：{routine.name}")


async def routine_update(user_id: int, args: dict) -> MCPCallResponse:
    from ai.bots.routines import update_routine

    try:
        routine_id = _int(args, "routine_id")
    except ValueError as e:
        return _err(str(e))
    fields = {
        key: args[key]
        for key in ("name", "trigger_type", "cron_expr", "event_type", "event_filter", "prompt", "enabled")
        if key in args
    }
    if not fields:
        return _err("没有要更新的字段")
    try:
        routine = await update_routine(user_id, routine_id, fields)
    except ValueError as e:
        return _err(str(e))
    if routine is None:
        return _err(f"例程 #{routine_id} 不存在")
    return _ok(f"已更新例程 #{routine.id}：{routine.name}")


async def routine_delete(user_id: int, args: dict) -> MCPCallResponse:
    from ai.bots.routines import delete_routine

    try:
        routine_id = _int(args, "routine_id")
    except ValueError as e:
        return _err(str(e))
    ok = await delete_routine(user_id, routine_id)
    if not ok:
        return _err(f"例程 #{routine_id} 不存在")
    return _ok(f"已删除例程 #{routine_id}")


async def routine_run(user_id: int, args: dict) -> MCPCallResponse:
    from ai.bots.routines import run_routine_now

    try:
        routine_id = _int(args, "routine_id")
    except ValueError as e:
        return _err(str(e))
    run = await run_routine_now(user_id, routine_id)
    if run is None:
        return _err(f"例程 #{routine_id} 不存在")
    return _ok(f"已立即执行例程 #{routine_id}，创建 Run #{run.id}")


# ---------------------------------------------------------------------------
# Information sources
# ---------------------------------------------------------------------------

async def sources_list(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.sources.backend import service

    async with async_session() as db:
        sources = await service.list_sources(db, user_id)
    if not sources:
        return _ok("还没有资讯源。")
    lines = ["资讯源："]
    for source in sources:
        lines.append(
            f"- #{source.id} {source.title or source.url} · "
            f"{source.provider} · {source.url}"
        )
    return _ok("\n".join(lines))


async def sources_add(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.sources.backend import service
    from plugins.sources.backend.providers import ProviderError

    provider = (args.get("provider") or "rss").strip()
    url = (args.get("url") or "").strip() or None
    config = args.get("config") if isinstance(args.get("config"), dict) else None
    try:
        async with async_session() as db:
            source = await service.create_source(
                db, user_id, provider, url=url, config=config
            )
            await db.commit()
            await db.refresh(source)
            count = await service.fetch_source_content(db, source)
            await db.commit()
            await db.refresh(source)
    except ProviderError as e:
        return _err(str(e))
    except Exception as e:
        return _err(f"资讯源已添加，但抓取失败: {e}")
    return _ok(
        f"已添加资讯源 #{source.id}：{source.title or source.url}，新增 {count} 条"
    )


async def sources_delete(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.sources.backend import service

    try:
        source_id = _int(args, "source_id")
    except ValueError as e:
        return _err(str(e))
    async with async_session() as db:
        ok = await service.delete_source(db, user_id, source_id)
        await db.commit()
    if not ok:
        return _err(f"资讯源 #{source_id} 不存在")
    return _ok(f"已删除资讯源 #{source_id}")


async def sources_refresh(user_id: int, args: dict) -> MCPCallResponse:
    from plugins.sources.backend import service

    async with async_session() as db:
        sources = await service.list_sources(db, user_id)
        if args.get("source_id"):
            source_id = int(args["source_id"])
            sources = [s for s in sources if s.id == source_id]
        total = 0
        for source in sources:
            try:
                total += await service.fetch_source_content(db, source)
            except Exception:
                await db.rollback()
        await db.commit()
    return _ok(f"已刷新 {len(sources)} 个资讯源，新增 {total} 条")


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------

TOOLS = [
    (
        MCPTool(name="todo_update", description="修改待办事项的标题、描述、状态、优先级、截止时间或标签。",
                inputSchema={"type": "object", "properties": {
                    "todo_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "status": {"type": "string", "description": "pending / in_progress / done"},
                    "priority": {"type": "integer"},
                    "due_date": {"type": "string", "description": "ISO 时间"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                }, "required": ["todo_id"]}),
        todo_update,
    ),
    (
        MCPTool(name="todo_complete", description="把待办事项标记为已完成。",
                inputSchema={"type": "object", "properties": {"todo_id": {"type": "integer"}}, "required": ["todo_id"]}),
        todo_complete,
    ),
    (
        MCPTool(name="todo_delete", description="删除一个待办事项。",
                inputSchema={"type": "object", "properties": {"todo_id": {"type": "integer"}}, "required": ["todo_id"]}),
        todo_delete,
    ),
    (
        MCPTool(name="event_update", description="修改日程的标题、开始/结束时间、备注或提醒时间。",
                inputSchema={"type": "object", "properties": {
                    "event_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "start_time": {"type": "string", "description": "ISO 时间"},
                    "end_time": {"type": "string", "description": "ISO 时间"},
                    "notes": {"type": "string"},
                    "color": {"type": "string"},
                    "remind_before": {"type": "integer"},
                }, "required": ["event_id"]}),
        event_update,
    ),
    (
        MCPTool(name="event_delete", description="删除/取消一个日程。",
                inputSchema={"type": "object", "properties": {"event_id": {"type": "integer"}}, "required": ["event_id"]}),
        event_delete,
    ),
    (
        MCPTool(name="note_list", description="列出最近的笔记（含笔记 ID 和摘要）。需要查看/整理/优化笔记但不记得 ID 时先调用它。",
                inputSchema={"type": "object", "properties": {
                    "limit": {"type": "integer", "description": "返回条数，默认 20"},
                }}),
        note_list,
    ),
    (
        MCPTool(name="note_get", description="读取一篇笔记的完整正文。用 note_id（推荐，先通过 note_list/search_notes 获取）或 title 查找。返回里会标注正文总字数；长笔记按 offset 分页读取（每次约 2 万字），看到「还有 N 字未读」时用 offset 继续读，直到读完。父页面往往只有标题+目录，正文在子笔记里：返回结果会列出子笔记 id，传 include_children=true 可附带子笔记正文。优化整篇/整本文档前先调用它。",
                inputSchema={"type": "object", "properties": {
                    "note_id": {"type": "integer", "description": "笔记 ID"},
                    "title": {"type": "string", "description": "标题（可部分匹配），不确定 ID 时使用"},
                    "offset": {"type": "integer", "description": "从第几个字符开始读，默认 0；用于读取长笔记的后续部分"},
                    "limit": {"type": "integer", "description": "本次最多返回多少字符，默认 20000，最大 28000"},
                    "include_children": {"type": "boolean", "description": "同时读取子笔记（章节）正文，父页面/目录页需要设为 true"},
                }}),
        note_get,
    ),
    (
        MCPTool(name="note_update", description="修改笔记的标题或正文（content 为完整替换，不是追加）。优化笔记时：先 note_get 读全文，改写后把完整新正文用本工具写回。",
                inputSchema={"type": "object", "properties": {
                    "note_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "content": {"type": "string", "description": "完整的新正文（Markdown）"},
                    "parent_id": {"type": "integer"},
                    "icon": {"type": "string"},
                    "sort_order": {"type": "integer"},
                }, "required": ["note_id"]}),
        note_update,
    ),
    (
        MCPTool(name="note_delete", description="删除一篇笔记。",
                inputSchema={"type": "object", "properties": {"note_id": {"type": "integer"}}, "required": ["note_id"]}),
        note_delete,
    ),
    (
        MCPTool(name="notification_mark_read", description="把一条通知标记为已读。",
                inputSchema={"type": "object", "properties": {"notification_id": {"type": "integer"}}, "required": ["notification_id"]}),
        notification_mark_read,
    ),
    (
        MCPTool(name="notification_mark_all_read", description="把所有通知标记为已读。",
                inputSchema={"type": "object", "properties": {}}),
        notification_mark_all_read,
    ),
    (
        MCPTool(name="notification_send", description="给当前用户发送一条站内通知。",
                inputSchema={"type": "object", "properties": {
                    "title": {"type": "string"},
                    "body": {"type": "string"},
                    "link": {"type": "string"},
                }, "required": ["title"]}),
        notification_send,
    ),
    (
        MCPTool(name="memory_list", description="列出当前 Bot 的长期记忆。",
                inputSchema={"type": "object", "properties": {
                    "limit": {"type": "integer"},
                    "kind": {"type": "string"},
                }}),
        memory_list,
    ),
    (
        MCPTool(name="memory_delete", description="删除当前 Bot 的一条长期记忆。",
                inputSchema={"type": "object", "properties": {"memory_id": {"type": "integer"}}, "required": ["memory_id"]}),
        memory_delete,
    ),
    (
        MCPTool(name="file_delete", description="删除文件或文件夹；默认移入回收站，permanent=true 时永久删除。",
                inputSchema={"type": "object", "properties": {
                    "file_id": {"type": "integer"},
                    "permanent": {"type": "boolean", "description": "默认 false，移入回收站"},
                }, "required": ["file_id"]}),
        file_delete,
    ),
    (
        MCPTool(name="file_rename", description="重命名文件或文件夹。",
                inputSchema={"type": "object", "properties": {
                    "file_id": {"type": "integer"},
                    "new_name": {"type": "string"},
                }, "required": ["file_id", "new_name"]}),
        file_rename,
    ),
    (
        MCPTool(name="file_move", description="把文件或文件夹移动到另一个目录。",
                inputSchema={"type": "object", "properties": {
                    "file_id": {"type": "integer"},
                    "folder_path": {"type": "string", "description": "目标目录，例如 /docs"},
                }, "required": ["file_id", "folder_path"]}),
        file_move,
    ),
    (
        MCPTool(name="file_create_folder", description="在文件库中新建文件夹。",
                inputSchema={"type": "object", "properties": {
                    "name": {"type": "string"},
                    "parent_path": {"type": "string", "description": "父目录，默认 /"},
                }, "required": ["name"]}),
        file_create_folder,
    ),
    (
        MCPTool(name="read_file_content", description="读取文件库中的 PDF / Word / Excel / 文本文件正文。先用 search_files 或 list_files 找 file_id。",
                inputSchema={"type": "object", "properties": {
                    "file_id": {"type": "integer"},
                    "max_chars": {"type": "integer"},
                }, "required": ["file_id"]}),
        read_file_content,
    ),
    (
        MCPTool(name="mail_read", description="读取一封已同步邮件的完整正文。先用 list_recent_emails 找 mail_id。",
                inputSchema={"type": "object", "properties": {"mail_id": {"type": "integer"}}, "required": ["mail_id"]}),
        mail_read,
    ),
    (
        MCPTool(name="send_email", description="使用用户配置的邮箱发送邮件。",
                inputSchema={"type": "object", "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                    "account_id": {"type": "integer"},
                }, "required": ["to", "subject"]}),
        mail_send,
    ),
    (
        MCPTool(name="project_create", description="添加一个代码项目。路径留空时默认当前用户的 projects/<名称>；Git 项目必须提供仓库地址。",
                inputSchema={"type": "object", "properties": {
                    "name": {"type": "string"},
                    "path": {"type": "string"},
                    "description": {"type": "string"},
                }, "required": ["name"]}),
        project_create,
    ),
    (
        MCPTool(name="project_update", description="修改项目的名称、路径、描述或状态。",
                inputSchema={"type": "object", "properties": {
                    "project_id": {"type": "integer"},
                    "name": {"type": "string"},
                    "path": {"type": "string"},
                    "description": {"type": "string"},
                    "status": {"type": "string"},
                }, "required": ["project_id"]}),
        project_update,
    ),
    (
        MCPTool(name="project_delete", description="删除项目记录及其项目目录，不可恢复。",
                inputSchema={"type": "object", "properties": {"project_id": {"type": "integer"}}, "required": ["project_id"]}),
        project_delete,
    ),
    (
        MCPTool(name="routine_list", description="列出当前 Bot 的例程（定时/事件触发）。",
                inputSchema={"type": "object", "properties": {}}),
        routine_list,
    ),
    (
        MCPTool(name="routine_create", description="为当前 Bot 创建例程。cron_expr 使用 5 段 cron，例如 0 7 * * *。",
                inputSchema={"type": "object", "properties": {
                    "name": {"type": "string"},
                    "trigger_type": {"type": "string", "enum": ["cron", "event", "manual"]},
                    "cron_expr": {"type": "string"},
                    "event_type": {"type": "string"},
                    "event_filter": {"type": "object"},
                    "prompt": {"type": "string"},
                    "enabled": {"type": "boolean"},
                }, "required": ["name"]}),
        routine_create,
    ),
    (
        MCPTool(name="routine_update", description="修改例程的名称、cron、触发事件、提示词或启用状态。",
                inputSchema={"type": "object", "properties": {
                    "routine_id": {"type": "integer"},
                    "name": {"type": "string"},
                    "trigger_type": {"type": "string"},
                    "cron_expr": {"type": "string"},
                    "event_type": {"type": "string"},
                    "event_filter": {"type": "object"},
                    "prompt": {"type": "string"},
                    "enabled": {"type": "boolean"},
                }, "required": ["routine_id"]}),
        routine_update,
    ),
    (
        MCPTool(name="routine_delete", description="删除一个例程。",
                inputSchema={"type": "object", "properties": {"routine_id": {"type": "integer"}}, "required": ["routine_id"]}),
        routine_delete,
    ),
    (
        MCPTool(name="routine_run", description="立即执行一次例程。",
                inputSchema={"type": "object", "properties": {"routine_id": {"type": "integer"}}, "required": ["routine_id"]}),
        routine_run,
    ),
    (
        MCPTool(name="sources_list", description="列出资讯源（RSS、GitHub Trending 等）。",
                inputSchema={"type": "object", "properties": {}}),
        sources_list,
    ),
    (
        MCPTool(name="sources_add", description="添加资讯源并立即抓取。provider 支持 rss / github_trending。",
                inputSchema={"type": "object", "properties": {
                    "provider": {"type": "string", "enum": ["rss", "github_trending"]},
                    "url": {"type": "string", "description": "RSS 地址；github_trending 不需要"},
                    "config": {"type": "object", "description": "github_trending: {since, language}"},
                }}),
        sources_add,
    ),
    (
        MCPTool(name="sources_delete", description="删除一个资讯源。",
                inputSchema={"type": "object", "properties": {"source_id": {"type": "integer"}}, "required": ["source_id"]}),
        sources_delete,
    ),
    (
        MCPTool(name="sources_refresh", description="刷新资讯源；不传 source_id 时刷新全部。",
                inputSchema={"type": "object", "properties": {"source_id": {"type": "integer"}}}),
        sources_refresh,
    ),
]
