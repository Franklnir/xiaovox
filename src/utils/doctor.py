"""XiaoVox diagnostic CLI (`python -m src.utils.doctor`)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from src.constants.system import SystemConstants
from src.utils.platform_support import (
    APP_DISPLAY_NAME,
    discover_mcp_tools,
    get_platform_summary,
)


def _check_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def run_doctor(repo_root: Path | None = None) -> dict[str, Any]:
    """Collect complete system, audio, Ego Lite / Linux CDP, MCP, and orchestrator status."""
    root = repo_root or Path.cwd()
    platform_info = get_platform_summary()
    mcp_info = discover_mcp_tools(root)

    optional_packages = {
        "aiohttp": _check_module("aiohttp"),
        "websockets": _check_module("websockets"),
        "sounddevice": _check_module("sounddevice"),
        "sherpa_onnx": _check_module("sherpa_onnx"),
        "PySide6": _check_module("PySide6"),
        "cli_anything_hub": (
            _check_module("cli_hub")
            or _check_module("cli_anything_hub")
            or _check_module("cli_anything")
        ),
        "psutil": _check_module("psutil"),
    }

    state_file = root / "logs" / "tasks" / "state.json"
    orchestrator_summary: dict[str, Any] = {
        "state_file_present": state_file.is_file(),
        "total_tasks": 0,
        "interrupted_tasks": 0,
        "last_topic": None,
    }
    if state_file.is_file():
        try:
            data = json.loads(state_file.read_text(encoding="utf-8"))
            tasks = data.get("tasks", {})
            orchestrator_summary["total_tasks"] = len(tasks)
            orchestrator_summary["interrupted_tasks"] = sum(
                1 for t in tasks.values() if isinstance(t, dict) and t.get("status") == "interrupted"
            )
            orchestrator_summary["last_topic"] = data.get("last_topic")
        except Exception as exc:
            orchestrator_summary["error"] = str(exc)

    return {
        "platform": platform_info,
        "packages": optional_packages,
        "mcp": mcp_info,
        "orchestrator": orchestrator_summary,
    }


def format_report(report: dict[str, Any]) -> str:
    """Format the doctor report in clean English for terminal display."""
    p = report["platform"]
    mcp = report["mcp"]
    pkgs = report["packages"]
    orch = report["orchestrator"]

    lines = [
        f"=== {APP_DISPLAY_NAME} Doctor (v{SystemConstants.APP_VERSION}) ===",
        f"OS            : {p['os']} ({p['platform_detail']})",
        f"Python        : {p['python_version']}",
        f"Locale        : {p['default_locale']}",
    ]

    backend = p.get("browser_backend", "ego_lite" if p["ego_lite_supported"] else "disabled")
    if backend == "ego_lite":
        ego_bin = "ego-browser installed" if p.get("ego_binary_found") else "ego-browser NOT installed"
        node_status = "Node.js ready" if p["node_available"] else "Node.js missing"
        lines.append(f"Browser Agent : Ego Lite ({ego_bin}, {node_status})")
        if p.get("ego_install_advice"):
            lines.append(f"  [!] Advice  : {p['ego_install_advice']}")
    elif backend == "cdp":
        cdp_state = "active on port 9222" if p.get("linux_cdp_reachable") else "idle (auto-launches or attaches on demand)"
        browser_bin = p.get("linux_browser_path") or "not found (install Chrome/Chromium)"
        lines.append(f"Browser Agent : Linux Chrome CDP Bridge ({cdp_state}, browser={browser_bin})")
    else:
        lines.append(f"Browser Agent : DISABLED ({p['ego_lite_reason']})")

    lines.append("")
    lines.append(f"MCP Tools     : {mcp['total_active']} active, {mcp['total_disabled']} disabled")
    if mcp["namespaces"]:
        for ns, tools in mcp["namespaces"].items():
            lines.append(f"  - {ns:<12}: {len(tools)} tool(s) ({', '.join(tools)})")
    else:
        lines.append("  - No MCP tool registrations found under src/mcp/tools/*/register.py")

    if mcp["disabled_namespaces"]:
        for ns, tools in mcp["disabled_namespaces"].items():
            lines.append(f"  - {ns:<12}: {len(tools)} disabled on {p['os']}")

    lines.append("")
    lines.append("Core Packages :")
    for name, ok in pkgs.items():
        mark = "OK" if ok else "MISSING"
        lines.append(f"  - {name:<14}: {mark}")

    lines.append("")
    lines.append(
        f"Orchestrator  : tasks={orch['total_tasks']}, "
        f"interrupted={orch['interrupted_tasks']}, "
        f"last_topic={orch['last_topic'] or 'none'}"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"{APP_DISPLAY_NAME} Diagnostics")
    parser.add_argument("--json", action="store_true", help="Output report as JSON")
    parser.add_argument("--root", type=Path, default=None, help="Project root directory")
    args = parser.parse_args(argv)

    report = run_doctor(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
