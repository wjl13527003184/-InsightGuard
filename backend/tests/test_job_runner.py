"""定时任务执行壳：超时兜底 + 有限重试 + 运行态可观测。

历史问题：8 个 job 统一 `max_instances=1`，一旦某个 job 卡住就永久不再触发，
只留一条无告警的日志（卡死任务只能靠 `scripts/fix_stuck_tasks.py` 人工兜底）。
"""

from __future__ import annotations

import time

from app.tasks import scheduler as sched


def test_run_job_records_success() -> None:
    calls: list[int] = []
    sched.run_job("unit_success", lambda: calls.append(1), retries=0)

    assert calls == [1]
    assert sched._JOB_STATE["unit_success"]["status"] == "success"
    assert sched._JOB_STATE["unit_success"]["lastError"] is None


def test_run_job_retries_then_marks_failed() -> None:
    calls: list[int] = []

    def boom() -> None:
        calls.append(1)
        raise RuntimeError("boom")

    sched.run_job("unit_fail", boom, retries=1)

    assert len(calls) == 2, "失败后应重试一次"
    state = sched._JOB_STATE["unit_fail"]
    assert state["status"] == "failed"
    assert "boom" in state["lastError"]


def test_run_job_timeout_returns_without_blocking(monkeypatch) -> None:
    monkeypatch.setitem(sched._JOB_TIMEOUTS, "unit_timeout", 0)
    started = time.monotonic()
    sched.run_job("unit_timeout", lambda: time.sleep(0.5), retries=3)
    elapsed = time.monotonic() - started

    assert elapsed < 0.4, "超时必须立刻返回，不能等业务函数跑完"
    state = sched._JOB_STATE["unit_timeout"]
    assert state["status"] == "timeout"
    assert "超时" in state["lastError"]
