"""Unit tests for dev.* coding, file operations, and safe script execution tools."""

from __future__ import annotations

import json
import sys

import pytest

from src.mcp.mcp_server import McpServer
from src.mcp.tool_catalog import discover_builtin_catalog_rows
from src.mcp.tools.dev.register import register_dev_tools
from src.mcp.tools.dev.service import DevWorkspaceService


def _text(reply: str) -> dict:
    return json.loads(json.loads(reply)["content"][0]["text"])


@pytest.mark.asyncio
async def test_dev_file_workflow_and_python_script_execution(tmp_path):
    tools: dict[str, object] = {}
    svc = DevWorkspaceService(workspace=tmp_path)
    register_dev_tools(lambda t: tools.__setitem__(t.name, t), service=svc)

    written = _text(
        await tools["dev.write_file"].call(
            {
                "path": "scripts/hello.py",
                "content": "print('halo dari script v1')\n",
            }
        )
    )
    assert written["status"] == "success"
    assert (tmp_path / "scripts" / "hello.py").is_file()

    listed = _text(await tools["dev.list_files"].call({"pattern": "hello"}))
    assert listed["status"] == "success"
    assert listed["files"][0]["path"] == "scripts/hello.py"

    edited = _text(
        await tools["dev.edit_file"].call(
            {
                "path": "scripts/hello.py",
                "old_text": "halo dari script v1",
                "new_text": "halo dari script v2",
            }
        )
    )
    assert edited["status"] == "success"
    assert edited["replacements"] == 1

    read = _text(await tools["dev.read_file"].call({"path": "scripts/hello.py"}))
    assert read["status"] == "success"
    assert "halo dari script v2" in read["content"]

    ran = _text(await tools["dev.run_command"].call({"command": "python scripts/hello.py"}))
    assert ran["status"] == "success"
    assert ran["exit_code"] == 0
    assert "halo dari script v2" in ran["stdout"]


@pytest.mark.asyncio
async def test_dev_blocks_dangerous_commands_and_system_paths(tmp_path):
    tools: dict[str, object] = {}
    register_dev_tools(
        lambda t: tools.__setitem__(t.name, t),
        service=DevWorkspaceService(workspace=tmp_path),
    )

    blocked_cmd = _text(
        await tools["dev.run_command"].call({"command": "shutdown /s /t 0"})
    )
    assert blocked_cmd["status"] == "error"
    assert "diblokir" in blocked_cmd["message"]

    protected = r"C:\Windows\System32\evil.py" if sys.platform == "win32" else "/etc/evil.py"
    blocked_write = _text(
        await tools["dev.write_file"].call({"path": protected, "content": "x"})
    )
    assert blocked_write["status"] == "error"
    assert "ditolak" in blocked_write["message"]


def test_dev_tools_discovered_and_registered_on_mcp_server():
    discover_builtin_catalog_rows.cache_clear()
    rows = {r["name"] for r in discover_builtin_catalog_rows()}
    assert {
        "dev.list_files",
        "dev.read_file",
        "dev.write_file",
        "dev.edit_file",
        "dev.run_command",
    } <= rows

    server = McpServer()
    server.register_builtin_tools()
    names = {t.name for t in server.tools}
    assert {
        "dev.list_files",
        "dev.read_file",
        "dev.write_file",
        "dev.edit_file",
        "dev.run_command",
    } <= names
