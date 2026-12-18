"""Unit tests for universal Desktop GUI Control MCP tools."""

import json
import os
import sys
from pathlib import Path

import pytest

from src.mcp.mcp_server import McpServer
from src.mcp.tool_catalog import discover_builtin_catalog_rows
from src.mcp.tools.desktop import service as svc_mod
from src.mcp.tools.desktop.register import register_desktop_tools
from src.mcp.tools.desktop.service import DesktopControlService, _parse_hotkey_tokens


def _text(reply: str) -> dict:
    return json.loads(json.loads(reply)["content"][0]["text"])


@pytest.mark.skipif(
    sys.platform != "win32" and not os.environ.get("DISPLAY"),
    reason="pynput requires display on headless Linux",
)
def test_parse_hotkey_tokens_handles_combos_and_invalid():
    from pynput.keyboard import Key, KeyCode

    tokens = _parse_hotkey_tokens("ctrl+shift+m")
    assert tokens == [Key.ctrl_l, Key.shift, KeyCode.from_char("m")]

    fn_tokens = _parse_hotkey_tokens("f5")
    assert fn_tokens == [Key.f5]

    with pytest.raises(ValueError, match="tidak dikenal"):
        _parse_hotkey_tokens("ctrl+nonexistentkey")


@pytest.mark.asyncio
async def test_click_by_target_and_coordinates(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        svc_mod,
        "_find_window_win32",
        lambda q: {"hwnd": 101, "title": "PowerPoint", "process_name": "POWERPNT.EXE"},
    )
    monkeypatch.setattr(svc_mod, "_focus_hwnd_win32", lambda hwnd: None)
    monkeypatch.setattr(
        svc_mod,
        "_inspect_uia_win32",
        lambda hwnd, query="", limit=20: [
            {"name": "New Slide", "type": "Button", "x": 140, "y": 95, "width": 50, "height": 30}
        ],
    )
    clicks: list[tuple[int, int, str]] = []
    monkeypatch.setattr(
        svc_mod, "_click_xy_sync", lambda x, y, button="left": clicks.append((x, y, button))
    )

    monkeypatch.setattr(svc_mod, "_get_cursor_pos_sync", lambda: (140, 95))

    tools: dict[str, object] = {}
    register_desktop_tools(
        lambda t: tools.__setitem__(t.name, t),
        DesktopControlService(enable_esc_listener=False),
    )

    res = _text(
        await tools["desktop.click"].call({"target": "New Slide", "window": "PowerPoint"})
    )
    assert res["status"] == "success"
    assert res["clicked"] == "New Slide"
    assert clicks == [(140, 95, "left")]

    res_xy = _text(await tools["desktop.click"].call({"x": -200, "y": 150, "button": "double"}))
    assert res_xy["status"] == "success"
    assert clicks[-1] == (-200, 150, "double")


@pytest.mark.asyncio
async def test_type_text_and_hotkey_focus_window(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    focused: list[int] = []
    monkeypatch.setattr(
        svc_mod,
        "_find_window_win32",
        lambda q: {"hwnd": 202, "title": "PowerPoint", "process_name": "POWERPNT.EXE"},
    )
    monkeypatch.setattr(svc_mod, "_focus_hwnd_win32", lambda hwnd: focused.append(hwnd))

    typed: list[tuple[str, bool, bool]] = []
    hotkeys: list[str] = []
    monkeypatch.setattr(
        svc_mod,
        "_type_text_sync",
        lambda text, press_enter=False, clear_first=False: typed.append(
            (text, press_enter, clear_first)
        ),
    )
    monkeypatch.setattr(svc_mod, "_send_hotkey_sync", lambda keys: hotkeys.append(keys))

    monkeypatch.setattr(svc_mod, "_get_cursor_pos_sync", lambda: (100, 100))

    tools: dict[str, object] = {}
    register_desktop_tools(
        lambda t: tools.__setitem__(t.name, t),
        DesktopControlService(enable_esc_listener=False),
    )

    r1 = _text(
        await tools["desktop.hotkey"].call({"keys": "ctrl+m", "window": "PowerPoint"})
    )
    assert r1["status"] == "success"
    assert hotkeys == ["ctrl+m"]
    assert focused == [202]

    r2 = _text(
        await tools["desktop.type_text"].call(
            {"text": "Halo Dunia", "window": "PowerPoint", "press_enter": True}
        )
    )
    assert r2["status"] == "success"
    assert typed == [("Halo Dunia", True, False)]


@pytest.mark.asyncio
async def test_open_file_validates_and_opens(monkeypatch, tmp_path):
    sample = tmp_path / "diagram.drawio"
    sample.write_text("<mxfile/>", encoding="utf-8")

    opened: list[str] = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(svc_mod.os, "startfile", lambda p: opened.append(p), raising=False)

    tools: dict[str, object] = {}
    register_desktop_tools(
        lambda t: tools.__setitem__(t.name, t),
        DesktopControlService(enable_esc_listener=False),
    )

    res = _text(await tools["desktop.open_file"].call({"path": str(sample)}))
    assert res["status"] == "success"
    assert Path(opened[0]) == sample.resolve()

    missing = _text(await tools["desktop.open_file"].call({"path": str(tmp_path / "missing.txt")}))
    assert missing["status"] == "error"


@pytest.mark.asyncio
async def test_takeover_guard_aborts_on_physical_mouse_move_and_resets(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(svc_mod, "_click_xy_sync", lambda x, y, button="left": None)
    monkeypatch.setattr(svc_mod, "_scroll_xy_sync", lambda x, y, dx=0, dy=-3: (x, y))
    monkeypatch.setattr(
        svc_mod,
        "_drag_xy_sync",
        lambda fx, fy, tx, ty, button="left", duration_ms=250, should_abort=None: (tx, ty),
    )

    cursor = {"pos": (100, 100)}
    monkeypatch.setattr(svc_mod, "_get_cursor_pos_sync", lambda: cursor["pos"])

    tools: dict[str, object] = {}
    svc = DesktopControlService(enable_esc_listener=False)
    register_desktop_tools(lambda t: tools.__setitem__(t.name, t), svc)

    ok_click = _text(await tools["desktop.click"].call({"x": 100, "y": 100}))
    assert ok_click["status"] == "success"

    ok_drag = _text(
        await tools["desktop.drag"].call(
            {"from_x": 100, "from_y": 100, "to_x": 200, "to_y": 200}
        )
    )
    assert ok_drag["status"] == "success"

    # Simulate user physically jerking mouse 300px away during automation
    cursor["pos"] = (500, 500)
    aborted = _text(await tools["desktop.scroll"].call({"dy": -5}))
    assert aborted["status"] == "aborted_by_user"
    assert aborted["aborted_by_user"] is True

    still_blocked = _text(await tools["desktop.hotkey"].call({"keys": "ctrl+s"}))
    assert still_blocked["status"] == "aborted_by_user"

    reset = _text(await tools["desktop.reset_safety"].call({}))
    assert reset["status"] == "success"

    resumed = _text(await tools["desktop.scroll"].call({"dy": -3, "x": 500, "y": 500}))
    assert resumed["status"] == "success"


@pytest.mark.asyncio
async def test_wait_window_finds_appearing_window(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    attempts = {"count": 0}

    def fake_find(_q):
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise ValueError("not yet")
        return {"hwnd": 777, "title": "Untitled - Notepad", "process_name": "notepad.exe"}

    monkeypatch.setattr(svc_mod, "_find_window_win32", fake_find)
    monkeypatch.setattr(svc_mod, "_focus_hwnd_win32", lambda _hwnd: None)

    tools: dict[str, object] = {}
    register_desktop_tools(
        lambda t: tools.__setitem__(t.name, t),
        DesktopControlService(enable_esc_listener=False),
    )
    res = _text(await tools["desktop.wait_window"].call({"app_or_title": "notepad", "timeout_seconds": 3}))
    assert res["status"] == "success"
    assert res["hwnd"] == 777


@pytest.mark.asyncio
async def test_desktop_tools_discovered_and_paginated_on_mcp_server():
    discover_builtin_catalog_rows.cache_clear()
    rows = {r["name"] for r in discover_builtin_catalog_rows()}
    assert {
        "desktop.list_windows",
        "desktop.focus_window",
        "desktop.inspect_ui",
        "desktop.click",
        "desktop.type_text",
        "desktop.hotkey",
        "desktop.open_file",
        "desktop.scroll",
        "desktop.drag",
        "desktop.wait_window",
        "desktop.reset_safety",
    } <= rows

    server = McpServer()
    server.register_builtin_tools()
    messages: list[str] = []
    server.set_send_callback(lambda payload: _async_append(messages, payload))
    cursor = ""
    all_names: list[str] = []
    for _ in range(30):
        messages.clear()
        await server._handle_tools_list(1, {"cursor": cursor})
        reply = json.loads(messages[0])
        assert len(messages[0].encode("utf-8")) <= 8000
        page = reply["result"]
        all_names.extend(t["name"] for t in page["tools"])
        cursor = page.get("nextCursor", "")
        if not cursor:
            break
    assert not cursor
    assert "desktop.click" in all_names
    assert "desktop.drag" in all_names
    assert "desktop.reset_safety" in all_names
    assert "dev.run_command" in all_names


@pytest.mark.asyncio
async def test_desktop_click_missing_target_returns_suggested_elements(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(svc_mod, "_get_cursor_pos_sync", lambda: (100, 100))
    monkeypatch.setattr(
        svc_mod,
        "_find_window_win32",
        lambda q: {"hwnd": 303, "title": "PowerPoint", "process_name": "POWERPNT.EXE"},
    )
    monkeypatch.setattr(svc_mod, "_focus_hwnd_win32", lambda _hwnd: None)
    monkeypatch.setattr(
        svc_mod,
        "_inspect_uia_win32",
        lambda hwnd, query="", limit=20: (
            []
            if query
            else [
                {"name": "New Slide", "type": "Button", "x": 140, "y": 95, "width": 50, "height": 30},
                {"name": "Save", "type": "Button", "x": 40, "y": 20, "width": 20, "height": 20},
            ]
        ),
    )

    tools: dict[str, object] = {}
    register_desktop_tools(
        lambda t: tools.__setitem__(t.name, t),
        DesktopControlService(enable_esc_listener=False),
    )
    res = _text(await tools["desktop.click"].call({"target": "New Slid", "window": "PowerPoint"}))
    assert res["status"] == "error"
    assert res["suggested_elements"][0]["name"] == "New Slide"


async def _async_append(lst: list[str], item: str) -> None:
    lst.append(item)
