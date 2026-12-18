"""Persistent JSONL recorder and reader for MCP tool call outcomes."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_MAX_ENTRIES = 400


def _log_path(repo_root: Path | None = None) -> Path:
    root = repo_root or Path.cwd()
    path = root / "logs" / "tool_calls.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def record_tool_call(
    tool_name: str,
    *,
    success: bool,
    duration_ms: int = 0,
    error: str = "",
    summary: str = "",
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Append one MCP tool invocation result to logs/tool_calls.jsonl."""
    entry = {
        "ts": datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S"),
        "tool": str(tool_name or "unknown"),
        "status": "success" if success else "failed",
        "duration_ms": max(0, int(duration_ms)),
        "error": str(error or "")[:300],
        "summary": str(summary or "")[:200],
    }
    try:
        path = _log_path(repo_root)
        with _LOCK:
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return entry


def read_tool_calls(limit: int = 120, repo_root: Path | None = None) -> list[dict[str, Any]]:
    """Return the most recent MCP tool call entries (newest first)."""
    path = _log_path(repo_root)
    if not path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    try:
        with _LOCK:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        for line in lines[-max(1, min(limit, _MAX_ENTRIES)) :]:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    entries.append(item)
            except Exception:
                continue
    except Exception:
        return []
    entries.reverse()
    return entries


def get_tool_call_stats(repo_root: Path | None = None) -> dict[str, Any]:
    """Compute total, success, failed, and success_rate from recorded tool calls."""
    entries = read_tool_calls(limit=_MAX_ENTRIES, repo_root=repo_root)
    total = len(entries)
    ok = sum(1 for e in entries if e.get("status") == "success")
    failed = total - ok
    rate = round((ok / total) * 100.0, 1) if total else 100.0
    return {"total": total, "success": ok, "failed": failed, "success_rate": rate}


def clear_tool_calls(repo_root: Path | None = None) -> None:
    """Clear the recorded MCP tool call history file."""
    path = _log_path(repo_root)
    try:
        with _LOCK:
            if path.is_file():
                path.write_text("", encoding="utf-8")
    except Exception:
        pass
