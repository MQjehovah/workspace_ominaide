"""Register all core MCP tools at startup."""

from ai.mcp.registry import tool_registry
from ai.mcp.core import MCPTool
from ai.mcp.tools.files import search_files, list_files, get_file_info, get_file_download, share_file
from ai.mcp.tools.context_tool import get_system_context
from ai.mcp.tools.knowledge import TOOLS as KNOWLEDGE_TOOLS
from ai.mcp.tools.personal import TOOLS as PERSONAL_TOOLS
from ai.mcp.tools.productivity import TOOLS as PRODUCTIVITY_TOOLS
from ai.mcp.tools.documents import TOOLS as DOCUMENT_TOOLS
from ai.mcp.tools.coding import TOOLS as CODING_TOOLS
from ai.mcp.tools.web import TOOLS as WEB_TOOLS
from ai.mcp.tools.management import TOOLS as MANAGEMENT_TOOLS
from ai.mcp.tools.system import TOOLS as SYSTEM_TOOLS
from ai.mcp.tools.notifications import TOOLS as NOTIFICATION_TOOLS
from ai.mcp.tools.chat_history import TOOLS as CHAT_HISTORY_TOOLS
from ai.mcp.tools.objects import TOOLS as OBJECT_TOOLS
from ai.mcp.tools.schedule import TOOLS as SCHEDULE_TOOLS
from ai.mcp.tools.skills import TOOLS as SKILL_TOOLS
from ai.mcp.tools.local import TOOLS as LOCAL_TOOLS
from ai.mcp.tools.google import TOOLS as GOOGLE_TOOLS
from ai.mcp.tools.opencode_agents import TOOLS as OPENCODE_AGENT_TOOLS
from ai.mcp.gateway import TOOLS as GATEWAY_TOOL_DEFS


def register_core_tools():
    for tool, handler in KNOWLEDGE_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in PERSONAL_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in PRODUCTIVITY_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in DOCUMENT_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in CODING_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in WEB_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in MANAGEMENT_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in SYSTEM_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in NOTIFICATION_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in CHAT_HISTORY_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in OBJECT_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in SCHEDULE_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in SKILL_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in LOCAL_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in GOOGLE_TOOLS:
        # External authorization plugin, but still a plugin tool.
        tool.source = "plugin"
        tool_registry.register(tool, handler)
    for tool, handler in OPENCODE_AGENT_TOOLS:
        tool_registry.register(tool, handler)
    for tool, handler in GATEWAY_TOOL_DEFS:
        tool_registry.register(tool, handler)
    from core.wschannel import vibecoding as vibecoding_relay
    from core.wschannel.local_tools import register_channel

    register_channel()
    vibecoding_relay.register_channel()
    tool_registry.register(
        MCPTool(
            name="search_files",
            description="Search for files by name or keyword. Returns matching files with metadata.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query (filename or keyword)"},
                    "limit": {"type": "integer", "description": "Maximum number of results", "default": 10},
                },
                "required": ["query"],
            },
        ),
        search_files,
    )

    tool_registry.register(
        MCPTool(
            name="list_files",
            description="List files with optional filters (type, status).",
            inputSchema={
                "type": "object",
                "properties": {
                    "mime_type": {"type": "string", "description": "Filter by MIME type prefix (e.g. 'image/', 'application/pdf')"},
                    "status": {"type": "string", "description": "File status: active or trash", "default": "active"},
                    "limit": {"type": "integer", "description": "Max results", "default": 50},
                    "page": {"type": "integer", "description": "Page number", "default": 1},
                },
            },
        ),
        list_files,
    )

    tool_registry.register(
        MCPTool(
            name="share_file",
            description=(
                "为文件生成公开只读分享链接（可直接下载）。可按 file_id 或文件名查找；"
                "默认 168 小时有效，最长 30 天。用户说\"把这个文件分享/发个链接\"时调用，"
                "生成后把链接原样返回给用户。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "file_id": {"type": "integer", "description": "文件 ID（推荐，可先用 search_files 获取）"},
                    "name": {"type": "string", "description": "文件名（可部分匹配），不确定 ID 时使用"},
                    "expires_hours": {"type": "integer", "description": "有效期小时数，默认 168（7 天），最大 720"},
                },
            },
        ),
        share_file,
    )

    tool_registry.register(
        MCPTool(
            name="get_file",
            description="Get detailed information about a specific file by ID.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_id": {"type": "integer", "description": "File ID"},
                },
                "required": ["file_id"],
            },
        ),
        get_file_info,
    )

    tool_registry.register(
        MCPTool(
            name="get_file_download_url",
            description="Get a temporary download URL for a file.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_id": {"type": "integer", "description": "File ID"},
                },
                "required": ["file_id"],
            },
        ),
        get_file_download,
    )

    tool_registry.register(
        MCPTool(
            name="get_system_context",
            description="Get current system context: user stats, available capabilities, and timestamp.",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        get_system_context,
    )
