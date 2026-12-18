"""Cross-platform OS detection, Ego Lite support guard, and MCP tool discovery."""

from __future__ import annotations

import os
import platform
import re
import shutil
import sys
from pathlib import Path
from typing import Any

DEFAULT_LOCALE = "en_US"
APP_NAME = "xiaovox"
APP_DISPLAY_NAME = "XiaoVox"

EGO_LINUX_UNSUPPORTED_MSG = (
    "Browser automation via Ego Lite is currently supported on Windows and macOS only. "
    "On Linux, XiaoVox automatically falls back to your existing Chrome/Chromium/Brave/Edge "
    "session via Chrome DevTools Protocol (CDP, port 9222) so all ego.* browser tools stay active."
)

EGO_DOWNLOAD_URL = "https://lite.ego.app/download"

EGO_INSTALL_ADVICE = (
    "Ego Lite (ego-browser) is not installed yet. XiaoVox recommends installing Ego Lite first "
    f"from {EGO_DOWNLOAD_URL} and completing its GUI onboarding so voice commands can inspect and control web pages."
)


def get_os_name(platform_name: str | None = None) -> str:
    """Return normalized OS identifier: 'windows', 'macos', 'linux', or raw value."""
    raw = (platform_name or sys.platform).lower()
    if raw.startswith("win"):
        return "windows"
    if raw == "darwin" or raw.startswith("mac"):
        return "macos"
    if raw.startswith("linux"):
        return "linux"
    return raw


def _is_ego_explicitly_disabled() -> bool:
    flag = (
        os.environ.get("XIAOVOX_DISABLE_EGO")
        or os.environ.get("OPENXIAOVOX_DISABLE_EGO")
        or ""
    ).strip().lower()
    return flag in {"1", "true", "yes"}


def is_ego_lite_supported(platform_name: str | None = None) -> bool:
    """Return True only on Windows and macOS unless explicitly disabled via env."""
    if _is_ego_explicitly_disabled():
        return False
    return get_os_name(platform_name) in {"windows", "macos"}


def get_browser_backend(platform_name: str | None = None) -> str:
    """Return active browser automation backend: 'ego_lite', 'cdp', or 'disabled'."""
    if _is_ego_explicitly_disabled():
        return "disabled"
    os_name = get_os_name(platform_name)
    if os_name in {"windows", "macos"}:
        return "ego_lite"
    if os_name == "linux":
        return "cdp"
    return "disabled"


def is_browser_agent_supported(platform_name: str | None = None) -> bool:
    """Return True on Windows/macOS (Ego Lite) and Linux (Chrome CDP bridge)."""
    return get_browser_backend(platform_name) != "disabled"


def get_ego_unsupported_reason(platform_name: str | None = None) -> str | None:
    """Return an English explanation when Ego Lite is unavailable, else None."""
    if _is_ego_explicitly_disabled():
        return "Browser automation is disabled by XIAOVOX_DISABLE_EGO."
    os_name = get_os_name(platform_name)
    if os_name == "linux":
        return EGO_LINUX_UNSUPPORTED_MSG
    if os_name not in {"windows", "macos"}:
        return f"Ego Lite is not supported on platform '{os_name}'."
    return None


def get_default_locale() -> str:
    """Return active locale, defaulting to English (en_US)."""
    return (
        os.environ.get("XIAOVOX_LOCALE")
        or os.environ.get("OPENXIAOVOX_LOCALE")
        or os.environ.get("XIAOVOX_LANG")
        or DEFAULT_LOCALE
    )


def get_platform_summary(platform_name: str | None = None) -> dict[str, Any]:
    """Return structured OS, Python, locale, and browser agent readiness metadata."""
    os_name = get_os_name(platform_name)
    ego_supported = is_ego_lite_supported(platform_name)
    browser_backend = get_browser_backend(platform_name)
    node_path = shutil.which("node")
    ego_bin = shutil.which("ego-browser")
    if not ego_bin and os_name == "windows":
        cand = Path.home() / ".local" / "share" / "ego" / "active_version_dir" / "ego-browser.exe"
        if cand.is_file():
            ego_bin = str(cand)
    elif not ego_bin and os_name == "macos":
        for cand in (
            Path.home() / ".local" / "share" / "ego" / "active_version_dir" / "ego-browser",
            Path("/Applications/Ego.app/Contents/MacOS/ego-browser"),
        ):
            if cand.is_file():
                ego_bin = str(cand)
                break

    linux_browser_bin = None
    cdp_reachable = False
    if browser_backend == "cdp":
        from src.mcp.tools.ego.cdp_bridge import (
            find_linux_browser_binary,
            is_cdp_reachable_sync,
        )

        linux_browser_bin = find_linux_browser_binary()
        cdp_reachable = is_cdp_reachable_sync()

    return {
        "app_name": APP_DISPLAY_NAME,
        "os": os_name,
        "platform_detail": platform.platform(),
        "python_version": platform.python_version(),
        "default_locale": get_default_locale(),
        "browser_backend": browser_backend,
        "ego_lite_supported": ego_supported,
        "ego_lite_reason": get_ego_unsupported_reason(platform_name),
        "ego_binary_found": bool(ego_bin),
        "ego_binary_path": ego_bin,
        "ego_install_advice": EGO_INSTALL_ADVICE if (ego_supported and not ego_bin) else None,
        "linux_browser_found": bool(linux_browser_bin),
        "linux_browser_path": linux_browser_bin,
        "linux_cdp_reachable": cdp_reachable,
        "node_available": bool(node_path),
        "node_path": node_path,
    }


_TOOL_NAME_PATTERN = re.compile(
    r"""(?:name\s*=\s*|McpTool\(\s*)["']([a-zA-Z0-9_]+\.[a-zA-Z0-9_\-]+)["']"""
)


def discover_mcp_tools(
    repo_root: Path | None = None,
    *,
    platform_name: str | None = None,
    include_disabled: bool = False,
) -> dict[str, Any]:
    """Discover registered MCP tools by scanning src/mcp/tools/*/register.py.

    Includes ``ego.*`` on Windows/macOS (Ego Lite) and Linux (Chrome CDP bridge)
    unless explicitly disabled via ``XIAOVOX_DISABLE_EGO=1``.
    """
    root = repo_root or Path.cwd()
    tools_dir = root / "src" / "mcp" / "tools"
    grouped: dict[str, list[str]] = {}
    disabled: dict[str, list[str]] = {}
    browser_ok = is_browser_agent_supported(platform_name)

    if tools_dir.is_dir():
        for reg_file in sorted(tools_dir.glob("*/register.py")):
            text = reg_file.read_text(encoding="utf-8", errors="ignore")
            matches = sorted(set(_TOOL_NAME_PATTERN.findall(text)))
            for tool_name in matches:
                ns = tool_name.split(".", 1)[0]
                if ns == "ego" and not browser_ok and not include_disabled:
                    disabled.setdefault(ns, []).append(tool_name)
                    continue
                grouped.setdefault(ns, []).append(tool_name)

    total_active = sum(len(v) for v in grouped.values())
    total_disabled = sum(len(v) for v in disabled.values())
    return {
        "total_active": total_active,
        "total_disabled": total_disabled,
        "namespaces": {k: sorted(v) for k, v in sorted(grouped.items())},
        "disabled_namespaces": {k: sorted(v) for k, v in sorted(disabled.items())},
    }
