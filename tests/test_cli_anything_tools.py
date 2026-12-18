"""Unit tests for CLI-Anything MCP integration tools."""

import json

import pytest

from src.mcp.mcp_server import McpServer
from src.mcp.tool_catalog import discover_builtin_catalog_rows
from src.mcp.tools.cli_anything import service as svc_mod
from src.mcp.tools.cli_anything.register import register_cli_anything_tools
from src.mcp.tools.cli_anything.service import CliAnythingService


def _text(reply: str) -> dict:
    return json.loads(json.loads(reply)["content"][0]["text"])


@pytest.mark.asyncio
async def test_cli_anything_run_parses_json_and_handles_json_flag_placement(monkeypatch):
    tools: dict[str, object] = {}
    service = CliAnythingService()
    monkeypatch.setattr(
        service,
        "_resolve_installed_target",
        lambda app: ("drawio", "C:/fake/cli-anything-drawio.exe"),
    )

    calls: list[list[str]] = []

    def fake_run(cmd: list[str], *, timeout: int = 30):
        calls.append(cmd)
        if cmd == ["C:/fake/cli-anything-drawio.exe", "--json", "export", "a.png"]:
            return 2, "", "Error: No such option: --json"
        if cmd == ["C:/fake/cli-anything-drawio.exe", "export", "a.png", "--json"]:
            return 0, json.dumps({"exported": "a.png", "ok": True}), ""
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(svc_mod, "_run_subprocess_sync", fake_run)
    register_cli_anything_tools(lambda t: tools.__setitem__(t.name, t), service=service)

    res = _text(
        await tools["cli_anything.run"].call(
            {"app": "drawio", "args": "export a.png", "use_json": True}
        )
    )
    assert res["status"] == "success"
    assert res["exit_code"] == 0
    assert res["app"] == "drawio"
    assert res["result"] == {"exported": "a.png", "ok": True}
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_cli_anything_help_and_rejects_uninstalled(monkeypatch):
    tools: dict[str, object] = {}
    service = CliAnythingService()
    monkeypatch.setattr(
        service,
        "_resolve_installed_target",
        lambda app: ("libreoffice", "C:/fake/cli-anything-libreoffice.exe"),
    )
    monkeypatch.setattr(
        svc_mod,
        "_run_subprocess_sync",
        lambda cmd, timeout=15: (0, "Usage: cli-anything-libreoffice [OPTIONS]", ""),
    )
    register_cli_anything_tools(lambda t: tools.__setitem__(t.name, t), service=service)

    res = _text(await tools["cli_anything.help"].call({"app": "libreoffice"}))
    assert res["status"] == "success"
    assert "Usage:" in res["help"]

    # Uninstalled / unknown app returns explicit error without executing subprocess
    real_service = CliAnythingService()
    monkeypatch.setattr(real_service, "_get_hub_installed", lambda: {})
    monkeypatch.setattr(svc_mod, "_discover_local_cli_anything_bins", lambda: {})
    monkeypatch.setattr(svc_mod, "_resolve_executable", lambda ep: None)
    with pytest.raises(ValueError, match="belum terpasang"):
        await real_service.run("cmd.exe", "/c echo pwned")


@pytest.mark.asyncio
async def test_cli_anything_search_and_list_installed(monkeypatch):
    import cli_hub.matrix as matrix_mod
    import cli_hub.registry as reg_mod

    monkeypatch.setattr(
        reg_mod,
        "search_clis",
        lambda q: [
            {
                "name": "libreoffice",
                "display_name": "LibreOffice",
                "category": "office",
                "description": "Office automation",
                "entry_point": "cli-anything-libreoffice",
                "requires": "LibreOffice",
            }
        ],
    )
    monkeypatch.setattr(
        matrix_mod,
        "search_capabilities",
        lambda q: [
            {
                "matrix": "office-automation",
                "capability": "doc.export_pdf",
                "providers": ["libreoffice"],
            }
        ],
    )

    tools: dict[str, object] = {}
    service = CliAnythingService()
    monkeypatch.setattr(
        service,
        "_get_hub_installed",
        lambda: {"libreoffice": {"entry_point": "cli-anything-libreoffice", "version": "1.0.0"}},
    )
    monkeypatch.setattr(
        svc_mod,
        "_resolve_executable",
        lambda ep: f"C:/venv/Scripts/{ep}.exe" if ep == "cli-anything-libreoffice" else None,
    )
    monkeypatch.setattr(svc_mod, "_discover_local_cli_anything_bins", lambda: {})
    register_cli_anything_tools(lambda t: tools.__setitem__(t.name, t), service=service)

    listed = _text(await tools["cli_anything.list_installed"].call({}))
    assert listed["count"] == 1
    assert listed["installed"][0]["name"] == "libreoffice"

    searched = _text(await tools["cli_anything.search"].call({"query": "office"}))
    assert searched["status"] == "success"
    assert searched["clis"][0]["installed"] is True
    assert searched["capabilities"][0]["capability"] == "doc.export_pdf"


@pytest.mark.asyncio
async def test_cli_anything_tools_discovered_and_paginated_on_mcp_server():
    discover_builtin_catalog_rows.cache_clear()
    rows = {r["name"] for r in discover_builtin_catalog_rows()}
    assert {
        "cli_anything.list_installed",
        "cli_anything.search",
        "cli_anything.install",
        "cli_anything.help",
        "cli_anything.run",
    } <= rows

    server = McpServer()
    server.register_builtin_tools()
    messages: list[str] = []

    async def send(payload: str):
        messages.append(payload)

    server.set_send_callback(send)
    cursor = ""
    all_names: list[str] = []
    for _ in range(10):
        messages.clear()
        await server._handle_tools_list(1, {"cursor": cursor})
        reply = json.loads(messages[0])
        page = reply["result"]
        all_names.extend(t["name"] for t in page["tools"])
        cursor = page.get("nextCursor", "")
        if not cursor:
            break
    assert "cli_anything.run" in all_names
    assert "music.play" in all_names
