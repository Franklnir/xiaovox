"""MCP tool registration for self-learning skills & smart history recall."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from src.logging import get_logger
from src.mcp.tooling import McpTool, Property, PropertyList, PropertyType

from .service import SkillMemoryService

logger = get_logger()


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def register_skill_tools(
    add_tool: Callable[[McpTool], None],
    service: SkillMemoryService | None = None,
) -> SkillMemoryService:
    """Register skills.* MCP tools for saving/finding skills and fuzzy website/history recall."""
    svc = service if service is not None else SkillMemoryService()

    async def _find(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.find_references(
                    str(args.get("query") or ""),
                    limit=int(args.get("limit", 8) or 8),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _save(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.save_skill(
                    str(args.get("name") or ""),
                    str(args.get("description") or ""),
                    target_or_url=str(args.get("target_or_url") or ""),
                    aliases=str(args.get("aliases") or ""),
                    steps=str(args.get("steps") or ""),
                    tool_hint=str(args.get("tool_hint") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _get(args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.get_skill(str(args.get("name") or "")))
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _list(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.list_skills(
                    str(args.get("query") or ""),
                    limit=int(args.get("limit", 15) or 15),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _delete(args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.delete_skill(str(args.get("name") or "")))
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    tools = [
        McpTool(
            "skills.find",
            "ALWAYS call when unsure about a website name/alias (e.g. 'Simbar' -> SIMBA) or SOP: fuzzy-searches saved skills, past successful runs, and Ego Lite browser history/bookmarks.",
            PropertyList(
                [
                    Property("query", PropertyType.STRING),
                    Property(
                        "limit",
                        PropertyType.INTEGER,
                        default_value=8,
                        min_value=1,
                        max_value=25,
                    ),
                ]
            ),
            _find,
        ),
        McpTool(
            "skills.save",
            "Teach/save a reusable skill, website alias (e.g. name='SIMBA', aliases='simbar, bimbingan', target_or_url='https://...'), or multi-step SOP so XiaoVox remembers it next time.",
            PropertyList(
                [
                    Property("name", PropertyType.STRING),
                    Property("description", PropertyType.STRING, default_value=""),
                    Property("target_or_url", PropertyType.STRING, default_value=""),
                    Property("aliases", PropertyType.STRING, default_value=""),
                    Property("steps", PropertyType.STRING, default_value=""),
                    Property("tool_hint", PropertyType.STRING, default_value=""),
                ]
            ),
            _save,
        ),
        McpTool(
            "skills.get",
            "Read a saved skill or SOP by name (supports fuzzy match).",
            PropertyList([Property("name", PropertyType.STRING)]),
            _get,
        ),
        McpTool(
            "skills.list",
            "List saved skills, SOPs, and top learned websites/actions (or filter with query).",
            PropertyList(
                [
                    Property("query", PropertyType.STRING, default_value=""),
                    Property(
                        "limit",
                        PropertyType.INTEGER,
                        default_value=15,
                        min_value=1,
                        max_value=50,
                    ),
                ]
            ),
            _list,
        ),
        McpTool(
            "skills.delete",
            "Delete a saved skill by exact name.",
            PropertyList([Property("name", PropertyType.STRING)]),
            _delete,
        ),
    ]

    for tool in tools:
        add_tool(tool)
    logger.info("已注册 %d 个自学习技能与记忆 MCP 工具 (skills.*)", len(tools))
    return svc
