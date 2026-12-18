"""MCP tool registration for universal desktop GUI control."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from src.logging import get_logger
from src.mcp.tooling import McpTool, Property, PropertyList, PropertyType

from .service import DesktopControlService

logger = get_logger()


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def register_desktop_tools(
    add_tool: Callable[[McpTool], None],
    service: DesktopControlService | None = None,
) -> DesktopControlService:
    """Register universal window, UI inspection, click, keyboard, and file-open MCP tools."""
    svc = service if service is not None else DesktopControlService()

    async def _list_windows(args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.list_windows(str(args.get("filter") or "")))
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _focus_window(args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.focus_window(str(args.get("app_or_title") or "")))
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _inspect_ui(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.inspect_ui(
                    window=str(args.get("window") or ""),
                    query=str(args.get("query") or ""),
                    limit=int(args.get("limit", 35) or 35),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _click(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.click(
                    target=str(args.get("target") or ""),
                    x=int(args.get("x", -99999)),
                    y=int(args.get("y", -99999)),
                    button=str(args.get("button") or "left"),
                    window=str(args.get("window") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _type_text(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.type_text(
                    str(args.get("text") or ""),
                    target=str(args.get("target") or ""),
                    window=str(args.get("window") or ""),
                    press_enter=bool(args.get("press_enter", False)),
                    clear_first=bool(args.get("clear_first", False)),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _hotkey(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.hotkey(
                    str(args.get("keys") or ""),
                    window=str(args.get("window") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _open_file(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.open_file(
                    str(args.get("path") or ""),
                    app_name=str(args.get("app_name") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _scroll(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.scroll(
                    dy=int(args.get("dy", -3)),
                    dx=int(args.get("dx", 0)),
                    x=int(args.get("x", -99999)),
                    y=int(args.get("y", -99999)),
                    window=str(args.get("window") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _drag(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.drag(
                    int(args.get("from_x", 0)),
                    int(args.get("from_y", 0)),
                    int(args.get("to_x", 0)),
                    int(args.get("to_y", 0)),
                    button=str(args.get("button") or "left"),
                    duration_ms=int(args.get("duration_ms", 250) or 250),
                    window=str(args.get("window") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _wait_window(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.wait_window(
                    str(args.get("app_or_title") or ""),
                    timeout_seconds=int(args.get("timeout_seconds", 10) or 10),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _reset_safety(_args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.reset_safety())
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _clipboard(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.clipboard(
                    str(args.get("action") or "get"),
                    text=str(args.get("text") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _system_info(_args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.system_info())
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _set_window_state(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.set_window_state(
                    str(args.get("window") or ""),
                    str(args.get("state") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _resize_move_window(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.resize_move_window(
                    str(args.get("window") or ""),
                    x=int(args.get("x", -99999)),
                    y=int(args.get("y", -99999)),
                    width=int(args.get("width", -99999)),
                    height=int(args.get("height", -99999)),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _lock_screen(_args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.lock_screen())
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _notify(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.notify(
                    str(args.get("title") or "XiaoVox"),
                    str(args.get("message") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    tools = [
        McpTool(
            "desktop.list_windows",
            "List currently open desktop windows (title, process_name, bounds, foreground status).",
            PropertyList([Property("filter", PropertyType.STRING, default_value="")]),
            _list_windows,
        ),
        McpTool(
            "desktop.focus_window",
            "Bring an open application window (e.g. PowerPoint, draw.io, Chrome, Word, VS Code) to foreground.",
            PropertyList([Property("app_or_title", PropertyType.STRING)]),
            _focus_window,
        ),
        McpTool(
            "desktop.inspect_ui",
            "Inspect clickable buttons, menus, tabs, and text fields (with x,y coordinates) of an open window.",
            PropertyList(
                [
                    Property("window", PropertyType.STRING, default_value=""),
                    Property("query", PropertyType.STRING, default_value=""),
                    Property(
                        "limit",
                        PropertyType.INTEGER,
                        default_value=35,
                        min_value=1,
                        max_value=80,
                    ),
                ]
            ),
            _inspect_ui,
        ),
        McpTool(
            "desktop.click",
            "Click a UI element by 'target' name (e.g. 'New Slide', 'Blank Presentation', 'Save') or by (x, y) coordinates. button: left|right|double.",
            PropertyList(
                [
                    Property("target", PropertyType.STRING, default_value=""),
                    Property("x", PropertyType.INTEGER, default_value=-99999),
                    Property("y", PropertyType.INTEGER, default_value=-99999),
                    Property("button", PropertyType.STRING, default_value="left"),
                    Property("window", PropertyType.STRING, default_value=""),
                ]
            ),
            _click,
        ),
        McpTool(
            "desktop.type_text",
            "Type text into the active window or a specific UI 'target' field (supports Unicode, newlines, optional Enter).",
            PropertyList(
                [
                    Property("text", PropertyType.STRING),
                    Property("target", PropertyType.STRING, default_value=""),
                    Property("window", PropertyType.STRING, default_value=""),
                    Property("press_enter", PropertyType.BOOLEAN, default_value=False),
                    Property("clear_first", PropertyType.BOOLEAN, default_value=False),
                ]
            ),
            _type_text,
        ),
        McpTool(
            "desktop.hotkey",
            "Send keyboard shortcuts to active/specified window (e.g. 'ctrl+m' for PowerPoint new slide, 'ctrl+n', 'ctrl+s', 'f5', 'enter', 'esc').",
            PropertyList(
                [
                    Property("keys", PropertyType.STRING),
                    Property("window", PropertyType.STRING, default_value=""),
                ]
            ),
            _hotkey,
        ),
        McpTool(
            "desktop.open_file",
            "Open a local file, folder, or URL directly in its app (e.g. open a .drawio, .pptx, or script output file).",
            PropertyList(
                [
                    Property("path", PropertyType.STRING),
                    Property("app_name", PropertyType.STRING, default_value=""),
                ]
            ),
            _open_file,
        ),
        McpTool(
            "desktop.scroll",
            "Scroll vertically (dy: negative=down, positive=up) or horizontally (dx) on the active/specified window.",
            PropertyList(
                [
                    Property("dy", PropertyType.INTEGER, default_value=-3),
                    Property("dx", PropertyType.INTEGER, default_value=0),
                    Property("x", PropertyType.INTEGER, default_value=-99999),
                    Property("y", PropertyType.INTEGER, default_value=-99999),
                    Property("window", PropertyType.STRING, default_value=""),
                ]
            ),
            _scroll,
        ),
        McpTool(
            "desktop.drag",
            "Smoothly drag the mouse from (from_x, from_y) to (to_x, to_y) to move items, resize, select text, or draw.",
            PropertyList(
                [
                    Property("from_x", PropertyType.INTEGER),
                    Property("from_y", PropertyType.INTEGER),
                    Property("to_x", PropertyType.INTEGER),
                    Property("to_y", PropertyType.INTEGER),
                    Property("button", PropertyType.STRING, default_value="left"),
                    Property(
                        "duration_ms",
                        PropertyType.INTEGER,
                        default_value=250,
                        min_value=50,
                        max_value=2000,
                    ),
                    Property("window", PropertyType.STRING, default_value=""),
                ]
            ),
            _drag,
        ),
        McpTool(
            "desktop.wait_window",
            "Wait up to timeout_seconds for an application window to appear and bring it to foreground (e.g. after launching PowerPoint or opening a file).",
            PropertyList(
                [
                    Property("app_or_title", PropertyType.STRING),
                    Property(
                        "timeout_seconds",
                        PropertyType.INTEGER,
                        default_value=10,
                        min_value=1,
                        max_value=30,
                    ),
                ]
            ),
            _wait_window,
        ),
        McpTool(
            "desktop.reset_safety",
            "Reset the DeskDive-style physical Esc/mouse takeover abort guard after the user confirms resuming desktop control.",
            PropertyList(),
            _reset_safety,
        ),
        McpTool(
            "desktop.clipboard",
            "Read ('get') or write ('set') text on the desktop clipboard.",
            PropertyList(
                [
                    Property("action", PropertyType.STRING, default_value="get"),
                    Property("text", PropertyType.STRING, default_value=""),
                ]
            ),
            _clipboard,
        ),
        McpTool(
            "desktop.system_info",
            "Get PC system health and specs: OS, CPU usage/cores, RAM used/total, disk free/total, and laptop battery percentage + AC power status.",
            PropertyList(),
            _system_info,
        ),
        McpTool(
            "desktop.set_window_state",
            "Change a window state by title fragment: minimize, maximize, restore, snap_left, snap_right, or close.",
            PropertyList(
                [
                    Property("window", PropertyType.STRING),
                    Property("state", PropertyType.STRING),
                ]
            ),
            _set_window_state,
        ),
        McpTool(
            "desktop.resize_move_window",
            "Move and/or resize a top-level window matching title fragment. Omit x/y/width/height (or pass -99999) to keep current value.",
            PropertyList(
                [
                    Property("window", PropertyType.STRING),
                    Property("x", PropertyType.INTEGER, default_value=-99999),
                    Property("y", PropertyType.INTEGER, default_value=-99999),
                    Property("width", PropertyType.INTEGER, default_value=-99999),
                    Property("height", PropertyType.INTEGER, default_value=-99999),
                ]
            ),
            _resize_move_window,
        ),
        McpTool(
            "desktop.lock_screen",
            "Lock the PC desktop session immediately.",
            PropertyList(),
            _lock_screen,
        ),
        McpTool(
            "desktop.notify",
            "Show a native desktop toast/balloon notification on the user's PC.",
            PropertyList(
                [
                    Property("title", PropertyType.STRING, default_value="XiaoVox"),
                    Property("message", PropertyType.STRING),
                ]
            ),
            _notify,
        ),
    ]

    for tool in tools:
        add_tool(tool)
    logger.info("已注册 %d 个桌面通用控制 MCP 工具 (desktop.*)", len(tools))
    return svc
