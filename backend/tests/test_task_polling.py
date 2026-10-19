"""异步任务轮询辅助函数的单元测试（不依赖数据库，可在无 MySQL 环境执行）。

对应 ERR-003：端到端用例原先用「固定次数 × 0.5s」轮询，CPU 密集任务在线程池排队时
窗口被耗尽导致 flaky；此处锁定 `wait_for_task` 的截止时间语义。
"""

from __future__ import annotations

from tests.conftest import wait_for_task


class _FakeResponse:
    status_code = 200
    text = ""

    def __init__(self, status: str) -> None:
        self._status = status

    def json(self) -> dict:
        return {"data": {"status": self._status, "errorMsg": ""}}


class _FakeClient:
    """按给定状态序列依次返回，序列耗尽后保持最后一个状态。"""

    def __init__(self, statuses: list[str]) -> None:
        self._statuses = statuses
        self.calls = 0

    def get(self, url: str, headers: dict[str, str] | None = None) -> _FakeResponse:
        index = min(self.calls, len(self._statuses) - 1)
        self.calls += 1
        return _FakeResponse(self._statuses[index])


def test_wait_for_task_returns_on_success():
    client = _FakeClient(["success"])
    task = wait_for_task(client, "/api/v1/fake/tasks/1", {}, timeout=5)
    assert task["status"] == "success"
    assert client.calls == 1


def test_wait_for_task_returns_on_failed():
    client = _FakeClient(["queued", "running", "failed"])
    task = wait_for_task(client, "/api/v1/fake/tasks/2", {}, timeout=5)
    assert task["status"] == "failed"
    assert client.calls == 3


def test_wait_for_task_returns_last_snapshot_on_timeout():
    client = _FakeClient(["running"])
    task = wait_for_task(client, "/api/v1/fake/tasks/3", {}, timeout=0)
    # 超时不抛异常，交由调用方断言，便于失败信息里带上任务快照
    assert task["status"] == "running"
    assert client.calls == 1
