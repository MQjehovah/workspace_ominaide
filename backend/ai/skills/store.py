"""Persist user-created Agent Skills (SKILL.md) under settings.skills_dir."""

from __future__ import annotations

import re
import secrets
import shutil
from pathlib import Path

import yaml

from core.config.settings import settings

_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,59}$")


def skills_root() -> Path:
    root = Path(settings.skills_dir)
    if not root.is_absolute():
        root = Path.cwd() / root
    return root


def user_skill_dir(user_id: int, key: str) -> Path:
    return skills_root() / "users" / str(user_id) / key


def normalize_key(value: str | None, name: str = "") -> str:
    raw = str(value or "").strip().lower()
    if raw:
        raw = re.sub(r"[^a-z0-9-]+", "-", raw).strip("-")
        if not _KEY_RE.match(raw):
            raise ValueError("key 需为小写字母/数字/连字符，2-60 个字符")
        return raw
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")[:40].strip("-")
    if slug and _KEY_RE.match(slug):
        return slug
    return "custom-" + secrets.token_hex(3)


def write_user_skill(
    user_id: int,
    *,
    key: str | None,
    name: str,
    description: str,
    instructions: str,
    allowed_tools: list[str] | None = None,
    inputs: dict | None = None,
    outputs: dict | None = None,
    create_only: bool = False,
) -> dict:
    from ai.skills.loader import get_skill

    key = normalize_key(key, name)
    existing = get_skill(key, user_id=user_id)
    if existing is not None:
        if existing.scope == "builtin":
            raise ValueError(f"技能 {key} 与内置技能重名，请换一个 key")
        if create_only and existing.scope == "user" and existing.owner_id == user_id:
            raise ValueError(f"技能 {key} 已存在，请用 skill_update 修改")
    elif not create_only:
        raise ValueError(f"技能 {key} 不存在，请先用 skill_create 创建")

    meta: dict = {
        "name": key,
        "description": description,
        "display_name": name,
        "version": "1.0.0",
        "metadata": {"display_name": name, "created_by": "assistant"},
    }
    if allowed_tools:
        meta["allowed-tools"] = [str(t) for t in allowed_tools if str(t).strip()]
    if inputs:
        meta["inputs"] = inputs
    if outputs:
        meta["outputs"] = outputs
    front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip()
    content = "---\n" + front + "\n---\n\n" + instructions.strip() + "\n"

    target_dir = user_skill_dir(user_id, key)
    target_dir.mkdir(parents=True, exist_ok=True)
    tmp = target_dir / "SKILL.md.tmp"
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(target_dir / "SKILL.md")
    return {
        "key": key,
        "name": name,
        "description": description,
        "allowed_tools": allowed_tools or [],
        "inputs": inputs or {},
        "outputs": outputs or {},
    }


def delete_user_skill(user_id: int, key: str) -> bool:
    key = str(key or "").strip()
    if not _KEY_RE.match(key):
        return False
    target = user_skill_dir(user_id, key)
    if not target.is_dir():
        return False
    shutil.rmtree(target)
    return True
