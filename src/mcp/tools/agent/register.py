"""MCP tool registration for local asyncio task orchestration (agent.*)."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from src.logging import get_logger
from src.mcp.tooling import McpTool, Property, PropertyList, PropertyType

from .service import AgentOrchestratorService, ToolExecutor

logger = get_logger()


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def register_agent_tools(
    add_tool: Callable[[McpTool], None],
    *,
    service: AgentOrchestratorService | None = None,
    tool_executor: ToolExecutor | None = None,
    memory_service: Any | None = None,
) -> AgentOrchestratorService:
    """Register agent.* task orchestrator MCP tools."""
    svc = (
        service
        if service is not None
        else AgentOrchestratorService(
            tool_executor=tool_executor,
            memory_service=memory_service,
        )
    )
    if tool_executor is not None and service is not None:
        svc.set_tool_executor(tool_executor)

    async def _start_task(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.start_task(
                    str(args.get("goal") or ""),
                    args.get("steps") or "[]",
                    topic=str(args.get("topic") or ""),
                    task_id=str(args.get("task_id") or ""),
                    max_steps=int(args.get("max_steps", 15) or 15),
                    max_repeats=int(args.get("max_repeats", 3) or 3),
                    timeout_seconds=int(args.get("timeout_seconds", 300) or 300),
                )
            )
        except Exception as exc:
            logger.warning("[agent.start_task] failed: %s", exc)
            return _dump({"status": "error", "message": str(exc)})

    async def _run_step(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.run_step(
                    str(args.get("tool") or ""),
                    args.get("arguments") or "{}",
                    task_id=str(args.get("task_id") or ""),
                    goal=str(args.get("goal") or ""),
                    topic=str(args.get("topic") or ""),
                    step_id=str(args.get("step_id") or ""),
                    max_steps=int(args.get("max_steps", 15) or 15),
                    max_repeats=int(args.get("max_repeats", 3) or 3),
                )
            )
        except Exception as exc:
            logger.warning("[agent.run_step] failed: %s", exc)
            return _dump({"status": "error", "message": str(exc)})

    async def _task_status(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.get_task_status(
                    str(args.get("task_id") or ""),
                    include_steps=bool(args.get("include_steps", True)),
                    max_steps_tail=int(args.get("max_steps_tail", 20) or 20),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _list_tasks(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.list_tasks(
                    limit=int(args.get("limit", 20) or 20),
                    status_filter=str(args.get("status_filter") or ""),
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _cancel_task(args: dict[str, Any]) -> str:
        try:
            return _dump(await svc.cancel_task(str(args.get("task_id") or "")))
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _get_context(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.get_context(
                    max_unfinished=int(args.get("max_unfinished", 5) or 5)
                )
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    async def _get_metrics(args: dict[str, Any]) -> str:
        try:
            return _dump(
                await svc.get_metrics(tool_filter=str(args.get("tool_filter") or ""))
            )
        except Exception as exc:
            return _dump({"status": "error", "message": str(exc)})

    tools = [
        McpTool(
            "agent.start_task",
            "PREFERRED for multi-step or long-running automation (3+ steps or >30s). Runs locally in background (survives WebSocket disconnects) and AUTOMATICALLY sends a follow-up nudge when finished so you can continue or report results. steps: JSON array of {tool, args?, id?, stop_on_error?}.",
            PropertyList(
                [
                    Property("goal", PropertyType.STRING),
                    Property("steps", PropertyType.STRING),
                    Property("topic", PropertyType.STRING, default_value=""),
                    Property("task_id", PropertyType.STRING, default_value=""),
                    Property(
                        "max_steps",
                        PropertyType.INTEGER,
                        default_value=15,
                        min_value=1,
                        max_value=50,
                    ),
                    Property(
                        "max_repeats",
                        PropertyType.INTEGER,
                        default_value=3,
                        min_value=2,
                        max_value=10,
                    ),
                    Property(
                        "timeout_seconds",
                        PropertyType.INTEGER,
                        default_value=300,
                        min_value=5,
                        max_value=1800,
                    ),
                ]
            ),
            _start_task,
        ),
        McpTool(
            "agent.run_step",
            "Execute a single tool step under a tracked task_id with automatic logical-error verification and loop/stagnation detection. arguments: JSON object string.",
            PropertyList(
                [
                    Property("tool", PropertyType.STRING),
                    Property("arguments", PropertyType.STRING, default_value="{}"),
                    Property("task_id", PropertyType.STRING, default_value=""),
                    Property("goal", PropertyType.STRING, default_value=""),
                    Property("topic", PropertyType.STRING, default_value=""),
                    Property("step_id", PropertyType.STRING, default_value=""),
                    Property(
                        "max_steps",
                        PropertyType.INTEGER,
                        default_value=15,
                        min_value=1,
                        max_value=50,
                    ),
                    Property(
                        "max_repeats",
                        PropertyType.INTEGER,
                        default_value=3,
                        min_value=2,
                        max_value=10,
                    ),
                ]
            ),
            _run_step,
        ),
        McpTool(
            "agent.task_status",
            "Check status, step history, errors, and JSONL log path of a task_id created by agent.start_task or agent.run_step.",
            PropertyList(
                [
                    Property("task_id", PropertyType.STRING),
                    Property("include_steps", PropertyType.BOOLEAN, default_value=True),
                    Property(
                        "max_steps_tail",
                        PropertyType.INTEGER,
                        default_value=20,
                        min_value=1,
                        max_value=50,
                    ),
                ]
            ),
            _task_status,
        ),
        McpTool(
            "agent.list_tasks",
            "List active and recent orchestrated tasks with their task_id, goal, status, and step count.",
            PropertyList(
                [
                    Property(
                        "limit",
                        PropertyType.INTEGER,
                        default_value=20,
                        min_value=1,
                        max_value=100,
                    ),
                    Property("status_filter", PropertyType.STRING, default_value=""),
                ]
            ),
            _list_tasks,
        ),
        McpTool(
            "agent.cancel_task",
            "Cancel a running background task by its task_id.",
            PropertyList([Property("task_id", PropertyType.STRING)]),
            _cancel_task,
        ),
        McpTool(
            "agent.get_context",
            "Call when resuming or unsure what happened last: returns last_topic, last_task, unfinished/interrupted tasks, overall task success rate, and strongest/weakest tool insights.",
            PropertyList(
                [
                    Property(
                        "max_unfinished",
                        PropertyType.INTEGER,
                        default_value=5,
                        min_value=1,
                        max_value=20,
                    ),
                ]
            ),
            _get_context,
        ),
        McpTool(
            "agent.get_metrics",
            "Get persistent task completion rate and per-tool success rate / average duration so XiaoVox can learn which tools and workflows are reliable.",
            PropertyList([Property("tool_filter", PropertyType.STRING, default_value="")]),
            _get_metrics,
        ),
    ]

    for tool in tools:
        add_tool(tool)
    logger.info("已注册 %d 个本地任务编排 MCP 工具 (agent.*)", len(tools))
    return svc
