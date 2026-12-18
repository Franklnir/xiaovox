"""MCP tool registration for Ego Lite (ego-browser) automation."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from src.logging import get_logger
from src.mcp.tooling import McpTool, Property, PropertyList, PropertyType

from .service import EgoBrowserService

logger = get_logger()


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def register_ego_tools(
    add_tool: Callable[[McpTool], None],
    service: EgoBrowserService | None = None,
    memory_service=None,
) -> EgoBrowserService:
    """Register ego.* Ego Lite browser automation MCP tools."""
    svc = (
        service
        if service is not None
        else EgoBrowserService(memory_service=memory_service)
    )

    async def _find(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.find_website(
                    str(args.get("query") or ""),
                    limit=int(args.get("limit", 5) or 5),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _open(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.open_url(
                    str(args.get("url") or ""),
                    space=str(args.get("space") or "xiaovox"),
                    page_label=str(args.get("page_label") or "p1"),
                    new_tab=bool(args.get("new_tab", False)),
                    snapshot_scope=str(args.get("snapshot_scope") or "viewport"),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _snapshot(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.snapshot(
                    space=str(args.get("space") or "xiaovox"),
                    page_label=str(args.get("page_label") or "p1"),
                    scope=str(args.get("scope") or "viewport"),
                    root=str(args.get("root") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _act(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.act(
                    str(args.get("action") or ""),
                    target=str(args.get("target") or ""),
                    value=str(args.get("value") or ""),
                    space=str(args.get("space") or "xiaovox"),
                    page_label=str(args.get("page_label") or "p1"),
                    wait_selector=str(args.get("wait_selector") or ""),
                    wait_url=str(args.get("wait_url") or ""),
                    snapshot_after=bool(args.get("snapshot_after", True)),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _spaces(_args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.list_spaces())
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _import_profile(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.import_profile(
                    browser=str(args.get("browser") or "chrome"),
                    profile=str(args.get("profile") or "Default"),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _finish(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.finish_space(
                    space=str(args.get("space") or "xiaovox"),
                    keep_pages=str(args.get("keep_pages") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _run_script(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.run_script(
                    str(args.get("script") or ""),
                    timeout_seconds=int(args.get("timeout_seconds", 45) or 45),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _guide(args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.guide(str(args.get("section") or "")))
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _batch(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.batch(
                    args.get("steps") or "[]",
                    space=str(args.get("space") or "xiaovox"),
                    page_label=str(args.get("page_label") or "p1"),
                    snapshot_after=bool(args.get("snapshot_after", True)),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    tools = [
        McpTool(
            "ego.find",
            "Fuzzy-search a website URL by nickname/title (e.g. 'Simbar' -> SIMBA, 'Edlink') across saved skills, learned memory, and Ego Lite history/bookmarks.",
            PropertyList(
                [
                    Property("query", PropertyType.STRING),
                    Property(
                        "limit",
                        PropertyType.INTEGER,
                        default_value=5,
                        min_value=1,
                        max_value=15,
                    ),
                ]
            ),
            _find,
        ),
        McpTool(
            "ego.open",
            "Start here for web tasks (no need to call ego.spaces/ego.snapshot first): opens URL or nickname (auto-resolves 'Simbar'->SIMBA) in Ego Lite, records visit, and returns compact @ref snapshot.",
            PropertyList(
                [
                    Property("url", PropertyType.STRING),
                    Property("space", PropertyType.STRING, default_value="xiaovox"),
                    Property("page_label", PropertyType.STRING, default_value="p1"),
                    Property("new_tab", PropertyType.BOOLEAN, default_value=False),
                    Property("snapshot_scope", PropertyType.STRING, default_value="only_within_viewport"),
                ]
            ),
            _open,
        ),
        McpTool(
            "ego.snapshot",
            "Read interactive elements (@ref, roles, text) of an Ego Lite page. scope: only_within_viewport | full_page | subtree (with root='@12' for iframes). Use scope='full_page' or ego.act(action='scroll') instead of desktop.scroll.",
            PropertyList(
                [
                    Property("space", PropertyType.STRING, default_value="xiaovox"),
                    Property("page_label", PropertyType.STRING, default_value="p1"),
                    Property("scope", PropertyType.STRING, default_value="only_within_viewport"),
                    Property("root", PropertyType.STRING, default_value=""),
                ]
            ),
            _snapshot,
        ),
        McpTool(
            "ego.act",
            "Perform one action on Ego Lite and return compact updated snapshot (or fresh refs on error). action: click|dblclick|hover|fill|select|press|paste|scroll|eval|back|forward|reload. Always use ego.act(action='scroll') — NEVER desktop.scroll — to scroll an Ego Lite page. Prefer ego.batch for 2+ steps.",
            PropertyList(
                [
                    Property("action", PropertyType.STRING),
                    Property("target", PropertyType.STRING, default_value=""),
                    Property("value", PropertyType.STRING, default_value=""),
                    Property("space", PropertyType.STRING, default_value="xiaovox"),
                    Property("page_label", PropertyType.STRING, default_value="p1"),
                    Property("wait_selector", PropertyType.STRING, default_value=""),
                    Property("wait_url", PropertyType.STRING, default_value=""),
                    Property("snapshot_after", PropertyType.BOOLEAN, default_value=True),
                ]
            ),
            _act,
        ),
        McpTool(
            "ego.batch",
            "Run 2-15 browser steps in ONE fast call (e.g. fill + fill + click + press). steps: JSON array of {action, target?, value?, wait_selector?, wait_url?}.",
            PropertyList(
                [
                    Property("steps", PropertyType.STRING),
                    Property("space", PropertyType.STRING, default_value="xiaovox"),
                    Property("page_label", PropertyType.STRING, default_value="p1"),
                    Property("snapshot_after", PropertyType.BOOLEAN, default_value=True),
                ]
            ),
            _batch,
        ),
        McpTool(
            "ego.spaces",
            "List open Ego Lite TaskSpaces, user/agent tabs, and importable Chrome/Edge/Brave profiles.",
            PropertyList(),
            _spaces,
        ),
        McpTool(
            "ego.import_profile",
            "Import cookies, logins, and bookmarks from Chrome, Edge, or Brave into Ego Lite (browser: chrome|edge|brave).",
            PropertyList(
                [
                    Property("browser", PropertyType.STRING, default_value="chrome"),
                    Property("profile", PropertyType.STRING, default_value="Default"),
                ]
            ),
            _import_profile,
        ),
        McpTool(
            "ego.finish",
            "Finish an Ego Lite TaskSpace when done (closes agent tabs unless listed in comma-separated keep_pages like 'p1').",
            PropertyList(
                [
                    Property("space", PropertyType.STRING, default_value="xiaovox"),
                    Property("keep_pages", PropertyType.STRING, default_value=""),
                ]
            ),
            _finish,
        ),
        McpTool(
            "ego.run_script",
            "Execute a multi-step Ego Lite JavaScript script directly via ego-browser Node runtime (for complex loops, uploads, downloads, page.fetch, or page.cdp). Call ego.guide first if unsure about syntax.",
            PropertyList(
                [
                    Property("script", PropertyType.STRING),
                    Property(
                        "timeout_seconds",
                        PropertyType.INTEGER,
                        default_value=45,
                        min_value=5,
                        max_value=300,
                    ),
                ]
            ),
            _run_script,
        ),
        McpTool(
            "ego.guide",
            "Read the official Ego Lite (ego-browser) JavaScript API guide (optionally filtered by section like 'selector', 'download', 'upload', 'cdp').",
            PropertyList([Property("section", PropertyType.STRING, default_value="")]),
            _guide,
        ),
    ]

    for tool in tools:
        add_tool(tool)
    logger.info("已注册 %d 个 Ego Lite 浏览器 MCP 工具 (ego.*)", len(tools))
    return svc
