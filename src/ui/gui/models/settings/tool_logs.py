"""MCP tool call logs, runtime logs, and activation verification code mixin."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Slot

from src.logging import get_logger
from src.utils.tool_call_logger import clear_tool_calls, get_tool_call_stats, read_tool_calls

logger = get_logger()


class SettingsToolLogsMixin:
    """Exposes MCP tool call history, runtime logs, and activation code to Qt Settings."""

    def _init_tool_logs_state(self) -> None:
        self._tool_logs_json: str = "[]"
        self._tool_stats_summary: str = "No MCP tool calls recorded yet."
        self._runtime_log_level: str = "ALL"
        self._runtime_logs_text: str = "Click Refresh to load recent logs."
        self._verification_code: str = ""
        self._verification_status_text: str = "Device activated or no code pending."

    def _refresh_tool_logs_data(self) -> None:
        entries = read_tool_calls(limit=120)
        stats = get_tool_call_stats()
        self._tool_logs_json = json.dumps(entries, ensure_ascii=False)
        if stats["total"] > 0:
            self._tool_stats_summary = (
                f"Total: {stats['total']}  ·  Success: {stats['success']} "
                f"({stats['success_rate']}%)  ·  Failed: {stats['failed']}"
            )
        else:
            self._tool_stats_summary = "No MCP tool calls recorded yet."

        self._runtime_logs_text = self._read_runtime_log_lines(self._runtime_log_level)
        self._refresh_verification_code()
        self.toolLogsChanged.emit()

    def _read_runtime_log_lines(self, level: str = "ALL", limit: int = 120) -> str:
        logs_dir = Path.cwd() / "logs"
        if not logs_dir.is_dir():
            return "No runtime log files found yet."
        candidates = sorted(
            [p for p in logs_dir.glob("*.log") if p.is_file()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            return "No runtime log files found yet."
        lines = candidates[0].read_text(encoding="utf-8", errors="ignore").splitlines()
        lvl = (level or "ALL").strip().upper()
        if lvl != "ALL":
            lines = [ln for ln in lines if lvl in ln.upper()]
        tail = lines[-max(1, min(limit, 300)) :]
        return "\n".join(tail) if tail else f"No {lvl} log lines found."

    def _refresh_verification_code(self) -> None:
        state_path = Path.cwd() / "config" / "activation_state.json"
        if state_path.is_file():
            try:
                data = json.loads(state_path.read_text(encoding="utf-8"))
                code = str(data.get("code") or "").strip()
                msg = str(data.get("message") or "").strip()
                self._verification_code = code
                if code:
                    self._verification_status_text = msg or "Enter this code at https://xiaozhi.me"
                else:
                    self._verification_status_text = msg or "Device activated or no code pending."
                return
            except Exception:
                pass
        self._verification_code = ""
        self._verification_status_text = "Device activated or no code pending."

    def _get_toolLogsJson(self) -> str:
        return self._tool_logs_json

    def _get_toolStatsSummary(self) -> str:
        return self._tool_stats_summary

    def _get_runtimeLogsText(self) -> str:
        return self._runtime_logs_text

    def _get_runtimeLogLevel(self) -> str:
        return self._runtime_log_level

    def _set_runtimeLogLevel(self, level: str) -> None:
        lvl = (level or "ALL").strip().upper()
        if lvl not in ("ALL", "INFO", "WARNING", "ERROR"):
            lvl = "ALL"
        if self._runtime_log_level != lvl:
            self._runtime_log_level = lvl
            self._runtime_logs_text = self._read_runtime_log_lines(lvl)
            self.toolLogsChanged.emit()

    def _get_verificationCode(self) -> str:
        return self._verification_code

    def _get_verificationStatusText(self) -> str:
        return self._verification_status_text

    @Slot()
    def refreshToolLogs(self) -> None:
        self._refresh_tool_logs_data()
        self.statusMessage.emit("Logs refreshed")

    @Slot()
    def clearToolLogs(self) -> None:
        clear_tool_calls()
        self._refresh_tool_logs_data()
        self.statusMessage.emit("MCP tool call history cleared")

    @Slot()
    def copyVerificationCode(self) -> None:
        if not self._verification_code:
            self.statusMessage.emit("No verification code pending")
            return
        try:
            from PySide6.QtWidgets import QApplication

            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(self._verification_code)
            self.statusMessage.emit(f"Copied verification code: {self._verification_code}")
        except Exception as exc:
            logger.debug("Clipboard copy failed: %s", exc)
