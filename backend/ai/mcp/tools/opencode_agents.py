"""Bot tools for directing OpenCode agents running on the user's desktops."""

from __future__ import annotations

import asyncio

from ai.mcp.core import MCPCallResponse, MCPContent, MCPTool


def _ok(text: str) -> MCPCallResponse:
    return MCPCallResponse(content=[MCPContent(text=text)])


def _err(text: str) -> MCPCallResponse:
    return MCPCallResponse(isError=True, content=[MCPContent(text=text)])


async def _resolve_machine(user_id: int, machine_id: str | None) -> tuple[str | None, str | None]:
    from core.wschannel.hub import host_channel

    online = list(host_channel.machine_ids(user_id))
    target = (machine_id or "").strip()
    if target:
        if target not in online:
            names = "、".join(f"{mid}({host_channel.machine_name(mid)})" for mid in online) or "无"
            return None, f"桌面设备 {target} 不在线。当前在线：{names}"
        return target, None
    if len(online) == 1:
        return online[0], None
    if not online:
        return None, "没有在线的桌面设备。请先在电脑上启动 OmniAide 并保持登录。"
    names = "、".join(f"{mid}({host_channel.machine_name(mid)})" for mid in online)
    return None, f"有多台在线设备，请指定 machine_id：{names}。可先用 opencode_list_machines 查看。"


async def _session_agent(user_id: int, machine_id: str, session_id: str) -> str:
    try:
        from core.wschannel import coding_sessions

        row = await coding_sessions.get_session(user_id, machine_id, session_id)
        if row is not None and row.agent:
            return str(row.agent)
    except Exception:
        pass
    return "opencode"


async def _call_machine(user_id: int, machine_id: str, action: str, payload: dict, timeout: float = 30.0) -> dict:
    from core.wschannel.vibecoding import machine_request

    response = await machine_request(user_id, machine_id, action, payload, timeout=timeout)
    if isinstance(response, dict) and response.get("ok") is False:
        raise RuntimeError(str(response.get("error") or "桌面端执行失败"))
    return response.get("data") if isinstance(response, dict) and isinstance(response.get("data"), dict) else (response or {})


def _extract_messages(data: dict) -> list[dict]:
    raw_messages = data.get("messages") if isinstance(data.get("messages"), list) else []
    out = []
    for item in raw_messages:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "assistant")
        text = str(item.get("text") or item.get("content") or "").strip()
        tools = item.get("tools") if isinstance(item.get("tools"), list) else []
        out.append({"role": role, "text": text, "tools": tools})
    return out


def _format_history(session_id: str, data: dict, limit: int = 8) -> str:
    messages = _extract_messages(data)
    lines = [f"OpenCode 会话 {session_id}："]
    running = bool(data.get("running"))
    lines.append(f"状态：{'运行中' if running else '空闲'}")
    if data.get("streaming"):
        lines.append(f"当前输出：{str(data.get('streaming'))[:800]}")
    permissions = data.get("permissions") if isinstance(data.get("permissions"), list) else []
    forms = data.get("forms") if isinstance(data.get("forms"), list) else []
    if permissions:
        lines.append(f"待处理权限确认：{len(permissions)} 个")
        for item in permissions[:3]:
            if isinstance(item, dict):
                lines.append(f"- {item.get('action') or item.get('title') or '确认'}：{str(item.get('message') or '')[:160]}")
    if forms:
        lines.append(f"待处理表单选择：{len(forms)} 个")
    if messages:
        lines.append("最近消息：")
        for msg in messages[-max(1, min(limit, 20)):]:
            text = msg["text"].replace("\n", " ")[:700]
            if not text and msg.get("tools"):
                tool_names = ", ".join(
                    str(t.get("name") or "tool") for t in msg["tools"][:5] if isinstance(t, dict)
                )
                text = f"[工具调用: {tool_names}]"
            if text:
                lines.append(f"- [{msg['role']}] {text}")
    else:
        lines.append("（暂无消息）")
    return "\n".join(lines)


async def opencode_list_machines(user_id: int, args: dict) -> MCPCallResponse:
    from core.wschannel import machines as machine_service
    from core.wschannel.hub import host_channel

    online = set(host_channel.machine_ids(user_id))
    rows = await machine_service.list_machines(user_id)
    lines = ["桌面设备："]
    seen = set()
    for row in rows:
        seen.add(row.machine_id)
        lines.append(
            f"- {row.machine_id}  {row.display_name()}  "
            f"{'在线' if row.machine_id in online else '离线'}"
        )
    for machine_id in online - seen:
        lines.append(f"- {machine_id}  {host_channel.machine_name(machine_id)}  在线")
    if len(lines) == 1:
        lines.append("（暂无桌面设备）")
    return _ok("\n".join(lines))


async def opencode_list_sessions(user_id: int, args: dict) -> MCPCallResponse:
    from core.wschannel import coding_sessions
    from core.wschannel.hub import host_channel

    machine_id = str(args.get("machine_id") or "").strip()
    limit = max(1, min(int(args.get("limit") or 15), 50))
    online = list(host_channel.machine_ids(user_id))
    targets = [machine_id] if machine_id else online

    sessions: list[dict] = []
    errors: list[str] = []
    for target in targets[:4]:
        if target not in online:
            errors.append(f"{target} 不在线")
            continue
        try:
            data = await _call_machine(user_id, target, "sessions.list", {"limit": limit}, timeout=15)
            for item in (data.get("sessions") or [])[:limit]:
                if not isinstance(item, dict):
                    continue
                sessions.append({
                    "session_id": str(item.get("id") or item.get("session_id") or ""),
                    "title": str(item.get("title") or "未命名会话"),
                    "project": str(item.get("project") or item.get("directory") or ""),
                    "running": bool(item.get("running") or item.get("busy")),
                    "machine_id": target,
                    "machine_name": host_channel.machine_name(target),
                })
        except Exception as exc:
            errors.append(f"{target}: {str(exc)[:100]}")
    if not sessions:
        try:
            rows = await coding_sessions.list_sessions(user_id)
            for row in rows[:limit]:
                if machine_id and row.machine_id != machine_id:
                    continue
                sessions.append({
                    "session_id": row.session_id,
                    "title": row.title or "未命名会话",
                    "project": row.project or "",
                    "running": bool(row.running),
                    "machine_id": row.machine_id,
                    "machine_name": host_channel.machine_name(row.machine_id),
                })
        except Exception:
            pass
    lines = ["OpenCode 会话："]
    for item in sessions[:limit]:
        state = "运行中" if item["running"] else "空闲"
        lines.append(
            f"- {item['session_id']}  [{state}]  {item['title']}  "
            f"项目：{item['project'] or '-'}  设备：{item['machine_name']}({item['machine_id']})"
        )
    if not sessions:
        lines.append("（没有找到会话，可先用 opencode_list_machines 查看设备，用 opencode_create_session 新建）")
    if errors:
        lines.append("部分设备请求失败：" + "；".join(errors))
    return _ok("\n".join(lines))


async def opencode_create_session(user_id: int, args: dict) -> MCPCallResponse:
    machine_id, err = await _resolve_machine(user_id, str(args.get("machine_id") or "") or None)
    if err:
        return _err(err)
    directory = str(args.get("directory") or args.get("project") or args.get("cwd") or "").strip()
    if not directory:
        return _err("缺少项目目录 directory（或 project）")
    title = str(args.get("title") or "").strip()
    try:
        data = await _call_machine(
            user_id,
            machine_id or "",
            "session.create",
            {"directory": directory, "title": title, "agent": "opencode"},
            timeout=90,
        )
    except Exception as exc:
        return _err(f"创建 OpenCode 会话失败：{exc}")
    session = data.get("session") if isinstance(data.get("session"), dict) else data
    session_id = str(session.get("id") or session.get("session_id") or "")
    return _ok(
        "\n".join([
            f"已创建 OpenCode 会话：{session_id}",
            f"设备：{machine_id}",
            f"项目：{directory}",
            f"标题：{session.get('title') or title or '-'}",
            "用 opencode_send_prompt 发送任务，或用 opencode_wait_session 等待并读取结果。",
        ])
    )


async def opencode_send_prompt(user_id: int, args: dict) -> MCPCallResponse:
    machine_id = str(args.get("machine_id") or "").strip()
    session_id = str(args.get("session_id") or "").strip()
    text = str(args.get("text") or args.get("instruction") or args.get("prompt") or "").strip()
    if not text:
        return _err("text/instruction 必填")
    if not session_id:
        # Convenience: create a session in project directory and send in one call.
        directory = str(args.get("directory") or args.get("project") or "").strip()
        if not directory:
            return _err("需要 session_id，或提供 directory 自动新建会话")
        created = await opencode_create_session(user_id, {
            "machine_id": machine_id or None,
            "directory": directory,
            "title": args.get("title") or text[:30],
        })
        if created.isError:
            return created
        import re

        m = re.search(r"OpenCode 会话：(\S+)", created.content[0].text if created.content else "")
        if not m:
            return _err("创建会话成功但未解析到 session_id，请用 opencode_list_sessions 查看")
        session_id = m.group(1)
        # Resolve machine again after creation
        machine_id, err = await _resolve_machine(user_id, machine_id or None)
        if err:
            return _err(err)
    machine_id, err = await _resolve_machine(user_id, machine_id or None)
    if err:
        return _err(err)
    agent = await _session_agent(user_id, machine_id or "", session_id)
    try:
        data = await _call_machine(
            user_id,
            machine_id or "",
            "session.prompt",
            {"agent": agent, "session_id": session_id, "text": text},
            timeout=90,
        )
    except Exception as exc:
        return _err(f"发送到 OpenCode 失败：{exc}")
    try:
        from core.wschannel import coding_sessions

        await coding_sessions.set_running(user_id, machine_id or "", session_id, True)
    except Exception:
        pass
    accepted = data.get("accepted")
    return _ok(
        "\n".join([
            f"已向 OpenCode 会话 {session_id} 发送任务（设备 {machine_id}）。",
            f"状态：{'已接受，运行中' if accepted else '已发送'}",
            "需要结果时调用 opencode_wait_session(machine_id, session_id) 或 opencode_session_history。",
        ])
    )


async def opencode_interrupt_session(user_id: int, args: dict) -> MCPCallResponse:
    machine_id, err = await _resolve_machine(user_id, str(args.get("machine_id") or "") or None)
    if err:
        return _err(err)
    session_id = str(args.get("session_id") or "").strip()
    if not session_id:
        return _err("session_id 必填")
    agent = await _session_agent(user_id, machine_id or "", session_id)
    try:
        await _call_machine(
            user_id,
            machine_id or "",
            "session.interrupt",
            {"agent": agent, "session_id": session_id},
            timeout=30,
        )
        from core.wschannel import coding_sessions

        await coding_sessions.set_running(user_id, machine_id or "", session_id, False)
    except Exception as exc:
        return _err(f"中断失败：{exc}")
    return _ok(f"已中断 OpenCode 会话 {session_id}")


async def opencode_session_history(user_id: int, args: dict) -> MCPCallResponse:
    machine_id, err = await _resolve_machine(user_id, str(args.get("machine_id") or "") or None)
    if err:
        return _err(err)
    session_id = str(args.get("session_id") or "").strip()
    if not session_id:
        return _err("session_id 必填")
    agent = await _session_agent(user_id, machine_id or "", session_id)
    limit = max(1, min(int(args.get("limit") or 8), 20))
    try:
        data = await _call_machine(
            user_id,
            machine_id or "",
            "session.history",
            {"agent": agent, "session_id": session_id, "limit": max(limit, 20)},
            timeout=45,
        )
    except Exception as exc:
        return _err(f"读取 OpenCode 会话失败：{exc}")
    return _ok(_format_history(session_id, data, limit=limit))


async def opencode_wait_session(user_id: int, args: dict) -> MCPCallResponse:
    import time

    machine_id, err = await _resolve_machine(user_id, str(args.get("machine_id") or "") or None)
    if err:
        return _err(err)
    session_id = str(args.get("session_id") or "").strip()
    if not session_id:
        return _err("session_id 必填")
    try:
        timeout = max(5, min(int(args.get("timeout_seconds") or 60), 120))
    except (TypeError, ValueError):
        timeout = 60
    agent = await _session_agent(user_id, machine_id or "", session_id)
    deadline = time.monotonic() + timeout
    data: dict = {}
    while True:
        try:
            data = await _call_machine(
                user_id,
                machine_id or "",
                "session.history",
                {"agent": agent, "session_id": session_id, "limit": 12},
                timeout=20,
            )
        except Exception as exc:
            return _err(f"等待 OpenCode 会话失败：{exc}")
        if not data.get("running") or time.monotonic() >= deadline:
            break
        await asyncio.sleep(3)
    timed_out = bool(data.get("running"))
    prefix = "等待超时，OpenCode 仍在运行：\n" if timed_out else ""
    return _ok(prefix + _format_history(session_id, data, limit=6))


TOOLS = [
    (
        MCPTool(
            name="opencode_list_machines",
            description=(
                "列出用户的桌面设备（在线/离线），用于选择要指挥的 OpenCode 所在电脑。"
                "OpenCode 运行在桌面端时先用本工具或 opencode_list_sessions。"
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
        opencode_list_machines,
    ),
    (
        MCPTool(
            name="opencode_list_sessions",
            description=(
                "列出桌面端 OpenCode 的会话（会话 id、标题、项目、运行状态、所在设备）。"
                "用户说“看看 OpenCode 在做什么/有哪些会话/让它继续改”时使用。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "machine_id": {"type": "string", "description": "可选，桌面设备 id"},
                    "limit": {"type": "integer", "description": "返回条数，默认 15"},
                },
            },
        ),
        opencode_list_sessions,
    ),
    (
        MCPTool(
            name="opencode_create_session",
            description=(
                "在桌面设备的 OpenCode 中新建一个编码会话。需要项目目录 directory；"
                "之后可用 opencode_send_prompt 下达任务。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "machine_id": {"type": "string", "description": "可选，桌面设备 id"},
                    "directory": {"type": "string", "description": "项目绝对路径/目录"},
                    "title": {"type": "string", "description": "可选会话标题"},
                },
                "required": ["directory"],
            },
        ),
        opencode_create_session,
    ),
    (
        MCPTool(
            name="opencode_send_prompt",
            description=(
                "指挥桌面端 OpenCode 执行任务：向指定会话发送指令；"
                "如果没给 session_id，可提供 directory 自动新建会话并发送。"
                "适用于让 OpenCode 修改代码、调查仓库、跑测试等。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "machine_id": {"type": "string", "description": "可选，桌面设备 id"},
                    "session_id": {"type": "string", "description": "OpenCode 会话 id"},
                    "directory": {"type": "string", "description": "没有 session_id 时用于新建会话的项目目录"},
                    "text": {"type": "string", "description": "要交给 OpenCode 的任务说明"},
                    "title": {"type": "string", "description": "新建会话时的标题（可选）"},
                },
                "required": ["text"],
            },
        ),
        opencode_send_prompt,
    ),
    (
        MCPTool(
            name="opencode_session_history",
            description=(
                "读取 OpenCode 会话最近消息、当前输出、待处理的权限确认/表单，"
                "用于查看 OpenCode 做到哪一步或汇总结果。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "machine_id": {"type": "string", "description": "可选，桌面设备 id"},
                    "session_id": {"type": "string", "description": "OpenCode 会话 id"},
                    "limit": {"type": "integer", "description": "返回最近消息条数，默认 8"},
                },
                "required": ["session_id"],
            },
        ),
        opencode_session_history,
    ),
    (
        MCPTool(
            name="opencode_wait_session",
            description=(
                "等待 OpenCode 会话执行完成并返回最新结果（最多等待 120 秒）。"
                "适合把任务交给 OpenCode 后等它完成再向用户汇报。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "machine_id": {"type": "string", "description": "可选，桌面设备 id"},
                    "session_id": {"type": "string", "description": "OpenCode 会话 id"},
                    "timeout_seconds": {"type": "integer", "description": "最长等待秒数，默认 60，最大 120"},
                },
                "required": ["session_id"],
            },
        ),
        opencode_wait_session,
    ),
    (
        MCPTool(
            name="opencode_interrupt_session",
            description="中断/停止桌面端某个正在运行的 OpenCode 会话。",
            inputSchema={
                "type": "object",
                "properties": {
                    "machine_id": {"type": "string", "description": "可选，桌面设备 id"},
                    "session_id": {"type": "string", "description": "OpenCode 会话 id"},
                },
                "required": ["session_id"],
            },
        ),
        opencode_interrupt_session,
    ),
]
