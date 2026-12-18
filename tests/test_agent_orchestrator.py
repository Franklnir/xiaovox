"""Unit tests for the local asyncio task orchestrator (agent.*)."""

from __future__ import annotations

import asyncio
import json

import pytest

from src.mcp.tools.agent import AgentOrchestratorService, register_agent_tools


@pytest.mark.asyncio
async def test_start_task_assigns_id_and_completes_with_jsonl_log(tmp_path):
    calls: list[tuple[str, dict]] = []

    async def fake_exec(tool: str, args: dict) -> dict:
        calls.append((tool, args))
        return {"content": [{"type": "text", "text": json.dumps({"status": "success", "tool": tool})}]}

    svc = AgentOrchestratorService(tool_executor=fake_exec, log_dir=tmp_path)
    started = await svc.start_task(
        "build and check",
        [
            {"tool": "dev.list_files", "args": {"path": ""}},
            {"tool": "dev.run_command", "args": {"command": "echo ok"}},
        ],
    )
    assert started["status"] == "accepted"
    tid = started["task_id"]
    assert tid.startswith("task-")

    for _ in range(50):
        status = await svc.get_task_status(tid)
        if status["task"]["status"] == "completed":
            break
        await asyncio.sleep(0.01)

    detail = (await svc.get_task_status(tid))["task"]
    assert detail["status"] == "completed"
    assert detail["step_count"] == 2
    assert len(calls) == 2

    log_file = tmp_path / f"{tid}.jsonl"
    assert log_file.is_file()
    lines = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    assert any(line["event"] == "task_completed" for line in lines)


@pytest.mark.asyncio
async def test_run_step_detects_logical_error_and_loop(tmp_path):
    async def stagnant_exec(tool: str, args: dict) -> dict:
        return {"content": [{"type": "text", "text": json.dumps({"status": "success", "data": "same"})}]}

    svc = AgentOrchestratorService(tool_executor=stagnant_exec, log_dir=tmp_path)
    r1 = await svc.run_step("ego.snapshot", "{}", task_id="req-loop-1", max_repeats=3)
    r2 = await svc.run_step("ego.snapshot", "{}", task_id="req-loop-1", max_repeats=3)
    r3 = await svc.run_step("ego.snapshot", "{}", task_id="req-loop-1", max_repeats=3)
    assert r1["step"]["status"] == "ok"
    assert r2["step"]["status"] == "ok"
    assert r3["step"]["status"] == "loop_detected"
    assert r3["status"] == "error"

    async def logical_fail_exec(tool: str, args: dict) -> dict:
        return {
            "content": [
                {"type": "text", "text": json.dumps({"status": "timeout", "exit_code": -1, "stderr": "timed out"})}
            ]
        }

    svc_fail = AgentOrchestratorService(tool_executor=logical_fail_exec, log_dir=tmp_path)
    rf = await svc_fail.run_step("dev.run_command", {"command": "sleep 99"})
    assert rf["status"] == "error"
    assert rf["step"]["status"] == "error"
    assert "timeout" in rf["step"]["summary"]


@pytest.mark.asyncio
async def test_cancel_background_task(tmp_path):
    gate = asyncio.Event()

    async def slow_exec(tool: str, args: dict) -> dict:
        await gate.wait()
        return {"status": "success"}

    svc = AgentOrchestratorService(tool_executor=slow_exec, log_dir=tmp_path)
    started = await svc.start_task("long job", [{"tool": "dev.run_command", "args": {"command": "slow"}}])
    tid = started["task_id"]
    await asyncio.sleep(0.02)

    cancelled = await svc.cancel_task(tid)
    assert cancelled["status"] == "success"
    assert cancelled["task"]["status"] == "cancelled"


def test_register_agent_tools_exposes_expected_names():
    registered = []
    register_agent_tools(registered.append)
    names = [t.name for t in registered]
    assert names == [
        "agent.start_task",
        "agent.run_step",
        "agent.task_status",
        "agent.list_tasks",
        "agent.cancel_task",
        "agent.get_context",
        "agent.get_metrics",
    ]


@pytest.mark.asyncio
async def test_persists_context_unfinished_tasks_and_success_metrics(tmp_path):
    async def mixed_exec(tool: str, args: dict) -> dict:
        if tool == "dev.run_command" and args.get("fail"):
            return {"status": "error", "exit_code": 1, "stderr": "boom"}
        return {"status": "success", "tool": tool}

    svc = AgentOrchestratorService(tool_executor=mixed_exec, log_dir=tmp_path)
    await svc.run_step("dev.run_command", {"fail": False}, task_id="t-ok", goal="Build app", topic="Skripsi XiaoVox")
    await svc.run_step("dev.run_command", {"fail": True}, task_id="t-ok", topic="Skripsi XiaoVox")

    # Simulate a completed task and a running task left over before restart
    started = await svc.start_task(
        "Quick done",
        [{"tool": "dev.list_files", "args": {}}],
        topic="Audit SIMBA",
        task_id="t-done",
    )
    assert started["topic"] == "Audit SIMBA"
    for _ in range(50):
        st = await svc.get_task_status("t-done")
        if st["task"]["status"] == "completed":
            break
        await asyncio.sleep(0.01)

    # Reload a brand-new instance from state.json on disk
    reloaded = AgentOrchestratorService(tool_executor=mixed_exec, log_dir=tmp_path)
    ctx = await reloaded.get_context()
    assert ctx["last_topic"] == "Audit SIMBA"
    assert ctx["last_task"]["task_id"] == "t-done"
    unfinished_ids = [t["task_id"] for t in ctx["unfinished_tasks"]]
    assert "t-ok" in unfinished_ids
    assert next(t for t in ctx["unfinished_tasks"] if t["task_id"] == "t-ok")["status"] == "interrupted"

    metrics = await reloaded.get_metrics()
    assert metrics["overall"]["completed"] == 1
    assert metrics["overall"]["interrupted"] == 1
    assert metrics["overall"]["task_success_rate_pct"] == 50.0
    dev_metric = next(r for r in metrics["tools"] if r["tool"] == "dev.run_command")
    assert dev_metric["calls"] == 2
    assert dev_metric["ok"] == 1
    assert dev_metric["error"] == 1
    assert dev_metric["success_rate_pct"] == 50.0
    assert ctx["tool_insights"]["weakest"][0]["tool"] == "dev.run_command"


@pytest.mark.asyncio
async def test_transient_retry_notification_skill_hint_and_log_retention(tmp_path):
    # Pre-seed 5 old jsonl files to verify retention pruning
    for i in range(5):
        p = tmp_path / f"old-{i}.jsonl"
        p.write_text('{"event":"old"}\n', encoding="utf-8")

    attempts = {"n": 0}
    notified: list[str] = []
    recorded_skills: list[dict] = []

    class FakeSkillMemory:
        def record_success_sync(self, *, kind, target, title="", aliases="", note=""):
            recorded_skills.append(
                {"kind": kind, "target": target, "title": title, "note": note}
            )

    async def flaky_exec(tool: str, args: dict) -> dict:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return {"status": "timeout", "exit_code": -1, "stderr": "temporary timeout"}
        return {"status": "success", "tool": tool}

    svc = AgentOrchestratorService(
        tool_executor=flaky_exec,
        log_dir=tmp_path,
        memory_service=FakeSkillMemory(),
        on_task_finished=lambda rec: notified.append(rec.status),
    )
    removed = svc._cleanup_old_task_logs(max_files=2, max_age_days=30)
    assert removed == 3

    started = await svc.start_task(
        "Deploy check",
        [{"tool": "dev.run_command", "args": {"command": "echo hi"}, "retries": 2, "backoff_ms": 100}],
        topic="Deploy Xichi",
        task_id="t-retry",
    )
    assert started["status"] == "accepted"

    for _ in range(50):
        st = await svc.get_task_status("t-retry")
        if st["task"]["status"] == "completed":
            break
        await asyncio.sleep(0.02)

    assert attempts["n"] == 2
    assert notified == ["completed"]
    assert len(recorded_skills) == 1
    assert recorded_skills[0]["kind"] == "orchestrated_task"
    assert recorded_skills[0]["target"] == "Deploy Xichi"
