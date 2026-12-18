"""Unit and catalog tests for Ego Lite (ego-browser) MCP tools."""

from __future__ import annotations

import json

import pytest

from src.mcp.mcp_server import McpServer
from src.mcp.tool_catalog import discover_builtin_catalog_rows
from src.mcp.tools.ego import service as ego_mod
from src.mcp.tools.ego.register import register_ego_tools
from src.mcp.tools.ego.service import EgoBrowserService, _parse_ego_output


def _text(reply: str) -> dict:
    return json.loads(json.loads(reply)["content"][0]["text"])


def test_parse_ego_output_extracts_marker_and_space_status():
    combined = (
        '__XIAOVOX_EGO_RESULT__:{"status":"success","url":"https://example.com/"}\n'
        '[1 "xiaovox" ready: p1 "Example Domain"]'
    )
    payload, space_status, raw = _parse_ego_output(combined)
    assert payload == {"status": "success", "url": "https://example.com/"}
    assert space_status == '[1 "xiaovox" ready: p1 "Example Domain"]'
    assert '[1 "xiaovox"' in raw


@pytest.mark.asyncio
async def test_ego_open_act_finish_via_mjs_runner(monkeypatch):
    scripts_seen: list[str] = []

    def fake_run(cmd, timeout=45):
        # Verify Windows UTF-8 .mjs import invocation is used (no raw heredoc)
        assert cmd[1:3] == ["nodejs", "-e"]
        import_arg = cmd[3]
        assert import_arg.startswith("await import('file:///")
        from pathlib import Path
        from urllib.parse import urlparse
        from urllib.request import url2pathname

        parsed = urlparse(import_arg.split("'")[1])
        path = Path(url2pathname(parsed.path))
        scripts_seen.append(path.read_text(encoding="utf-8"))
        # Simulate ego-browser writing output on stderr
        if "page.goto" in scripts_seen[-1]:
            return (
                0,
                "",
                '__XIAOVOX_EGO_RESULT__:{"status":"success","space":"xiaovox","page_label":"p1","url":"https://example.com/","title":"Example Domain","snapshot":"heading Example Domain"}\n[2 "xiaovox" ready: p1 "Example Domain"]',
            )
        if "page.click" in scripts_seen[-1]:
            return (
                0,
                "",
                '__XIAOVOX_EGO_RESULT__:{"status":"success","space":"xiaovox","page_label":"p1","action":"click","url":"https://www.iana.org/","title":"IANA","popups":[],"eval_result":null,"snapshot":"IANA"}\n[2 "xiaovox" ready: p1 "IANA"]',
            )
        return (
            0,
            "",
            '__XIAOVOX_EGO_RESULT__:{"status":"success","space":"xiaovox","kept":[]}\n[2 "xiaovox" closed]',
        )

    monkeypatch.setattr(ego_mod, "_run_subprocess_sync", fake_run)

    tools: dict[str, object] = {}
    register_ego_tools(
        lambda t: tools.__setitem__(t.name, t),
        EgoBrowserService(binary_path="ego-browser.exe"),
    )

    opened = _text(await tools["ego.open"].call({"url": "example.com"}))
    assert opened["status"] == "success"
    assert opened["url"] == "https://example.com/"
    assert opened["space_status"] == '[2 "xiaovox" ready: p1 "Example Domain"]'
    assert "https://example.com" in scripts_seen[0]

    acted = _text(
        await tools["ego.act"].call({"action": "click", "target": "@5"})
    )
    assert acted["status"] == "success"
    assert acted["title"] == "IANA"
    assert "page.click" in scripts_seen[1]

    finished = _text(await tools["ego.finish"].call({"space": "xiaovox"}))
    assert finished["status"] == "success"
    assert "task.finish" in scripts_seen[2]


@pytest.mark.asyncio
async def test_ego_import_profile_validates_browser(monkeypatch):
    monkeypatch.setattr(
        ego_mod,
        "_run_subprocess_sync",
        lambda cmd, timeout=60: (0, "Imported Default profile from chrome", ""),
    )
    tools: dict[str, object] = {}
    register_ego_tools(
        lambda t: tools.__setitem__(t.name, t),
        EgoBrowserService(binary_path="ego-browser.exe"),
    )
    ok = _text(await tools["ego.import_profile"].call({"browser": "chrome"}))
    assert ok["status"] == "success"

    bad = _text(await tools["ego.import_profile"].call({"browser": "firefox"}))
    assert bad["status"] == "error"


@pytest.mark.asyncio
async def test_ego_batch_and_snapshot_compaction(monkeypatch):
    huge_snap = "\n".join(
        ['[p1 "Login"]', "generic", "presentation"]
        + [f"generic" for _ in range(400)]
        + ['button "Sign in" @12', 'textbox "Email" @10']
    )
    compact = ego_mod._compact_snapshot(huge_snap, max_chars=250)
    assert 'button "Sign in" @12' in compact
    assert 'textbox "Email" @10' in compact
    assert len(compact) <= 400

    seen_scripts: list[str] = []

    def fake_run(cmd, timeout=60):
        from pathlib import Path
        from urllib.parse import urlparse
        from urllib.request import url2pathname

        parsed = urlparse(cmd[3].split("'")[1])
        seen_scripts.append(Path(url2pathname(parsed.path)).read_text(encoding="utf-8"))
        return (
            0,
            "",
            '__XIAOVOX_EGO_RESULT__:{"status":"success","space":"xiaovox","page_label":"p1","completed_steps":3,"steps":[{"step":1,"action":"fill"},{"step":2,"action":"fill"},{"step":3,"action":"click"}],"url":"https://example.com/home","title":"Home","snapshot":"[p1 \\"Home\\"]"}\n[1 "xiaovox" ready: p1 "Home"]',
        )

    monkeypatch.setattr(ego_mod, "_run_subprocess_sync", fake_run)
    tools: dict[str, object] = {}
    register_ego_tools(
        lambda t: tools.__setitem__(t.name, t),
        EgoBrowserService(binary_path="ego-browser.exe"),
    )

    res = _text(
        await tools["ego.batch"].call(
            {
                "steps": json.dumps(
                    [
                        {"action": "fill", "target": "@10", "value": "u@example.com"},
                        {"action": "fill", "target": "@11", "value": "secret"},
                        {"action": "click", "target": "@12", "wait_url": "**/home"},
                    ]
                )
            }
        )
    )
    assert res["status"] == "success"
    assert res["completed_steps"] == 3
    assert "page.fill" in seen_scripts[0]
    assert "page.click" in seen_scripts[0]
    assert "page.waitForURL" in seen_scripts[0]


def test_ego_tools_discovered_and_registered_on_mcp_server():
    discover_builtin_catalog_rows.cache_clear()
    rows = {r["name"] for r in discover_builtin_catalog_rows()}
    assert {
        "ego.find",
        "ego.open",
        "ego.snapshot",
        "ego.act",
        "ego.batch",
        "ego.spaces",
        "ego.import_profile",
        "ego.finish",
        "ego.run_script",
        "ego.guide",
    } <= rows

    server = McpServer()
    server.register_builtin_tools()
    names = {t.name for t in server.tools}
    assert {
        "ego.find",
        "ego.open",
        "ego.snapshot",
        "ego.act",
        "ego.batch",
        "ego.spaces",
        "ego.import_profile",
        "ego.finish",
        "ego.run_script",
        "ego.guide",
    } <= names
