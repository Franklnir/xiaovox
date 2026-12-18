"""MCP tool registration for coding, file editing, and script execution."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from src.logging import get_logger
from src.mcp.tooling import McpTool, Property, PropertyList, PropertyType

from .service import DevWorkspaceService

logger = get_logger()


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def register_dev_tools(
    add_tool: Callable[[McpTool], None],
    service: DevWorkspaceService | None = None,
) -> DevWorkspaceService:
    """Register dev.* coding, file manipulation, and command execution MCP tools."""
    svc = service if service is not None else DevWorkspaceService()

    async def _list_files(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.list_files(
                    str(args.get("path") or ""),
                    pattern=str(args.get("pattern") or ""),
                    limit=int(args.get("limit", 80) or 80),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _read_file(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.read_file(
                    str(args.get("path") or ""),
                    start_line=int(args.get("start_line", 1) or 1),
                    end_line=int(args.get("end_line", 80) or 80),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _write_file(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.write_file(
                    str(args.get("path") or ""),
                    str(args.get("content") or ""),
                    overwrite=bool(args.get("overwrite", True)),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _edit_file(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.edit_file(
                    str(args.get("path") or ""),
                    str(args.get("old_text") or ""),
                    str(args.get("new_text") or ""),
                    replace_all=bool(args.get("replace_all", False)),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _run_command(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.run_command(
                    str(args.get("command") or ""),
                    cwd=str(args.get("cwd") or ""),
                    timeout_seconds=int(args.get("timeout_seconds", 60) or 60),
                )
            )
        except Exception as exc:
            logger.warning("[dev.run_command] 参数或执行异常: %s", exc)
            return _dump({"status": "error", "message": str(exc)})

    tools = [
        McpTool(
            "dev.list_files",
            "List files in a folder (defaults to Documents/XiaoVoxWorkspace when path is empty).",
            PropertyList(
                [
                    Property("path", PropertyType.STRING, default_value=""),
                    Property("pattern", PropertyType.STRING, default_value=""),
                    Property(
                        "limit",
                        PropertyType.INTEGER,
                        default_value=80,
                        min_value=1,
                        max_value=200,
                    ),
                ]
            ),
            _list_files,
        ),
        McpTool(
            "dev.read_file",
            "Read lines from a script or text file (with line numbers) before editing or explaining it.",
            PropertyList(
                [
                    Property("path", PropertyType.STRING),
                    Property("start_line", PropertyType.INTEGER, default_value=1, min_value=1),
                    Property("end_line", PropertyType.INTEGER, default_value=80, min_value=1),
                ]
            ),
            _read_file,
        ),
        McpTool(
            "dev.write_file",
            "Create or overwrite a script/code file (Python, PowerShell, HTML, JSON, etc.). Relative paths save into Documents/XiaoVoxWorkspace.",
            PropertyList(
                [
                    Property("path", PropertyType.STRING),
                    Property("content", PropertyType.STRING),
                    Property("overwrite", PropertyType.BOOLEAN, default_value=True),
                ]
            ),
            _write_file,
        ),
        McpTool(
            "dev.edit_file",
            "Edit an existing script/text file by replacing an exact old_text snippet with new_text.",
            PropertyList(
                [
                    Property("path", PropertyType.STRING),
                    Property("old_text", PropertyType.STRING),
                    Property("new_text", PropertyType.STRING),
                    Property("replace_all", PropertyType.BOOLEAN, default_value=False),
                ]
            ),
            _edit_file,
        ),
        McpTool(
            "dev.run_command",
            "Run a Python/PowerShell/batch script or CLI command (default cwd Documents/XiaoVoxWorkspace) and return exit_code, stdout, stderr.",
            PropertyList(
                [
                    Property("command", PropertyType.STRING),
                    Property("cwd", PropertyType.STRING, default_value=""),
                    Property(
                        "timeout_seconds",
                        PropertyType.INTEGER,
                        default_value=60,
                        min_value=1,
                        max_value=300,
                    ),
                ]
            ),
            _run_command,
        ),
    ]

    for tool in tools:
        add_tool(tool)
    logger.info("已注册 %d 个开发与脚本 MCP 工具 (dev.*)", len(tools))
    return svc
