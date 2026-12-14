import json
from ai.mcp.core import MCPCallResponse, MCPContent, MCPResource
from ai.mcp.registry import tool_registry, MCPTool
from plugins.files.backend.service import get_files, get_file as get_file_record, get_download_url
from plugins.files.backend.schemas import FileQueryParams


async def search_files(user_id: int, args: dict) -> MCPCallResponse:
    """Semantic file search using Qdrant, with fallback to filename search."""
    query = args.get("query", "")
    limit = args.get("limit", 10)

    results = []

    try:
        from ai.retrieval.qdrant_index import search_similar
        semantic_results = await search_similar(
            user_id=user_id,
            query=query,
            limit=limit,
        )
        if semantic_results:
            results = semantic_results
    except Exception:
        pass

    if not results:
        from sqlalchemy import select, or_
        from plugins.files.backend.models import File
        from core.database.session import async_session

        async with async_session() as db:
            q = select(File).where(File.user_id == user_id, File.status == "active")
            if query:
                like = f"%{query}%"
                q = q.where(File.original_name.ilike(like))
            q = q.limit(limit)
            result = await db.execute(q)
            files = list(result.scalars().all())

        results = [
            {
                "file_id": f.id,
                "filename": f.original_name,
                "file_size": f.size,
                "mime_type": f.mime_type,
                "score": 0.0,
            }
            for f in files
        ]

    return MCPCallResponse(content=[MCPContent(text=json.dumps(results, ensure_ascii=False, default=str))])


async def list_files(user_id: int, args: dict) -> MCPCallResponse:
    """List files with filters."""
    from core.database.session import async_session
    async with async_session() as db:
        params = FileQueryParams(
            page=args.get("page", 1),
            page_size=args.get("limit", 50),
            status=args.get("status", "active"),
            mime_type=args.get("mime_type"),
        )
        files, total = await get_files(db, user_id, params)

    results = [
        {
            "id": f.id,
            "name": f.original_name,
            "size": f.size,
            "mime_type": f.mime_type,
            "is_favorite": f.is_favorite,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        for f in files
    ]
    return MCPCallResponse(content=[MCPContent(text=json.dumps({"files": results, "total": total}, ensure_ascii=False, default=str))])


async def get_file_info(user_id: int, args: dict) -> MCPCallResponse:
    """Get detailed info about a specific file."""
    file_id = args.get("file_id")
    if not file_id:
        return MCPCallResponse(isError=True, content=[MCPContent(text="file_id is required")])

    from core.database.session import async_session
    async with async_session() as db:
        f = await get_file_record(db, user_id, file_id)
        if not f:
            return MCPCallResponse(isError=True, content=[MCPContent(text="File not found")])

        result = {
            "id": f.id,
            "name": f.original_name,
            "size": f.size,
            "mime_type": f.mime_type,
            "bucket": f.bucket,
            "object_key": f.object_key,
            "tags": f.tags,
            "is_favorite": f.is_favorite,
            "status": f.status,
            "created_at": f.created_at.isoformat() if f.created_at else None,
            "updated_at": f.updated_at.isoformat() if f.updated_at else None,
        }
    return MCPCallResponse(content=[MCPContent(text=json.dumps(result, ensure_ascii=False, default=str))])


async def get_file_download(user_id: int, args: dict) -> MCPCallResponse:
    """Get a presigned download URL for a file."""
    file_id = args.get("file_id")
    if not file_id:
        return MCPCallResponse(isError=True, content=[MCPContent(text="file_id is required")])

    from core.database.session import async_session
    async with async_session() as db:
        f = await get_file_record(db, user_id, file_id)
        if not f:
            return MCPCallResponse(isError=True, content=[MCPContent(text="File not found")])
        url = await get_download_url(f)

    return MCPCallResponse(content=[MCPContent(text=json.dumps({
        "download_url": url,
        "filename": f.original_name,
    }, ensure_ascii=False))])


async def share_file(user_id: int, args: dict) -> MCPCallResponse:
    """Create a public read-only link for a file (by id, or by name)."""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from core.database.session import async_session
    from core.minio.client import minio_client, public_minio_url
    from plugins.files.backend.models import File

    raw_id = args.get("file_id")
    name = str(args.get("name") or args.get("query") or "").strip()
    try:
        hours = int(args.get("expires_hours") or 168)
    except (TypeError, ValueError):
        hours = 168
    hours = max(1, min(hours, 24 * 30))

    if minio_client is None:
        return MCPCallResponse(isError=True, content=[MCPContent(text="文件服务暂时不可用（MinIO 未就绪）")])

    file_record = None
    async with async_session() as db:
        if raw_id not in (None, ""):
            try:
                file_id = int(raw_id)
            except (TypeError, ValueError):
                return MCPCallResponse(isError=True, content=[MCPContent(text="file_id 必须是整数")])
            file_record = await get_file_record(db, user_id, file_id)
            if file_record is None or file_record.is_folder:
                return MCPCallResponse(isError=True, content=[MCPContent(text=f"文件 #{file_id} 不存在")])
        elif name:
            rows = await db.execute(
                select(File)
                .where(
                    File.user_id == user_id,
                    File.status == "active",
                    File.is_folder.is_(False),
                    File.original_name.ilike(f"%{name}%"),
                )
                .order_by(File.updated_at.desc())
                .limit(10)
            )
            matches = list(rows.scalars().all())
            if not matches:
                return MCPCallResponse(isError=True, content=[MCPContent(text=f"没有找到名称包含「{name}」的文件")])
            if len(matches) > 1:
                return MCPCallResponse(content=[MCPContent(text=json.dumps({
                    "matches": [{"file_id": f.id, "name": f.original_name, "size": f.size} for f in matches],
                    "message": "匹配到多个文件，请用 file_id 指定要分享的文件",
                }, ensure_ascii=False))])
            file_record = matches[0]
        else:
            return MCPCallResponse(isError=True, content=[MCPContent(text="请提供 file_id 或 name")])

        url = minio_client.presigned_get_object(
            file_record.bucket,
            file_record.object_key,
            expires=timedelta(hours=hours),
        )
        url = public_minio_url(url)

    expires_at = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
    return MCPCallResponse(content=[MCPContent(text=json.dumps({
        "ok": True,
        "file_id": file_record.id,
        "filename": file_record.original_name,
        "url": url,
        "expires_hours": hours,
        "expires_at": expires_at,
        "message": f"已生成《{file_record.original_name}》的公开分享链接，{hours} 小时内有效。任何拿到链接的人都可以下载该文件。",
    }, ensure_ascii=False))])
