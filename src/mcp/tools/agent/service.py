"""Local asyncio task orchestrator service for xiaovox.

Complements XiaoVox's cloud LLM planner by managing durable request/task IDs,
background execution (surviving WebSocket disconnects), logical error
verification, loop/stagnation detection, and JSONL step logs.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.logging import get_logger

logger = get_logger()

ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
TaskFinishedCallback = Callable[["TaskRecord"], Awaitable[None] | None]

_MAX_TASKS_IN_MEMORY = 100
_MAX_TASK_LOG_FILES = 200
_MAX_TASK_LOG_AGE_DAYS = 30
_DEFAULT_MAX_STEPS = 15
_DEFAULT_MAX_REPEATS = 3
_DEFAULT_TASK_TIMEOUT = 300
_SUMMARY_LIMIT = 240
_TRANSIENT_ERROR_MARKERS = (
    "timeout",
    "timed out",
    "connection",
    "websocket",
    "temporarily",
    "reset by peer",
    "network",
)


def generate_task_id(prefix: str = "task") -> str:
    """Generate a short, sortable, human-friendly request/task ID."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    suffix = uuid.uuid4().hex[:6]
    return f"{prefix}-{stamp}-{suffix}"


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    except TypeError:
        return str(value)


def _hash_signature(tool: str, args: dict[str, Any], result_sig: str) -> str:
    raw = f"{tool}|{_canonical_json(args)}|{result_sig}"
    return hashlib.sha1(raw.encode("utf-8", errors="replace")).hexdigest()[:16]


def inspect_tool_result(result: Any) -> tuple[bool, str, str]:
    """Inspect a tool execution payload for logical failure.

    Returns:
        (is_failure, summary, result_signature)
    """
    if isinstance(result, dict):
        if result.get("isError"):
            detail = _extract_content_text(result) or "isError=True"
            return True, detail[:_SUMMARY_LIMIT], f"err:{len(detail)}:{detail[:80]}"

        # Unwrap MCP content envelope when present
        text = _extract_content_text(result)
        if text is not None:
            stripped = text.strip()
            if stripped.startswith("{"):
                try:
                    inner = json.loads(stripped)
                    if isinstance(inner, dict):
                        return _inspect_payload_dict(inner, raw_len=len(stripped))
                except Exception:
                    pass
            return False, stripped[:_SUMMARY_LIMIT], f"txt:{len(stripped)}:{stripped[:80]}"

        return _inspect_payload_dict(result, raw_len=len(_canonical_json(result)))

    text = str(result or "")
    return False, text[:_SUMMARY_LIMIT], f"str:{len(text)}:{text[:80]}"


def _extract_content_text(envelope: dict[str, Any]) -> str | None:
    content = envelope.get("content")
    if not isinstance(content, list):
        return None
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            return str(item.get("text") or "")
    return None


def _inspect_payload_dict(payload: dict[str, Any], *, raw_len: int) -> tuple[bool, str, str]:
    status = str(payload.get("status") or "").lower()
    if status in ("error", "timeout", "failed"):
        detail = (
            payload.get("message")
            or payload.get("error")
            or payload.get("stderr")
            or f"exit_code={payload.get('exit_code')}"
        )
        msg = f"status={status}: {str(detail).strip()}"[:_SUMMARY_LIMIT]
        return True, msg, f"fail:{status}:{raw_len}:{msg[:60]}"

    if payload.get("success") is False:
        detail = payload.get("message") or payload.get("error") or "success=False"
        msg = f"success=False: {str(detail).strip()}"[:_SUMMARY_LIMIT]
        return True, msg, f"fail:false:{raw_len}:{msg[:60]}"

    exit_code = payload.get("exit_code")
    if isinstance(exit_code, int) and exit_code != 0:
        detail = payload.get("stderr") or payload.get("stdout") or ""
        msg = f"exit_code={exit_code}: {str(detail).strip()}"[:_SUMMARY_LIMIT]
        return True, msg, f"fail:rc{exit_code}:{raw_len}:{msg[:60]}"

    summary = _canonical_json(payload)[:_SUMMARY_LIMIT]
    return False, summary, f"ok:{raw_len}:{hashlib.sha1(summary.encode('utf-8', errors='replace')).hexdigest()[:10]}"


def _default_task_log_dir() -> Path | None:
    try:
        from src.utils.resource_finder import get_log_dir

        path = get_log_dir() / "tasks"
        path.mkdir(parents=True, exist_ok=True)
        return path
    except Exception:
        return None


@dataclass
class TaskStepRecord:
    step_id: str
    index: int
    tool: str
    status: str  # running | ok | error | loop_detected | skipped
    duration_ms: int = 0
    summary: str = ""
    signature: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "index": self.index,
            "tool": self.tool,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "summary": self.summary,
            "timestamp": self.timestamp,
        }


@dataclass
class TaskRecord:
    task_id: str
    goal: str
    topic: str = ""
    status: str = "pending"  # pending | running | completed | failed | cancelled | timeout | interrupted
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    finished_at: str | None = None
    max_steps: int = _DEFAULT_MAX_STEPS
    max_repeats: int = _DEFAULT_MAX_REPEATS
    timeout_seconds: int = _DEFAULT_TASK_TIMEOUT
    error: str = ""
    steps: list[TaskStepRecord] = field(default_factory=list)
    log_path: str = ""
    _recent_signatures: list[str] = field(default_factory=list, repr=False)

    def touch(self) -> None:
        self.updated_at = datetime.now(timezone.utc).isoformat()

    def to_summary(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "goal": self.goal,
            "topic": self.topic or self.goal,
            "status": self.status,
            "step_count": len(self.steps),
            "max_steps": self.max_steps,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "finished_at": self.finished_at,
            "log_path": self.log_path,
        }

    def to_detail(self, *, max_steps_tail: int = 20) -> dict[str, Any]:
        data = self.to_summary()
        data["steps"] = [s.to_dict() for s in self.steps[-max_steps_tail:]]
        return data

    def to_persisted(self) -> dict[str, Any]:
        return self.to_detail(max_steps_tail=30)

    @classmethod
    def from_persisted(cls, data: dict[str, Any]) -> TaskRecord:
        steps = [
            TaskStepRecord(
                step_id=str(s.get("step_id") or ""),
                index=int(s.get("index", idx + 1) or (idx + 1)),
                tool=str(s.get("tool") or ""),
                status=str(s.get("status") or "ok"),
                duration_ms=int(s.get("duration_ms", 0) or 0),
                summary=str(s.get("summary") or ""),
                timestamp=str(s.get("timestamp") or datetime.now(timezone.utc).isoformat()),
            )
            for idx, s in enumerate(data.get("steps") or [])
            if isinstance(s, dict)
        ]
        status = str(data.get("status") or "pending")
        error = str(data.get("error") or "")
        # Tasks left running before restart are marked interrupted so XiaoVox knows they didn't finish.
        if status == "running":
            status = "interrupted"
            if not error:
                error = "Proses berhenti/restart sebelum tugas selesai."
        return cls(
            task_id=str(data.get("task_id") or generate_task_id()),
            goal=str(data.get("goal") or "unnamed task"),
            topic=str(data.get("topic") or data.get("goal") or ""),
            status=status,
            created_at=str(data.get("created_at") or datetime.now(timezone.utc).isoformat()),
            updated_at=str(data.get("updated_at") or datetime.now(timezone.utc).isoformat()),
            finished_at=data.get("finished_at"),
            max_steps=int(data.get("max_steps", _DEFAULT_MAX_STEPS) or _DEFAULT_MAX_STEPS),
            max_repeats=int(data.get("max_repeats", _DEFAULT_MAX_REPEATS) or _DEFAULT_MAX_REPEATS),
            timeout_seconds=int(data.get("timeout_seconds", _DEFAULT_TASK_TIMEOUT) or _DEFAULT_TASK_TIMEOUT),
            error=error,
            steps=steps,
            log_path=str(data.get("log_path") or ""),
        )


class AgentOrchestratorService:
    """In-process Python asyncio orchestrator with request IDs and loop guards."""

    def __init__(
        self,
        *,
        tool_executor: ToolExecutor | None = None,
        log_dir: Path | None = None,
        memory_service: Any | None = None,
        on_task_finished: TaskFinishedCallback | None = None,
    ) -> None:
        self._tool_executor = tool_executor
        self._log_dir = log_dir if log_dir is not None else _default_task_log_dir()
        self._memory_service = memory_service
        self._on_task_finished = on_task_finished
        self._tasks: dict[str, TaskRecord] = {}
        self._bg_tasks: dict[str, asyncio.Task[None]] = {}
        self._tool_stats: dict[str, dict[str, int]] = {}
        self._last_topic: str = ""
        self._last_task_id: str = ""
        self._lock = asyncio.Lock()
        self._load_state()
        self._cleanup_old_task_logs()

    def set_tool_executor(self, tool_executor: ToolExecutor) -> None:
        self._tool_executor = tool_executor

    def set_on_task_finished(self, callback: TaskFinishedCallback | None) -> None:
        self._on_task_finished = callback

    def get_unfinished_summary(self) -> dict[str, Any]:
        """Lightweight synchronous summary for reconnect/session hooks."""
        items = sorted(self._tasks.values(), key=lambda r: r.updated_at, reverse=True)
        unfinished = [
            {"task_id": r.task_id, "topic": r.topic or r.goal, "status": r.status}
            for r in items
            if r.status in ("pending", "running", "interrupted")
        ]
        return {
            "last_topic": self._last_topic,
            "last_task_id": self._last_task_id,
            "unfinished_count": len(unfinished),
            "unfinished": unfinished[:5],
        }

    def _cleanup_old_task_logs(
        self,
        *,
        max_files: int = _MAX_TASK_LOG_FILES,
        max_age_days: int = _MAX_TASK_LOG_AGE_DAYS,
    ) -> int:
        if self._log_dir is None or not self._log_dir.is_dir():
            return 0
        removed = 0
        cutoff = time.time() - (max_age_days * 86400)
        try:
            files = sorted(
                self._log_dir.glob("*.jsonl"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for idx, path in enumerate(files):
                try:
                    too_many = idx >= max_files
                    too_old = path.stat().st_mtime < cutoff
                    if too_many or too_old:
                        path.unlink(missing_ok=True)
                        removed += 1
                except OSError:
                    continue
        except OSError as exc:
            logger.debug("[agent] Task log cleanup skipped: %s", exc)
        return removed

    def _state_file(self) -> Path | None:
        if self._log_dir is None:
            return None
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            return self._log_dir / "state.json"
        except Exception:
            return None

    def _load_state(self) -> None:
        state_file = self._state_file()
        if state_file is None or not state_file.is_file():
            return
        try:
            payload = json.loads(state_file.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                return
            self._last_topic = str(payload.get("last_topic") or "")
            self._last_task_id = str(payload.get("last_task_id") or "")
            raw_stats = payload.get("tool_stats") or {}
            if isinstance(raw_stats, dict):
                for tool_name, entry in raw_stats.items():
                    if isinstance(entry, dict):
                        self._tool_stats[str(tool_name)] = {
                            "calls": int(entry.get("calls", 0) or 0),
                            "ok": int(entry.get("ok", 0) or 0),
                            "error": int(entry.get("error", 0) or 0),
                            "loop_detected": int(entry.get("loop_detected", 0) or 0),
                            "total_duration_ms": int(entry.get("total_duration_ms", 0) or 0),
                        }
            for item in payload.get("tasks") or []:
                if isinstance(item, dict):
                    rec = TaskRecord.from_persisted(item)
                    self._tasks[rec.task_id] = rec
            self._prune_old_tasks()
        except Exception as exc:
            logger.debug("[agent] Failed loading state %s: %s", state_file, exc)

    def _save_state(self) -> None:
        state_file = self._state_file()
        if state_file is None:
            return
        try:
            payload = {
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "last_topic": self._last_topic,
                "last_task_id": self._last_task_id,
                "tool_stats": self._tool_stats,
                "tasks": [r.to_persisted() for r in self._tasks.values()],
            }
            tmp_file = state_file.with_suffix(".json.tmp")
            tmp_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            tmp_file.replace(state_file)
        except Exception as exc:
            logger.debug("[agent] Failed saving state %s: %s", state_file, exc)

    def _record_tool_metric(self, tool_name: str, status: str, duration_ms: int) -> None:
        entry = self._tool_stats.setdefault(
            tool_name,
            {"calls": 0, "ok": 0, "error": 0, "loop_detected": 0, "total_duration_ms": 0},
        )
        entry["calls"] += 1
        if status == "ok":
            entry["ok"] += 1
        elif status == "loop_detected":
            entry["loop_detected"] += 1
        else:
            entry["error"] += 1
        entry["total_duration_ms"] += max(0, int(duration_ms))

    def _format_tool_metrics(self, tool_filter: str = "") -> list[dict[str, Any]]:
        flt = (tool_filter or "").strip().lower()
        rows: list[dict[str, Any]] = []
        for name, entry in self._tool_stats.items():
            if flt and flt not in name.lower():
                continue
            calls = entry["calls"]
            ok = entry["ok"]
            rate = round((ok / calls) * 100, 1) if calls > 0 else 0.0
            avg_ms = int(entry["total_duration_ms"] / calls) if calls > 0 else 0
            rows.append(
                {
                    "tool": name,
                    "calls": calls,
                    "ok": ok,
                    "error": entry["error"],
                    "loop_detected": entry["loop_detected"],
                    "success_rate_pct": rate,
                    "avg_duration_ms": avg_ms,
                }
            )
        rows.sort(key=lambda r: (-r["calls"], r["tool"]))
        return rows

    def _task_log_file(self, task_id: str) -> Path | None:
        if self._log_dir is None:
            return None
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            return self._log_dir / f"{task_id}.jsonl"
        except Exception:
            return None

    def _append_log(self, record: TaskRecord, event: str, payload: dict[str, Any]) -> None:
        log_file = self._task_log_file(record.task_id)
        if log_file is None:
            return
        record.log_path = str(log_file)
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "task_id": record.task_id,
            "event": event,
            **payload,
        }
        try:
            with log_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception as exc:
            logger.debug("[agent] Failed writing task log %s: %s", log_file, exc)

    def _prune_old_tasks(self) -> None:
        if len(self._tasks) <= _MAX_TASKS_IN_MEMORY:
            return
        removable = [
            tid
            for tid, rec in self._tasks.items()
            if rec.status in ("completed", "failed", "cancelled", "timeout")
        ]
        for tid in removable[: max(0, len(self._tasks) - _MAX_TASKS_IN_MEMORY)]:
            self._tasks.pop(tid, None)
            self._bg_tasks.pop(tid, None)

    def _create_record(
        self,
        goal: str,
        *,
        topic: str = "",
        task_id: str = "",
        max_steps: int = _DEFAULT_MAX_STEPS,
        max_repeats: int = _DEFAULT_MAX_REPEATS,
        timeout_seconds: int = _DEFAULT_TASK_TIMEOUT,
    ) -> TaskRecord:
        tid = task_id.strip() if task_id and task_id.strip() else generate_task_id()
        if tid in self._tasks:
            raise ValueError(f"Task ID sudah ada: {tid}")
        clean_goal = (goal or "").strip() or "unnamed task"
        clean_topic = (topic or "").strip() or clean_goal
        record = TaskRecord(
            task_id=tid,
            goal=clean_goal,
            topic=clean_topic,
            max_steps=max(1, min(int(max_steps or _DEFAULT_MAX_STEPS), 50)),
            max_repeats=max(2, min(int(max_repeats or _DEFAULT_MAX_REPEATS), 10)),
            timeout_seconds=max(5, min(int(timeout_seconds or _DEFAULT_TASK_TIMEOUT), 1800)),
        )
        self._tasks[tid] = record
        self._last_task_id = tid
        self._last_topic = clean_topic
        self._prune_old_tasks()
        self._append_log(
            record,
            "task_created",
            {
                "goal": record.goal,
                "topic": record.topic,
                "max_steps": record.max_steps,
                "max_repeats": record.max_repeats,
                "timeout_seconds": record.timeout_seconds,
            },
        )
        self._save_state()
        return record

    async def start_task(
        self,
        goal: str,
        steps: list[dict[str, Any]] | str,
        *,
        topic: str = "",
        task_id: str = "",
        max_steps: int = _DEFAULT_MAX_STEPS,
        max_repeats: int = _DEFAULT_MAX_REPEATS,
        timeout_seconds: int = _DEFAULT_TASK_TIMEOUT,
    ) -> dict[str, Any]:
        """Start a tracked background multi-step task and return its task_id."""
        if self._tool_executor is None:
            raise RuntimeError("Tool executor belum terpasang pada orchestrator.")

        parsed_steps = self._parse_steps(steps)
        if not parsed_steps:
            raise ValueError("steps tidak boleh kosong.")

        async with self._lock:
            record = self._create_record(
                goal,
                topic=topic,
                task_id=task_id,
                max_steps=max_steps,
                max_repeats=max_repeats,
                timeout_seconds=timeout_seconds,
            )
            record.status = "running"
            record.touch()
            self._save_state()

        bg = asyncio.create_task(
            self._run_plan(record, parsed_steps),
            name=f"agent:{record.task_id}",
        )
        self._bg_tasks[record.task_id] = bg
        logger.info(
            "[agent] Started background task %s (%d steps): %s",
            record.task_id,
            len(parsed_steps),
            record.goal[:100],
        )
        return {
            "status": "accepted",
            "task_id": record.task_id,
            "topic": record.topic,
            "task_status": record.status,
            "planned_steps": len(parsed_steps),
            "log_path": record.log_path,
        }

    async def run_step(
        self,
        tool: str,
        arguments: dict[str, Any] | str = "",
        *,
        task_id: str = "",
        goal: str = "",
        topic: str = "",
        step_id: str = "",
        max_steps: int = _DEFAULT_MAX_STEPS,
        max_repeats: int = _DEFAULT_MAX_REPEATS,
    ) -> dict[str, Any]:
        """Execute a single tracked & verified step inside a task_id."""
        if self._tool_executor is None:
            raise RuntimeError("Tool executor belum terpasang pada orchestrator.")

        tool_name = (tool or "").strip()
        if not tool_name:
            raise ValueError("Nama tool tidak boleh kosong.")
        if tool_name.startswith("agent."):
            raise ValueError("Orchestrator tidak mengizinkan rekursi ke tool agent.*.")

        args = self._parse_args(arguments)

        async with self._lock:
            if task_id and task_id.strip() in self._tasks:
                record = self._tasks[task_id.strip()]
                if topic and topic.strip():
                    record.topic = topic.strip()
                    self._last_topic = record.topic
                self._last_task_id = record.task_id
            else:
                record = self._create_record(
                    goal or f"{tool_name}",
                    topic=topic,
                    task_id=task_id,
                    max_steps=max_steps,
                    max_repeats=max_repeats,
                )
            if record.status in ("cancelled", "timeout"):
                raise ValueError(f"Task {record.task_id} sudah berstatus {record.status}.")
            if len(record.steps) >= record.max_steps:
                record.status = "failed"
                record.error = f"Melebihi batas max_steps ({record.max_steps})."
                record.finished_at = datetime.now(timezone.utc).isoformat()
                record.touch()
                self._append_log(record, "task_failed", {"error": record.error})
                self._save_state()
                return {
                    "status": "error",
                    "task_id": record.task_id,
                    "error": record.error,
                }
            record.status = "running"
            record.touch()
            self._save_state()

        step = await self._execute_step(record, tool_name, args, step_id=step_id)
        return {
            "status": "ok" if step.status == "ok" else "error",
            "task_id": record.task_id,
            "topic": record.topic,
            "step": step.to_dict(),
            "task_status": record.status,
            "log_path": record.log_path,
        }

    async def get_task_status(
        self, task_id: str, *, include_steps: bool = True, max_steps_tail: int = 20
    ) -> dict[str, Any]:
        tid = (task_id or "").strip()
        record = self._tasks.get(tid)
        if record is None:
            return {"status": "error", "message": f"Task tidak ditemukan: {tid}"}
        return {
            "status": "success",
            "task": record.to_detail(max_steps_tail=max_steps_tail)
            if include_steps
            else record.to_summary(),
        }

    async def list_tasks(self, *, limit: int = 20, status_filter: str = "") -> dict[str, Any]:
        flt = (status_filter or "").strip().lower()
        items = list(self._tasks.values())
        if flt:
            items = [rec for rec in items if rec.status == flt]
        items.sort(key=lambda r: r.updated_at, reverse=True)
        lim = max(1, min(int(limit or 20), 100))
        return {
            "status": "success",
            "count": len(items[:lim]),
            "total": len(items),
            "tasks": [r.to_summary() for r in items[:lim]],
        }

    async def get_metrics(self, *, tool_filter: str = "") -> dict[str, Any]:
        """Compute task completion rate and per-tool success-rate metrics."""
        counts = {
            "completed": 0,
            "failed": 0,
            "cancelled": 0,
            "timeout": 0,
            "interrupted": 0,
            "running": 0,
            "pending": 0,
        }
        for rec in self._tasks.values():
            counts[rec.status] = counts.get(rec.status, 0) + 1
        total = len(self._tasks)
        finished_eval = (
            counts["completed"]
            + counts["failed"]
            + counts["timeout"]
            + counts["interrupted"]
        )
        task_rate = round((counts["completed"] / finished_eval) * 100, 1) if finished_eval > 0 else 0.0
        tool_rows = self._format_tool_metrics(tool_filter)
        return {
            "status": "success",
            "overall": {
                "total_tasks": total,
                **counts,
                "task_success_rate_pct": task_rate,
            },
            "tools": tool_rows,
        }

    async def get_context(self, *, max_unfinished: int = 5) -> dict[str, Any]:
        """Return unfinished tasks, last task, last topic, and success-rate insights."""
        items = sorted(self._tasks.values(), key=lambda r: r.updated_at, reverse=True)
        unfinished = [
            r.to_summary()
            for r in items
            if r.status in ("pending", "running", "interrupted")
        ][: max(1, min(int(max_unfinished or 5), 20))]
        last_task = None
        if self._last_task_id and self._last_task_id in self._tasks:
            last_task = self._tasks[self._last_task_id].to_detail(max_steps_tail=5)
        elif items:
            last_task = items[0].to_detail(max_steps_tail=5)

        metrics = await self.get_metrics()
        tool_rows = metrics["tools"]
        weakest = [t for t in tool_rows if t["calls"] >= 2 and t["success_rate_pct"] < 80.0][:3]
        strongest = [t for t in tool_rows if t["calls"] >= 2 and t["success_rate_pct"] >= 80.0][:3]
        return {
            "status": "success",
            "last_topic": self._last_topic or (last_task["topic"] if last_task else ""),
            "last_task": last_task,
            "unfinished_tasks": unfinished,
            "overall_success_rate_pct": metrics["overall"]["task_success_rate_pct"],
            "overall": metrics["overall"],
            "tool_insights": {
                "strongest": strongest,
                "weakest": weakest,
            },
        }

    async def cancel_task(self, task_id: str) -> dict[str, Any]:
        tid = (task_id or "").strip()
        record = self._tasks.get(tid)
        if record is None:
            return {"status": "error", "message": f"Task tidak ditemukan: {tid}"}

        bg = self._bg_tasks.get(tid)
        if bg is not None and not bg.done():
            bg.cancel()
            try:
                await bg
            except asyncio.CancelledError:
                pass

        if record.status in ("pending", "running"):
            record.status = "cancelled"
            record.error = "Dibatalkan oleh pengguna/server."
            record.finished_at = datetime.now(timezone.utc).isoformat()
            record.touch()
            self._append_log(record, "task_cancelled", {"error": record.error})
            self._save_state()

        return {"status": "success", "task": record.to_summary()}

    async def _run_plan(self, record: TaskRecord, steps: list[dict[str, Any]]) -> None:
        started = time.monotonic()
        try:
            for raw_step in steps:
                if len(record.steps) >= record.max_steps:
                    record.status = "failed"
                    record.error = f"Melebihi batas max_steps ({record.max_steps})."
                    break

                elapsed = time.monotonic() - started
                if elapsed >= record.timeout_seconds:
                    record.status = "timeout"
                    record.error = f"Task melebihi batas waktu {record.timeout_seconds} detik."
                    break

                tool_name = str(raw_step.get("tool") or "").strip()
                if not tool_name or tool_name.startswith("agent."):
                    record.status = "failed"
                    record.error = f"Tool tidak valid dalam plan: {tool_name!r}"
                    break

                args = self._parse_args(raw_step.get("args", raw_step.get("arguments", {})))
                step_id = str(raw_step.get("id") or "")
                stop_on_error = bool(raw_step.get("stop_on_error", True))
                retries = max(0, min(int(raw_step.get("retries", 0) or 0), 3))
                backoff_ms = max(100, min(int(raw_step.get("backoff_ms", 500) or 500), 5000))

                step = await self._execute_step(record, tool_name, args, step_id=step_id)
                attempt = 0
                while (
                    step.status == "error"
                    and attempt < retries
                    and self._is_transient_error(step.summary)
                ):
                    attempt += 1
                    logger.info(
                        "[agent] Retrying %s/%s (%d/%d) after %dms due to transient error: %s",
                        record.task_id,
                        step.step_id,
                        attempt,
                        retries,
                        backoff_ms * attempt,
                        step.summary[:120],
                    )
                    await asyncio.sleep((backoff_ms * attempt) / 1000.0)
                    retry_sid = f"{step_id or record.task_id}-r{attempt}"
                    step = await self._execute_step(record, tool_name, args, step_id=retry_sid)

                if step.status == "loop_detected":
                    record.status = "failed"
                    record.error = step.summary
                    break
                if step.status == "error" and stop_on_error:
                    record.status = "failed"
                    record.error = f"Langkah {step.step_id} ({tool_name}) gagal: {step.summary}"
                    break
            else:
                record.status = "completed"
        except asyncio.CancelledError:
            record.status = "cancelled"
            record.error = "Task dibatalkan."
            record.finished_at = datetime.now(timezone.utc).isoformat()
            record.touch()
            self._append_log(record, "task_cancelled", {"error": record.error})
            raise
        except Exception as exc:
            record.status = "failed"
            record.error = str(exc)
            logger.error("[agent] Task %s crashed: %s", record.task_id, exc, exc_info=True)
        finally:
            if record.status in ("completed", "failed", "cancelled", "timeout"):
                record.finished_at = record.finished_at or datetime.now(timezone.utc).isoformat()
                record.touch()
                self._append_log(
                    record,
                    f"task_{record.status}",
                    {"error": record.error, "step_count": len(record.steps)},
                )
            self._save_state()
            if record.status == "completed" and self._memory_service is not None:
                await self._maybe_record_skill_hint(record)
            if record.status in ("completed", "failed", "cancelled", "timeout"):
                await self._notify_task_finished(record)

    async def _execute_step(
        self,
        record: TaskRecord,
        tool_name: str,
        args: dict[str, Any],
        *,
        step_id: str = "",
    ) -> TaskStepRecord:
        idx = len(record.steps) + 1
        sid = step_id.strip() or f"{record.task_id}-s{idx}"
        step = TaskStepRecord(step_id=sid, index=idx, tool=tool_name, status="running")
        record.steps.append(step)
        record.touch()

        t0 = time.monotonic()
        try:
            assert self._tool_executor is not None
            raw_result = await self._tool_executor(tool_name, args)
            is_fail, summary, result_sig = inspect_tool_result(raw_result)
            step.duration_ms = int((time.monotonic() - t0) * 1000)
            step.summary = summary
            step.signature = _hash_signature(tool_name, args, result_sig)
            record._recent_signatures.append(step.signature)

            # Loop / stagnation detection
            repeats = sum(
                1 for sig in record._recent_signatures[-6:] if sig == step.signature
            )
            if repeats >= record.max_repeats:
                step.status = "loop_detected"
                step.summary = (
                    f"Loop terdeteksi ({repeats}x hasil identik pada {tool_name}). "
                    f"Terakhir: {summary}"
                )[:_SUMMARY_LIMIT]
                logger.warning(
                    "[agent] %s/%s loop detected on %s (%dx)",
                    record.task_id,
                    sid,
                    tool_name,
                    repeats,
                )
            elif is_fail:
                step.status = "error"
                logger.warning(
                    "[agent] %s/%s tool %s failed (%dms): %s",
                    record.task_id,
                    sid,
                    tool_name,
                    step.duration_ms,
                    summary,
                )
            else:
                step.status = "ok"
                logger.info(
                    "[agent] %s/%s tool %s ok (%dms)",
                    record.task_id,
                    sid,
                    tool_name,
                    step.duration_ms,
                )
        except Exception as exc:
            step.duration_ms = int((time.monotonic() - t0) * 1000)
            step.status = "error"
            step.summary = str(exc)[:_SUMMARY_LIMIT]
            logger.warning(
                "[agent] %s/%s tool %s raised exception: %s",
                record.task_id,
                sid,
                tool_name,
                step.summary,
            )

        record.touch()
        self._record_tool_metric(tool_name, step.status, step.duration_ms)
        self._append_log(record, "step_done", step.to_dict())
        self._save_state()
        return step

    @staticmethod
    def _is_transient_error(summary: str) -> bool:
        low = (summary or "").lower()
        return any(marker in low for marker in _TRANSIENT_ERROR_MARKERS)

    async def _notify_task_finished(self, record: TaskRecord) -> None:
        if self._on_task_finished is None:
            return
        try:
            res = self._on_task_finished(record)
            if asyncio.iscoroutine(res):
                await res
        except Exception as exc:
            logger.debug("[agent] Task finished callback error: %s", exc)

    async def _maybe_record_skill_hint(self, record: TaskRecord) -> None:
        """Persist completed multi-step task summary into SkillMemoryService (skills.*)."""
        try:
            recorder = getattr(self._memory_service, "record_run", None)
            if callable(recorder):
                res = recorder(record.goal, [s.to_dict() for s in record.steps])
                if asyncio.iscoroutine(res):
                    await res
                return
            sync_recorder = getattr(self._memory_service, "record_success_sync", None)
            if callable(sync_recorder):
                tools_seq = " -> ".join(s.tool for s in record.steps[-8:])
                note = f"{len(record.steps)} steps: {tools_seq}"
                sync_recorder(
                    kind="orchestrated_task",
                    target=record.topic or record.goal,
                    title=record.goal,
                    note=note,
                )
        except Exception as exc:
            logger.debug("[agent] Skill memory hint skipped: %s", exc)

    @staticmethod
    def _parse_steps(steps: list[dict[str, Any]] | str) -> list[dict[str, Any]]:
        if isinstance(steps, str):
            raw = steps.strip()
            if not raw:
                return []
            parsed = json.loads(raw)
        else:
            parsed = steps
        if not isinstance(parsed, list):
            raise ValueError("steps harus berupa JSON array.")
        out: list[dict[str, Any]] = []
        for item in parsed:
            if not isinstance(item, dict):
                raise ValueError("Setiap item di steps harus berupa object.")
            out.append(item)
        return out

    @staticmethod
    def _parse_args(arguments: dict[str, Any] | str | None) -> dict[str, Any]:
        if arguments is None or arguments == "":
            return {}
        if isinstance(arguments, str):
            parsed = json.loads(arguments)
            if not isinstance(parsed, dict):
                raise ValueError("arguments harus berupa JSON object.")
            return parsed
        if isinstance(arguments, dict):
            return arguments
        raise ValueError("arguments harus berupa object atau JSON string.")
