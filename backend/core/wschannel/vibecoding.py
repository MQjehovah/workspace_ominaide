"""Relay between thin clients (mobile) and desktop vibecoding plugins.

Channel: ``vibecoding``

The desktop plugin owns the OpenCode/Claude/Codex processes and the local
OpenCode server. The backend stays stateless apart from a short-lived routing
table and a small task ring buffer used for cold-start replay.

Message directions
------------------
viewer -> machine
    ``task.dispatch`` / ``task.control`` / ``projects.request``
    ``oc.request``  (list sessions, history, prompt, interrupt, ...)
machine -> viewer
    ``task.event`` / ``projects.response``
    ``oc.response`` (reply to a specific ``request_id``)
    ``oc.event``    (streamed OpenCode session events)
    ``device.status``
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque
from typing import Any

from core.logging import get_logger
from core.wschannel.hub import host_channel

log = get_logger(__name__)

CHANNEL = "vibecoding"

# request_id -> (expires_at, user_id, viewer_websocket)
_pending: dict[str, tuple[float, int, Any]] = {}
PENDING_TTL_SECONDS = 180

# request_id -> (future, user_id, machine_id) for REST-triggered calls.
_futures: dict[str, tuple[asyncio.Future, int, str]] = {}

# task_id -> machine_id, used to route controls when the caller omits it.
_task_machine: dict[str, str] = {}

# Newest-last ring buffer of task summaries for cold start replay.
_tasks: deque[dict] = deque(maxlen=200)
MAX_TASK_OUTPUT = 20_000

_TASK_FIELDS = (
    "task_id",
    "machine_id",
    "tool",
    "project",
    "project_name",
    "source",
    "input",
    "status",
    "started_ts",
    "ended_ts",
    "duration_ms",
    "code",
    "output",
    "error",
)

# High-frequency OpenCode events. Viewers that opt into watched-only delivery
# (the mobile app) only receive these for the session currently on screen,
# while lightweight status events are still broadcast to everyone.
_DETAIL_EVENTS = {
    "session.text.delta",
    "session.text.ended",
    "session.reasoning.delta",
    "session.tool.called",
    "session.tool.success",
    "session.tool.failed",
}

# user_id -> viewer websockets that requested watched-only detail delivery.
_detail_viewers: dict[int, set[Any]] = {}
# user_id -> websocket -> watched session_ids.
_watches: dict[int, dict[Any, set[str]]] = {}


def _prune_watchers(user_id: int) -> None:
    current = set(host_channel.viewer_sockets(user_id))
    detail = _detail_viewers.get(user_id)
    if detail is not None:
        detail.intersection_update(current)
        if not detail:
            _detail_viewers.pop(user_id, None)
    watches = _watches.get(user_id)
    if watches is not None:
        for ws in list(watches):
            if ws not in current:
                watches.pop(ws, None)
        if not watches:
            _watches.pop(user_id, None)


async def _broadcast_coding_event(user_id: int, payload: dict) -> None:
    """Broadcast a coding event, filtering heavy detail for watch-only viewers."""
    event = str(payload.get("event") or "")
    if event not in _DETAIL_EVENTS:
        await host_channel.broadcast_to_viewers(user_id, CHANNEL, payload)
        return

    _prune_watchers(user_id)
    detail = _detail_viewers.get(user_id) or set()
    watches = _watches.get(user_id) or {}
    session_id = str(payload.get("session_id") or "")
    for ws in host_channel.viewer_sockets(user_id):
        if ws in detail and session_id not in (watches.get(ws) or set()):
            continue
        if not await host_channel.send_to_ws(ws, CHANNEL, payload):
            host_channel.disconnect_viewer(user_id, ws)
            detail.discard(ws)
            watches.pop(ws, None)


def register_channel() -> None:
    """Register the relay handler (idempotent)."""
    host_channel.register(
        CHANNEL,
        _handle_message,
        on_connect=_on_machine_connect,
        on_disconnect=_on_machine_disconnect,
        on_viewer_connect=_on_viewer_connect,
    )


# -- machine status ---------------------------------------------------------


def _machine_rows(user_id: int) -> list[dict]:
    rows = []
    for machine_id in host_channel.machine_ids(user_id):
        rows.append(
            {
                "machine_id": machine_id,
                "device_id": machine_id,
                "name": host_channel.machine_name(machine_id),
                "connected": True,
                "online": True,
                "platform": "desktop",
            }
        )
    return rows


async def _on_machine_connect(user_id: int, machine_id: str) -> None:
    await _push_machine_status(user_id)


async def machine_request(
    user_id: int,
    machine_id: str,
    action: str,
    payload: dict,
    *,
    timeout: float = 30.0,
    extra: dict | None = None,
) -> dict:
    """Round-trip a request to one machine and await its oc.response."""
    request_id = f"rest-{uuid.uuid4().hex}"
    loop = asyncio.get_running_loop()
    future: asyncio.Future = loop.create_future()
    _futures[request_id] = (future, user_id, machine_id)
    message = {
        "type": "oc.request",
        "request_id": request_id,
        "action": action,
        "payload": payload,
        **(extra or {}),
    }
    try:
        sent = await host_channel.send_to_machine(
            user_id, machine_id, CHANNEL, message
        )
        if not sent:
            raise RuntimeError("桌面设备不在线")
        return await asyncio.wait_for(future, timeout)
    except asyncio.TimeoutError as exc:
        raise RuntimeError("桌面端响应超时") from exc
    finally:
        _futures.pop(request_id, None)


async def _on_machine_disconnect(user_id: int, machine_id: str) -> None:
    for task_id, owner in list(_task_machine.items()):
        if owner == machine_id:
            _task_machine.pop(task_id, None)
    for request_id, (future, call_user, call_machine) in list(_futures.items()):
        if (
            call_user == user_id
            and call_machine == machine_id
            and not future.done()
        ):
            future.set_exception(RuntimeError("桌面设备连接已断开"))
            _futures.pop(request_id, None)
    await _push_machine_status(user_id)


async def _on_viewer_connect(user_id: int, ws) -> None:
    await host_channel.send_to_ws(
        ws, CHANNEL, {"type": "device.status", "machines": _machine_rows(user_id)}
    )
    if _tasks:
        await host_channel.send_to_ws(
            ws,
            CHANNEL,
            {"type": "tasks.snapshot", "tasks": [_task_public(t) for t in _tasks][-50:]},
        )


async def _push_machine_status(user_id: int) -> None:
    await host_channel.broadcast_to_viewers(
        user_id, CHANNEL, {"type": "device.status", "machines": _machine_rows(user_id)}
    )


# -- task replay buffer -----------------------------------------------------


def _task_public(task: dict) -> dict:
    return {key: task[key] for key in _TASK_FIELDS if key in task}


def recent_tasks(limit: int = 50) -> list[dict]:
    items = list(_tasks)[-max(1, min(limit, 200)):]
    return [_task_public(task) for task in reversed(items)]


def _remember_task(payload: dict) -> None:
    task_id = str(payload.get("task_id") or "")
    if not task_id:
        return
    event = str(payload.get("event") or "")
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        data = {}
    now = int(time.time() * 1000)
    task = next((t for t in _tasks if t.get("task_id") == task_id), None)
    if task is None:
        task = {"task_id": task_id, "status": "pending", "started_ts": payload.get("ts") or now}
        _tasks.append(task)
    if payload.get("machine_id"):
        task["machine_id"] = payload["machine_id"]
        _task_machine[task_id] = str(payload["machine_id"])
    for key in ("tool", "project", "project_name", "source", "input"):
        if data.get(key) is not None:
            task[key] = data[key]
    if event == "started":
        task["status"] = "running"
        task["started_ts"] = payload.get("ts") or now
    elif event == "done":
        task["status"] = "done"
        task["ended_ts"] = payload.get("ts") or now
        task["duration_ms"] = data.get("duration_ms")
        task["code"] = data.get("code")
        output = str(data.get("output") or "")
        if output:
            task["output"] = output[-MAX_TASK_OUTPUT:]
        _task_machine.pop(task_id, None)
    elif event == "failed":
        task["status"] = "failed"
        task["ended_ts"] = payload.get("ts") or now
        task["duration_ms"] = data.get("duration_ms")
        task["code"] = data.get("code")
        task["error"] = data.get("error")
        _task_machine.pop(task_id, None)
    elif event == "milestone" and data.get("stage") == "cancelled":
        task["status"] = "cancelled"
        task["ended_ts"] = payload.get("ts") or now
        _task_machine.pop(task_id, None)


# -- routing ----------------------------------------------------------------


def _cleanup_pending() -> None:
    now = time.monotonic()
    for request_id, (expires_at, _, _) in list(_pending.items()):
        if expires_at <= now:
            _pending.pop(request_id, None)


async def _reply_error(ws, payload: dict, error: str) -> None:
    message_type = str(payload.get("type") or "")
    if message_type == "task.dispatch":
        message = {
            "type": "dispatch.error",
            "task_id": payload.get("task_id"),
            "reason": error,
            "machine_id": payload.get("machine_id"),
        }
    elif message_type == "projects.request":
        message = {
            "type": "projects.response",
            "request_id": payload.get("request_id"),
            "projects": [],
            "tools": {},
            "error": error,
            "machine_id": payload.get("machine_id"),
        }
    else:
        message = {
            "type": "oc.response",
            "ok": False,
            "action": payload.get("action"),
            "request_id": payload.get("request_id"),
            "error": error,
            "machine_id": payload.get("machine_id"),
        }
    await host_channel.send_to_ws(ws, CHANNEL, message)


async def _track_agent_event(user_id: int, machine_id: str, payload: dict) -> None:
    """Mirror actionable OpenCode/vibecoding events into unified AgentEvents."""
    try:
        from ai.agent_events.service import emit_event, resolve_by_dedupe
    except Exception:
        return
    message_type = str(payload.get("type") or "")
    try:
        if message_type == "oc.event":
            event = str(payload.get("event") or "")
            session_id = str(payload.get("session_id") or "")
            data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
            if not session_id:
                return
            if event == "permission.asked":
                permission_id = str(data.get("request_id") or data.get("id") or "")
                if not permission_id:
                    return
                action = str(data.get("action") or data.get("title") or "需要确认")
                message_text = str(data.get("message") or "")
                resources = data.get("resources") if isinstance(data.get("resources"), list) else []
                await emit_event(
                    user_id,
                    "permission",
                    title=f"权限确认 · {action}",
                    body="\n".join([x for x in [message_text, *[str(r) for r in resources[:4]]] if x]),
                    source="opencode",
                    source_id=f"{machine_id}:{session_id}:{permission_id}",
                    session_id=session_id,
                    machine_id=machine_id,
                    payload={
                        "machine_id": machine_id,
                        "session_id": session_id,
                        "permission_id": permission_id,
                        "request_id": permission_id,
                        "action": action,
                        "title": action,
                        "message": message_text,
                        "resources": resources,
                    },
                    dedupe_key=f"permission:{machine_id}:{session_id}:{permission_id}",
                    requires_action=True,
                    priority=95,
                )
            elif event == "permission.replied":
                permission_id = str(data.get("request_id") or data.get("id") or "")
                if permission_id:
                    await resolve_by_dedupe(
                        user_id,
                        f"permission:{machine_id}:{session_id}:{permission_id}",
                        resolution={"reply": str(data.get("reply") or data.get("decision") or "")},
                    )
            elif event == "form.created":
                form = data.get("form") if isinstance(data.get("form"), dict) else {}
                form_id = str(data.get("form_id") or form.get("id") or data.get("id") or "")
                if not form_id:
                    return
                title = str(data.get("title") or form.get("title") or "需要你的选择")
                fields = data.get("fields") if isinstance(data.get("fields"), list) else (form.get("fields") if isinstance(form.get("fields"), list) else [])
                await emit_event(
                    user_id,
                    "form",
                    title=f"需要选择 · {title}",
                    body="请选择后继续",
                    source="opencode",
                    source_id=f"{machine_id}:{session_id}:{form_id}",
                    session_id=session_id,
                    machine_id=machine_id,
                    payload={
                        "machine_id": machine_id,
                        "session_id": session_id,
                        "form_id": form_id,
                        "title": title,
                        "form": form,
                        "fields": fields,
                    },
                    dedupe_key=f"form:{machine_id}:{session_id}:{form_id}",
                    requires_action=True,
                    priority=95,
                )
            elif event in ("form.replied", "form.cancelled"):
                form_id = str(data.get("form_id") or data.get("id") or "")
                if form_id:
                    await resolve_by_dedupe(
                        user_id,
                        f"form:{machine_id}:{session_id}:{form_id}",
                        resolution={"reply": data.get("answer") or data.get("message") or "cancelled"},
                    )
            elif event in ("session.execution.succeeded", "session.execution.failed", "session.execution.interrupted"):
                from core.wschannel import coding_sessions

                done = event == "session.execution.succeeded"
                failed = event == "session.execution.failed"
                try:
                    await coding_sessions.set_running(user_id, machine_id, session_id, False)
                except Exception:
                    pass
                state = "已完成" if done else "执行失败" if failed else "已中断"
                title = str(data.get("title") or data.get("session_title") or f"OpenCode {session_id[:10]}")
                body = str(data.get("error") or data.get("message") or data.get("text") or "")[:300]
                stamp = str(payload.get("ts") or int(time.time() * 1000))
                await emit_event(
                    user_id,
                    "task_completed" if done else "task_failed",
                    title=f"OpenCode {state} · {title}",
                    body=body,
                    source="opencode",
                    source_id=f"{machine_id}:{session_id}:{stamp}",
                    session_id=session_id,
                    machine_id=machine_id,
                    payload={
                        "machine_id": machine_id,
                        "session_id": session_id,
                        "state": "completed" if done else "failed" if failed else "interrupted",
                        "link": f"/vibecoding?session={session_id}&machine={machine_id}",
                    },
                    dedupe_key=f"opencode_task:{machine_id}:{session_id}:{event}:{stamp}",
                    requires_action=False,
                    priority=40 if failed else 30,
                )
        elif message_type == "task.event":
            event = str(payload.get("event") or "")
            data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
            task_id = str(payload.get("task_id") or "")
            if not task_id:
                return
            if event in ("done", "failed") or (event == "milestone" and data.get("stage") == "cancelled"):
                stamp = str(payload.get("ts") or int(time.time() * 1000))
                failed = event == "failed"
                cancelled = event == "milestone"
                tool_name = str(data.get("tool") or payload.get("tool") or "vibecoding")
                project = str(data.get("project_name") or data.get("project") or payload.get("project") or "")
                state = "已取消" if cancelled else "失败" if failed else "完成"
                body = str(data.get("error") or data.get("output") or "")[:300]
                await emit_event(
                    user_id,
                    "task_failed" if failed else "task_completed",
                    title=f"VibeCoding {state} · {project or tool_name}",
                    body=body,
                    source="vibecoding",
                    source_id=f"{task_id}:{event}:{stamp}",
                    machine_id=machine_id or str(payload.get("machine_id") or ""),
                    payload={
                        "task_id": task_id,
                        "tool": tool_name,
                        "project": project,
                        "state": state,
                        "machine_id": machine_id or payload.get("machine_id"),
                    },
                    dedupe_key=f"vibetask:{task_id}:{event}:{stamp}",
                    requires_action=False,
                    priority=40 if failed else 30,
                )
    except Exception as exc:
        log.debug(f"[vibecoding] unified event failed: {exc}")


async def _handle_message(user_id: int, machine_id: str, payload: dict, ws) -> None:
    message_type = str(payload.get("type") or "")

    # ---- desktop -> viewers ------------------------------------------------
    if machine_id:
        payload.setdefault("machine_id", machine_id)
        if message_type == "sessions.snapshot":
            from core.wschannel import coding_sessions

            sessions = payload.get("sessions")
            if isinstance(sessions, list):
                try:
                    await coding_sessions.replace_snapshot(
                        user_id, machine_id, sessions
                    )
                except Exception:
                    log.exception("[vibecoding] session snapshot failed")
            return
        if message_type in ("oc.response", "projects.response"):
            _cleanup_pending()
            request_id = str(payload.get("request_id") or "")
            pending_future = _futures.pop(request_id, None)
            if pending_future is not None:
                future, call_user, _ = pending_future
                if call_user == user_id and not future.done():
                    future.set_result(payload)
                    return
        if message_type == "task.event":
            _remember_task(payload)
            await _track_agent_event(user_id, machine_id, payload)
            await host_channel.broadcast_to_viewers(user_id, CHANNEL, payload)
            return
        if message_type in ("projects.response", "oc.response"):
            _cleanup_pending()
            request_id = str(payload.get("request_id") or "")
            pending = _pending.pop(request_id, None)
            if pending is not None:
                _, pending_user, pending_ws = pending
                if pending_user == user_id:
                    sent = await host_channel.send_to_ws(
                        pending_ws, CHANNEL, payload
                    )
                    if sent:
                        return
            await host_channel.broadcast_to_viewers(user_id, CHANNEL, payload)
            return
        if message_type == "oc.event":
            await _track_agent_event(user_id, machine_id, payload)
            await _broadcast_coding_event(user_id, payload)
            return
        if message_type in ("oc.sessions", "oc.machines"):
            await host_channel.broadcast_to_viewers(user_id, CHANNEL, payload)
            return
        return

    # ---- viewers -> desktop ------------------------------------------------
    # Mobile keeps one socket open all the time but only wants message detail
    # for the session currently on screen. It opts in once with viewer.prefs,
    # then subscribes/unsubscribes per session.
    if message_type == "viewer.prefs":
        if str(payload.get("detail_events") or "") == "watched":
            _detail_viewers.setdefault(user_id, set()).add(ws)
        else:
            detail = _detail_viewers.get(user_id)
            if detail is not None:
                detail.discard(ws)
            (_watches.get(user_id) or {}).pop(ws, None)
        return

    if message_type == "session.watch":
        session_id = str(payload.get("session_id") or "")
        if session_id:
            sessions = _watches.setdefault(user_id, {}).setdefault(ws, set())
            if payload.get("watching") is False:
                sessions.discard(session_id)
            else:
                sessions.add(session_id)
        return

    if message_type == "task.dispatch":
        target = str(payload.get("machine_id") or "")
        if not target:
            sent = await host_channel.broadcast_to_machines(user_id, CHANNEL, payload)
            if not sent:
                await _reply_error(ws, payload, "没有在线的桌面设备，请先启动 OmniAide 桌面端")
            return
        if not await host_channel.send_to_machine(user_id, target, CHANNEL, payload):
            await _reply_error(ws, payload, "桌面设备不在线")
        return

    if message_type == "task.control":
        task_id = str(payload.get("task_id") or "")
        target = str(payload.get("machine_id") or "") or _task_machine.get(task_id, "")
        if target:
            await host_channel.send_to_machine(user_id, target, CHANNEL, payload)
        else:
            await host_channel.broadcast_to_machines(user_id, CHANNEL, payload)
        return

    if message_type == "projects.request":
        target = str(payload.get("machine_id") or "")
        request_id = str(payload.get("request_id") or "")
        if request_id:
            _cleanup_pending()
            _pending[request_id] = (time.monotonic() + PENDING_TTL_SECONDS, user_id, ws)
        if target:
            if not await host_channel.send_to_machine(user_id, target, CHANNEL, payload):
                await _reply_error(ws, payload, "桌面设备不在线")
        else:
            await host_channel.broadcast_to_machines(user_id, CHANNEL, payload)
        return

    if message_type == "oc.request":
        request_id = str(payload.get("request_id") or "")
        if request_id:
            _cleanup_pending()
            _pending[request_id] = (time.monotonic() + PENDING_TTL_SECONDS, user_id, ws)
        target = str(payload.get("machine_id") or "")
        if target:
            ok = await host_channel.send_to_machine(user_id, target, CHANNEL, payload)
        else:
            ok = bool(await host_channel.broadcast_to_machines(user_id, CHANNEL, payload))
        if not ok:
            _pending.pop(request_id, None)
            await _reply_error(ws, payload, "桌面设备不在线，请确认 OmniAide 已启动")
        return

    if message_type == "ping":
        await host_channel.send_to_ws(ws, CHANNEL, {"type": "pong"})
