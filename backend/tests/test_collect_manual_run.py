"""手动触发采集必须回写 last_run_at / last_status。

回归：接口曾直接调用 submit_adapter_fetch，绕过 run_adapter_task，
导致「立即采集」完成后「上次运行」仍停留在旧值。
"""

from __future__ import annotations

from types import SimpleNamespace

from app.api.v1 import collect
from app.services import collect_service


def test_manual_run_uses_state_writing_entry(monkeypatch):
    called: dict[str, str] = {}

    def fake_run(code: str) -> dict:
        called["code"] = code
        return {"code": code, "started": True, "fetched": 3, "ingested": 1}

    monkeypatch.setattr(collect_service, "run_adapter_task", fake_run)
    monkeypatch.setattr(collect.audit, "record", lambda *_args, **_kwargs: None)

    request = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={},
        state=SimpleNamespace(trace_id="test-trace"),
    )
    user = SimpleNamespace(id=1, username="admin")

    payload = collect.run_adapter("baidu_news", request, user, db=None)

    assert called["code"] == "baidu_news"
    assert payload["data"]["started"] is True
    assert payload["data"]["ingested"] == 1
