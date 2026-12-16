"""Meta-tools that let an agent discover and run its enabled Agent Skills."""

from __future__ import annotations

import json

from ai.mcp.core import MCPCallResponse, MCPContent, MCPTool


def _ok(text: str) -> MCPCallResponse:
    return MCPCallResponse(content=[MCPContent(text=text)])


def _err(text: str) -> MCPCallResponse:
    return MCPCallResponse(isError=True, content=[MCPContent(text=text)])


async def run_skill_tool(user_id: int, args: dict) -> dict:
    from ai.bots.context import (
        get_current_bot_id,
        get_current_run_id,
        get_current_session_id,
    )
    from ai.skills import runtime

    key = str(args.get("skill_key") or args.get("skill") or "").strip()
    if not key:
        return {"error": "skill_key is required"}
    bot_id = get_current_bot_id()
    if bot_id is None:
        return {"error": "no active bot context"}
    payload = args.get("input")
    if not isinstance(payload, dict):
        payload = {}
    try:
        result = await runtime.run_skill(
            user_id,
            bot_id,
            key,
            payload,
            parent_run_id=get_current_run_id(),
            session_id=get_current_session_id(),
        )
        return {"ok": True, **result}
    except Exception as exc:
        return {"error": str(exc)}


async def _current_bot(user_id: int):
    from ai.bots import registry
    from ai.bots.context import get_current_bot_id

    bot_id = get_current_bot_id()
    if bot_id is None:
        return None
    try:
        return await registry.get_active_bot(user_id, int(bot_id))
    except Exception:
        return None


def _score(query: str, skill) -> int:
    q = (query or "").strip().lower()
    if not q:
        return 0
    key = (skill.key or "").lower()
    name = (skill.name or "").lower()
    desc = (skill.description or "").lower()
    score = 0
    if q == key:
        score += 1000
    elif q in key:
        score += 600
    if q == name:
        score += 800
    elif q in name:
        score += 500
    if q in desc:
        score += 200
    for token in q.replace(",", " ").replace("，", " ").split():
        if token in key:
            score += 120
        if token in name:
            score += 80
        if token in desc:
            score += 40
    return score


async def skill_search(user_id: int, args: dict) -> MCPCallResponse:
    query = str(args.get("query") or "").strip()
    if not query:
        return _err("query 必填，例如 简报 / 复盘 / 会议")
    try:
        limit = int(args.get("limit") or 5)
    except (TypeError, ValueError):
        limit = 5
    limit = min(max(limit, 1), 20)

    from ai.skills import runtime

    bot = await _current_bot(user_id)
    if bot is None:
        return _err("没有激活的 Bot 上下文，无法检索技能")
    skills = await runtime.enabled_skills(bot)
    scored = [(_score(query, skill), skill) for skill in skills]
    scored = [item for item in scored if item[0] > 0]
    scored.sort(key=lambda item: (-item[0], item[1].key))
    items = [
        {
            "skill_key": skill.key,
            "name": skill.name,
            "description": skill.description,
            "inputs": skill.inputs,
            "outputs": skill.outputs,
            "allowed_tools": skill.allowed_tools,
            "scope": skill.scope,
        }
        for _, skill in scored[:limit]
    ]
    payload: dict = {"query": query, "skills": items}
    if not items:
        payload["hint"] = "没有匹配技能。换更短的关键词，或让用户在设置里启用相关技能。"
    return _ok(json.dumps(payload, ensure_ascii=False))


async def skill_call(user_id: int, args: dict) -> MCPCallResponse:
    key = str(args.get("skill_key") or args.get("skill") or "").strip()
    if not key:
        return _err("skill_key 必填；先调用 skill_search 获取")
    bot = await _current_bot(user_id)
    if bot is None:
        return _err("没有激活的 Bot 上下文，无法调用技能")
    from ai.skills import runtime

    enabled = {skill.key for skill in await runtime.enabled_skills(bot)}
    if key not in enabled:
        return _err(f"技能 {key} 不存在或未启用")
    payload = args.get("input")
    if not isinstance(payload, dict):
        payload = {}
    result = await run_skill_tool(user_id, {"skill_key": key, "input": payload})
    if isinstance(result, dict) and result.get("error"):
        return _err(str(result["error"]))
    return _ok(json.dumps(result, ensure_ascii=False))


async def _validate_tools(user_id: int, allowed: list) -> str | None:
    names = [str(t).strip() for t in (allowed or []) if str(t).strip()]
    if not names:
        return None
    from ai.mcp.registry import tool_registry

    known = {t.name for t in tool_registry.get_tools(user_id=user_id)}
    unknown = [t for t in names if t not in known]
    if unknown:
        return "未知工具: " + ", ".join(unknown[:8])
    return None


async def skill_create(user_id: int, args: dict) -> MCPCallResponse:
    """Create a reusable user skill (SKILL.md) from the conversation."""
    from ai.skills.store import write_user_skill

    name = str(args.get("name") or "").strip()
    description = str(args.get("description") or "").strip()
    instructions = str(args.get("instructions") or args.get("body") or "").strip()
    if not name or not description or not instructions:
        return _err("name、description、instructions 必填")
    raw_allowed = args.get("allowed_tools") or []
    if isinstance(raw_allowed, str):
        raw_allowed = [x.strip() for x in raw_allowed.split(",") if x.strip()]
    invalid = await _validate_tools(user_id, raw_allowed)
    if invalid:
        return _err(invalid)
    try:
        data = write_user_skill(
            user_id,
            key=args.get("key"),
            name=name,
            description=description,
            instructions=instructions,
            allowed_tools=[str(t).strip() for t in raw_allowed if str(t).strip()],
            inputs=args.get("inputs") if isinstance(args.get("inputs"), dict) else {},
            outputs=args.get("outputs") if isinstance(args.get("outputs"), dict) else {},
            create_only=True,
        )
    except ValueError as exc:
        return _err(str(exc))
    return _ok(json.dumps({
        "ok": True,
        **data,
        "message": f"技能「{name}」已创建（key={data['key']}），之后可用 skill_search 找到并用 skill_call 调用。",
    }, ensure_ascii=False))


async def skill_update(user_id: int, args: dict) -> MCPCallResponse:
    """Update an existing user-created skill."""
    from ai.skills.loader import get_skill
    from ai.skills.store import write_user_skill

    key = str(args.get("key") or args.get("skill_key") or "").strip()
    if not key:
        return _err("key 必填")
    existing = get_skill(key, user_id=user_id)
    if existing is None or existing.scope != "user" or existing.owner_id != user_id:
        return _err(f"只能修改你自己创建的技能（{key} 不存在或不是自定义技能）")
    name = str(args.get("name") or existing.name or key).strip()
    description = str(args.get("description") or existing.description).strip()
    instructions = str(args.get("instructions") or args.get("body") or existing.body).strip()
    allowed = args.get("allowed_tools")
    if allowed is None:
        allowed = existing.allowed_tools or []
    if isinstance(allowed, str):
        allowed = [x.strip() for x in allowed.split(",") if x.strip()]
    invalid = await _validate_tools(user_id, allowed)
    if invalid:
        return _err(invalid)
    inputs = args.get("inputs") if isinstance(args.get("inputs"), dict) else existing.inputs
    outputs = args.get("outputs") if isinstance(args.get("outputs"), dict) else existing.outputs
    try:
        data = write_user_skill(
            user_id,
            key=key,
            name=name,
            description=description,
            instructions=instructions,
            allowed_tools=[str(t).strip() for t in allowed if str(t).strip()],
            inputs=inputs,
            outputs=outputs,
            create_only=False,
        )
    except ValueError as exc:
        return _err(str(exc))
    return _ok(json.dumps({"ok": True, **data, "message": f"技能「{name}」已更新"}, ensure_ascii=False))


async def skill_delete(user_id: int, args: dict) -> MCPCallResponse:
    """Delete a user-created skill."""
    from ai.skills.loader import get_skill
    from ai.skills.store import delete_user_skill

    key = str(args.get("key") or args.get("skill_key") or "").strip()
    if not key:
        return _err("key 必填")
    existing = get_skill(key, user_id=user_id)
    if existing is None or existing.scope != "user" or existing.owner_id != user_id:
        return _err(f"只能删除你自己创建的技能（{key} 不存在或不是自定义技能）")
    if not delete_user_skill(user_id, key):
        return _err("删除失败")
    return _ok(json.dumps({"ok": True, "key": key, "message": f"技能 {key} 已删除"}, ensure_ascii=False))


TOOLS = [
    (
        MCPTool(
            name="skill_search",
            description=(
                "搜索当前 Bot 已启用的技能，返回 skill_key、描述和 input schema。"
                "技能不是工具：先用它发现技能，再用 skill_call 执行。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "关键词，例如 简报 / 复盘 / 会议",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "最多返回数量，默认 5，最大 20",
                    },
                },
                "required": ["query"],
            },
        ),
        skill_search,
    ),
    (
        MCPTool(
            name="skill_call",
            description=(
                "执行 skill_search 返回的技能。传 skill_key 和 input 对象。"
                "不要臆造技能 key；未检索到就先 skill_search。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "skill_key": {
                        "type": "string",
                        "description": "技能 key，例如 daily-brief",
                    },
                    "input": {
                        "type": "object",
                        "description": "技能输入参数，例如 {\"day\":\"2026-11-07\"}",
                    },
                },
                "required": ["skill_key"],
            },
        ),
        skill_call,
    ),
    (
        MCPTool(
            name="skill_create",
            description=(
                "创建一个可复用的个人技能（SKILL.md）。当用户说「以后每次/帮我创建一个技能/把这个流程记成技能」"
                "或希望把一套重复的工作流固定下来时调用。instructions 写清楚任务步骤、输入、输出和规则；"
                "allowed_tools 可列出该技能允许使用的工具名（如 search_files、note_get、web_search、list_events 等），"
                "留空则只用模型本身。创建后用 skill_search + skill_call 就能复用。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "技能 key（小写字母/数字/连字符，如 weekly-report），可省略自动生成"},
                    "name": {"type": "string", "description": "技能显示名称，如 周报生成"},
                    "description": {"type": "string", "description": "一句话说明技能做什么、什么时候用"},
                    "instructions": {"type": "string", "description": "完整技能说明（Markdown）：目标、步骤、规则、输出格式"},
                    "allowed_tools": {"type": "array", "items": {"type": "string"}, "description": "技能可用的工具名列表，可省略"},
                    "inputs": {"type": "object", "description": "输入参数说明/schema，可省略"},
                    "outputs": {"type": "object", "description": "输出格式说明/schema，可省略"},
                },
                "required": ["name", "description", "instructions"],
            },
        ),
        skill_create,
    ),
    (
        MCPTool(
            name="skill_update",
            description="修改你自己之前创建的技能（更新说明、规则或可用工具）。内置技能不能修改。",
            inputSchema={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "要修改的技能 key"},
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "instructions": {"type": "string"},
                    "allowed_tools": {"type": "array", "items": {"type": "string"}},
                    "inputs": {"type": "object"},
                    "outputs": {"type": "object"},
                },
                "required": ["key"],
            },
        ),
        skill_update,
    ),
    (
        MCPTool(
            name="skill_delete",
            description="删除你自己创建的自定义技能（内置技能不能删除）。",
            inputSchema={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "要删除的技能 key"},
                },
                "required": ["key"],
            },
        ),
        skill_delete,
    ),
    # Legacy single tool, kept for existing checkpoints and direct API callers.
    (
        MCPTool(
            name="skill",
            description=(
                "Run one of the Bot's enabled Agent Skills by key. "
                "Prefer skill_search + skill_call."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "skill_key": {
                        "type": "string",
                        "description": "Skill key, e.g. daily-brief",
                    },
                    "input": {
                        "type": "object",
                        "description": "Skill input, e.g. {\"day\":\"2026-11-07\"}",
                    },
                },
                "required": ["skill_key"],
            },
        ),
        run_skill_tool,
    ),
]
