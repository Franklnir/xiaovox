"""Tests for XiaoVox branding, platform guards, doctor diagnostics, tool call logger, and wake chime."""

from __future__ import annotations

from pathlib import Path

from src.cli import parse_args
from src.constants.system import SystemConstants
from src.utils.doctor import format_report, run_doctor
from src.utils.platform_support import (
    discover_mcp_tools,
    get_browser_backend,
    get_ego_unsupported_reason,
    get_os_name,
    is_browser_agent_supported,
    is_ego_lite_supported,
)
from src.utils.tool_call_logger import (
    clear_tool_calls,
    get_tool_call_stats,
    read_tool_calls,
    record_tool_call,
)
from src.utils.wake_sound import play_wake_chime


def test_branding_and_english_defaults():
    assert SystemConstants.APP_DISPLAY_NAME == "XiaoVox"
    assert SystemConstants.APP_REPO_NAME == "xiaovox"


def test_platform_ego_lite_and_linux_cdp_support(monkeypatch):
    monkeypatch.delenv("XIAOVOX_DISABLE_EGO", raising=False)
    monkeypatch.delenv("OPENXIAOVOX_DISABLE_EGO", raising=False)
    assert get_os_name("win32") == "windows"
    assert get_os_name("darwin") == "macos"
    assert get_os_name("linux") == "linux"

    assert is_ego_lite_supported("win32") is True
    assert is_ego_lite_supported("darwin") is True
    assert is_ego_lite_supported("linux") is False

    assert get_browser_backend("win32") == "ego_lite"
    assert get_browser_backend("darwin") == "ego_lite"
    assert get_browser_backend("linux") == "cdp"
    assert is_browser_agent_supported("linux") is True

    reason = get_ego_unsupported_reason("linux")
    assert reason is not None
    assert "Windows and macOS" in reason


def test_discover_mcp_tools_active_on_all_oses_and_respects_disable(monkeypatch):
    monkeypatch.delenv("XIAOVOX_DISABLE_EGO", raising=False)
    monkeypatch.delenv("OPENXIAOVOX_DISABLE_EGO", raising=False)
    repo_root = Path(__file__).resolve().parents[1]

    win_res = discover_mcp_tools(repo_root, platform_name="win32")
    linux_res = discover_mcp_tools(repo_root, platform_name="linux")

    assert win_res["total_active"] > 0
    assert "agent" in win_res["namespaces"]
    assert "ego" in win_res["namespaces"]
    assert "ego" in linux_res["namespaces"]
    assert linux_res["total_disabled"] == 0

    monkeypatch.setenv("XIAOVOX_DISABLE_EGO", "1")
    disabled_res = discover_mcp_tools(repo_root, platform_name="linux")
    assert "ego" not in disabled_res["namespaces"]
    assert "ego" in disabled_res["disabled_namespaces"]


def test_cli_subcommands():
    assert parse_args([]).command == "start"
    assert parse_args(["start"]).command == "start"
    assert parse_args(["update"]).command == "update"
    assert parse_args(["doctor", "--json"]).command == "doctor"
    assert parse_args(["doctor", "--json"]).json is True
    assert parse_args(["version"]).command == "version"


def test_doctor_report_english():
    repo_root = Path(__file__).resolve().parents[1]
    report = run_doctor(repo_root)
    text = format_report(report)
    assert "XiaoVox Doctor" in text
    assert "MCP Tools" in text
    assert report["mcp"]["total_active"] > 0


def test_tool_call_logger_roundtrip(tmp_path):
    record_tool_call("system.get_status", success=True, duration_ms=42, repo_root=tmp_path)
    record_tool_call(
        "ego.open_page",
        success=False,
        duration_ms=120,
        error="Connection refused",
        repo_root=tmp_path,
    )
    entries = read_tool_calls(limit=10, repo_root=tmp_path)
    assert len(entries) == 2
    assert entries[0]["tool"] == "ego.open_page"
    assert entries[0]["status"] == "failed"
    assert entries[0]["error"] == "Connection refused"
    assert entries[1]["tool"] == "system.get_status"
    assert entries[1]["status"] == "success"

    stats = get_tool_call_stats(repo_root=tmp_path)
    assert stats["total"] == 2
    assert stats["success"] == 1
    assert stats["failed"] == 1
    assert stats["success_rate"] == 50.0

    clear_tool_calls(repo_root=tmp_path)
    assert read_tool_calls(limit=10, repo_root=tmp_path) == []


def test_avatar_assets_and_wake_chime_disabled():
    repo_root = Path(__file__).resolve().parents[1]
    assert (repo_root / "assets" / "avatar" / "index.html").is_file()
    assert (repo_root / "assets" / "avatar" / "characters.html").is_file()
    assert (repo_root / "assets" / "avatar" / "dots.html").is_file()
    assert not (repo_root / "src" / "dashboard").exists()
    # Calling with enabled=False should be a safe no-op
    play_wake_chime(enabled=False)
