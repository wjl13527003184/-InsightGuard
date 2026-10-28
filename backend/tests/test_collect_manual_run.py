"""手动触发采集：必须异步投递，且仍走带状态回写的 run_adapter_task。

回归 1（历史）：接口曾直接调用 `submit_adapter_fetch`，绕过 `run_adapter_task`，
导致「立即采集」完成后「上次运行」仍停留在旧值。

回归 2（v1.33）：接口曾在请求内同步跑完「抓取 + 补全 + LLM + 入库」，
单次请求数十秒不返回，反代超时后前端误报失败而后台仍在写库。
现在只登记任务并投递采集线程池，前端轮询 `GET /collect/tasks/{id}`。
"""

from __future__ import annotations

from types import SimpleNamespace

from app.api.v1 import collect
from app.services import collect_service


class _FakeDb:
    """`create_adapter_run_task` 只用到 add / flush / commit。"""

    def __init__(self) -> None:
        self.added: list = []

    def add(self, row) -> None:
        self.added.append(row)
        row.id = len(self.added)

    def flush(self) -> None:
        for index, row in enumerate(self.added, start=1):
            if getattr(row, "id", None) is None:
                row.id = index

    def commit(self) -> None:
        return None


def _fake_request() -> SimpleNamespace:
    return SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={},
        state=SimpleNamespace(trace_id="test-trace"),
    )


def test_manual_run_enqueues_async_task(monkeypatch):
    submitted: dict[str, object] = {}

    monkeypatch.setattr(collect_service, "_ADAPTERS", {"baidu_news": object()})
    monkeypatch.setattr(
        collect_service,
        "get_adapter_row",
        lambda _db, code: SimpleNamespace(code=code, last_status="success", last_run_at=None),
    )
    monkeypatch.setattr(collect.audit, "record", lambda *_args, **_kwargs: None)

    from app.tasks import executor as executor_module

    def fake_submit(fn, *args, **kwargs):
        submitted["fn"] = fn
        submitted["args"] = args
        submitted["kwargs"] = kwargs

    monkeypatch.setattr(executor_module, "submit_collect", fake_submit)

    user = SimpleNamespace(id=7, username="admin")
    payload = collect.run_adapter("baidu_news", _fake_request(), user, _FakeDb())

    data = payload["data"]
    assert data["started"] is True
    assert data["async"] is True
    assert data["status"] == "queued"
    assert data["taskId"] == 1

    # 投递的必须是 run_adapter_task（而非直接 submit_adapter_fetch），否则 last_run_at 不回写
    assert submitted["fn"] is collect_service.run_adapter_task
    assert submitted["args"] == ("baidu_news",)
    assert submitted["kwargs"] == {"task_id": 1}


def test_manual_run_rejects_unregistered_adapter(monkeypatch):
    monkeypatch.setattr(collect_service, "_ADAPTERS", {})
    monkeypatch.setattr(collect.audit, "record", lambda *_args, **_kwargs: None)

    user = SimpleNamespace(id=7, username="admin")
    payload = collect.run_adapter("xhs_adapter", _fake_request(), user, _FakeDb())

    assert payload["data"]["started"] is False
    assert "尚未实现" in payload["data"]["message"]


def test_manual_run_skips_when_previous_run_still_running(monkeypatch):
    from app.core.timeutil import now

    monkeypatch.setattr(collect_service, "_ADAPTERS", {"weibo": object()})
    monkeypatch.setattr(
        collect_service,
        "get_adapter_row",
        lambda _db, code: SimpleNamespace(code=code, last_status="running", last_run_at=now()),
    )
    monkeypatch.setattr(collect.audit, "record", lambda *_args, **_kwargs: None)

    user = SimpleNamespace(id=7, username="admin")
    payload = collect.run_adapter("weibo", _fake_request(), user, _FakeDb())

    assert payload["data"]["started"] is False
    assert "尚未结束" in payload["data"]["message"]


def test_finalize_does_not_override_partial(monkeypatch):
    """收尾只补 finished_at：入库阶段写的 partial 不能被改回 success。"""
    from contextlib import contextmanager

    class _Row:
        def __init__(self) -> None:
            self.status = "partial"
            self.finished_at = None

    row = _Row()

    class _Db:
        def get(self, _model, _task_id):
            return row

        def commit(self) -> None:
            return None

    @contextmanager
    def _scope():
        yield _Db()

    monkeypatch.setattr(collect_service, "session_scope", _scope)
    collect_service._finalize_run_task(1)

    assert row.status == "partial"
    assert row.finished_at is not None
