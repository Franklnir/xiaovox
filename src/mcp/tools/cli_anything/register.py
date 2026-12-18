"""MCP tool registration for CLI-Anything app control."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from src.logging import get_logger
from src.mcp.tooling import McpTool, Property, PropertyList, PropertyType

from .service import CliAnythingService

logger = get_logger()


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def register_cli_anything_tools(
    add_tool: Callable[[McpTool], None],
    service: CliAnythingService | None = None,
) -> CliAnythingService:
    """Register CLI-Anything discovery, install, inspect, and execution MCP tools."""
    svc = service if service is not None else CliAnythingService()

    async def _list_installed(_args: dict[str, Any]) -> str:
        return _dump(await svc.list_installed())

    async def _search(args: dict[str, Any]) -> str:
        query = str(args.get("query") or "").strip()
        limit = int(args.get("limit", 10) or 10)
        try:
            return _dump(await svc.search(query, limit=limit))
        except Exception as exc:
            logger.error("cli_anything.search gagal: %s", exc, exc_info=True)
            return _dump({"status": "error", "message": str(exc)})

    async def _install(args: dict[str, Any]) -> str:
        name = str(args.get("name") or "").strip()
        try:
            return _dump(await svc.install(name))
        except Exception as exc:
            logger.error("cli_anything.install gagal: %s", exc, exc_info=True)
            return _dump({"status": "error", "message": str(exc)})

    async def _help(args: dict[str, Any]) -> str:
        app = str(args.get("app") or "").strip()
        subcommand = str(args.get("subcommand") or "").strip()
        try:
            return _dump(await svc.get_help(app, subcommand=subcommand))
        except Exception as exc:
            logger.error("cli_anything.help gagal: %s", exc, exc_info=True)
            return _dump({"status": "error", "message": str(exc)})

    async def _run(args: dict[str, Any]) -> str:
        app = str(args.get("app") or "").strip()
        cli_args = str(args.get("args") or "").strip()
        use_json = bool(args.get("use_json", True))
        timeout_seconds = int(args.get("timeout_seconds", 30) or 30)
        try:
            return _dump(
                await svc.run(
                    app,
                    cli_args,
                    use_json=use_json,
                    timeout_seconds=timeout_seconds,
                )
            )
        except Exception as exc:
            logger.error("cli_anything.run gagal: %s", exc, exc_info=True)
            return _dump({"status": "error", "message": str(exc)})

    tools = [
        McpTool(
            "cli_anything.list_installed",
            "List installed CLI-Anything app controllers (cli-anything-*) ready to control apps via voice.",
            PropertyList(),
            _list_installed,
        ),
        McpTool(
            "cli_anything.search",
            "Search CLI-Anything Hub for agent-native app controllers (e.g. libreoffice, gimp, blender, drawio, vlc, audacity, browser).",
            PropertyList(
                [
                    Property("query", PropertyType.STRING),
                    Property(
                        "limit",
                        PropertyType.INTEGER,
                        default_value=10,
                        min_value=1,
                        max_value=30,
                    ),
                ]
            ),
            _search,
        ),
        McpTool(
            "cli_anything.install",
            "Install a CLI-Anything app controller by name from CLI-Hub so XiaoVox can control that app.",
            PropertyList([Property("name", PropertyType.STRING)]),
            _install,
        ),
        McpTool(
            "cli_anything.help",
            "Inspect --help subcommands and flags of an installed CLI-Anything app before calling cli_anything.run.",
            PropertyList(
                [
                    Property("app", PropertyType.STRING),
                    Property("subcommand", PropertyType.STRING, default_value=""),
                ]
            ),
            _help,
        ),
        McpTool(
            "cli_anything.run",
            "Execute a command on an installed CLI-Anything app controller (returns structured JSON output). For stateful file CLIs like drawio, pass --project \"<filepath>\" in args so changes auto-save, then call desktop.open_file to display it.",
            PropertyList(
                [
                    Property("app", PropertyType.STRING),
                    Property("args", PropertyType.STRING, default_value=""),
                    Property("use_json", PropertyType.BOOLEAN, default_value=True),
                    Property(
                        "timeout_seconds",
                        PropertyType.INTEGER,
                        default_value=30,
                        min_value=1,
                        max_value=120,
                    ),
                ]
            ),
            _run,
        ),
    ]

    for tool in tools:
        add_tool(tool)
    logger.info("已注册 %d 个 CLI-Anything MCP 工具 (cli_anything.*)", len(tools))
    return svc
