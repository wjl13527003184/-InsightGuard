"""采集安全加固单测（v1.21）：频控、配额、风控熔断、冷却、搜索词计划。

全部为纯逻辑 / 假会话测试：不联网、不依赖数据库、不产生真实等待。
"""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import settings
from app.services.adapters import query_planner
from app.services.adapters.base import BaseAdapter
from app.services.adapters.metrics import RunMetrics
from app.services.adapters.rate_limit import (
    BLOCKED,
    FATAL,
    OK,
    RETRY,
    Cooldown,
    GateBusy,
    GlobalGate,
    Quota,
    TokenBucket,
    classify_response,
    max_attempts,
    retry_delay,
)

# ---------------------------------------------------------------- 测试替身


class FakeResponse:
    def __init__(self, status_code: int = 200, text: str = "", headers: dict[str, str] | None = None) -> None:
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}
        self.encoding: str | None = None


class FakeSession:
    """按顺序消费预置响应；记录每次调用，便于断言「熔断后不再发请求」。"""

    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.headers: dict[str, str] = {}
        self.cookies = _FakeCookies()

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append((method, url, kwargs))
        if not self.responses:
            raise AssertionError("没有更多预置响应，说明发出了预期之外的请求")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _FakeCookies:
    def get(self, _name: str) -> None:
        return None


class _FakeAdapter(BaseAdapter):
    code = "fake"
    name = "测试适配器"

    def fetch(self, params: dict[str, Any] | None = None) -> list:  # pragma: no cover - 仅满足协议
        return []


def _make_adapter(responses: list[Any]) -> _FakeAdapter:
    adapter = _FakeAdapter()
    adapter.session = FakeSession(responses)  # type: ignore[assignment]
    # 令牌桶注入零等待：单测不应该真的 sleep
    adapter.bucket = TokenBucket(interval=0.0, jitter=0.0, clock=lambda: 0.0, sleep=lambda _s: None)
    return adapter


# ---------------------------------------------------------------- 频控与配额


def test_token_bucket_waits_between_requests() -> None:
    now = {"value": 0.0}
    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)
        now["value"] += seconds

    bucket = TokenBucket(interval=3.0, jitter=0.0, clock=lambda: now["value"], sleep=fake_sleep)
    bucket.acquire()
    bucket.acquire()
    assert slept and slept[0] >= 3.0


def test_token_bucket_jitter_adds_wait_only() -> None:
    now = {"value": 0.0}
    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)
        now["value"] += seconds

    bucket = TokenBucket(interval=2.0, jitter=1.0, clock=lambda: now["value"], sleep=fake_sleep)
    bucket.acquire()
    bucket.acquire()
    # 第一次抖动 + 第二次固定间隔（抖动只加不减）
    assert sum(slept) >= 2.0


def test_quota_stops_at_limit() -> None:
    quota = Quota(limit=2)
    assert quota.consume() is True
    assert quota.consume() is True
    assert quota.consume() is False
    assert quota.exhausted is True


def test_quota_unlimited_when_negative() -> None:
    quota = Quota(limit=-1)
    for _ in range(50):
        assert quota.consume() is True
    assert quota.exhausted is False


def test_cooldown_trip_and_expire() -> None:
    now = {"value": 100.0}
    cooldown = Cooldown(minutes=1, clock=lambda: now["value"])
    assert cooldown.active() is False
    cooldown.trip("命中验证码")
    assert cooldown.active() is True
    assert 0 < cooldown.remaining_seconds() <= 60
    now["value"] += 61
    assert cooldown.active() is False


def test_global_gate_is_serial() -> None:
    gate = GlobalGate(wait_seconds=0)
    with gate.slot():
        with pytest.raises(GateBusy):
            with gate.slot():
                pass  # pragma: no cover - 不应进入


# ---------------------------------------------------------------- 响应分类


def test_classify_blocked_by_captcha_page() -> None:
    assert classify_response(200, body="请输入验证码后继续访问") == BLOCKED
    assert classify_response(200, body="百度安全验证") == BLOCKED


def test_classify_login_redirect_is_blocked() -> None:
    assert classify_response(302, location="https://passport.weibo.com/sso/signin") == BLOCKED


def test_classify_retry_and_fatal() -> None:
    assert classify_response(429) == RETRY
    assert classify_response(503) == RETRY
    assert classify_response(404) == FATAL
    assert classify_response(200, body="正常内容") == OK
    assert max_attempts(429) == 1
    assert retry_delay(1) <= retry_delay(2) <= retry_delay(3)


def test_classify_block_status_is_blocked_not_fatal() -> None:
    """站点级拒绝码（贴吧 403）默认是 fatal，适配器声明后应升级为 blocked（v1.29）。"""
    assert classify_response(403) == FATAL
    assert classify_response(403, block_status=frozenset({403})) == BLOCKED
    # 声明只对声明的状态码生效，不能波及其它 4xx
    assert classify_response(404, block_status=frozenset({403})) == FATAL


# ---------------------------------------------------------------- 适配器安全通道


def test_fetch_html_marks_blocked_and_stops_further_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = _make_adapter([FakeResponse(200, "<html>请输入验证码</html>")])

    assert adapter.fetch_html("https://example.com/s") is None
    assert adapter.metrics.blocked == 1
    assert adapter.cooldown.active() is True
    assert adapter.can_continue() is False
    calls_after_block = len(adapter.session.calls)

    # 熔断后即使再调用也不应该发请求
    assert adapter.fetch_html("https://example.com/s") is None
    assert len(adapter.session.calls) == calls_after_block


def test_start_run_skips_while_cooldown_active() -> None:
    adapter = _make_adapter([])
    adapter.cooldown.trip("上一轮命中风控")
    assert adapter.start_run({}) is False
    assert adapter.metrics.requests == 0


def test_fetch_html_returns_content_and_counts_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = _make_adapter([FakeResponse(200, "<html>正常结果</html>")])

    html = adapter.fetch_html("https://example.com/s")
    assert html == "<html>正常结果</html>"
    assert adapter.metrics.requests == 1
    assert adapter.metrics.blocked == 0


def test_fetch_html_respects_request_quota(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    monkeypatch.setattr(settings, "COLLECT_MAX_REQUESTS_PER_RUN", 1, raising=False)
    adapter = _make_adapter([FakeResponse(200, "ok-1"), FakeResponse(200, "ok-2")])
    adapter.quota = Quota(limit=1)

    assert adapter.fetch_html("https://example.com/1") == "ok-1"
    # 配额耗尽：第二次请求直接返回 None，不发出网络调用
    assert adapter.fetch_html("https://example.com/2") is None
    assert len(adapter.session.calls) == 1


def test_fetch_html_validator_can_request_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = _make_adapter([
        FakeResponse(200, "<html>壳页</html>"),
        FakeResponse(200, "<html><h3>结果</h3></html>"),
    ])

    def validator(html: str, _resp: FakeResponse) -> str | None:
        return "retry" if "<h3" not in html else None

    html = adapter.fetch_html("https://example.com/s", attempts=2, validator=validator)
    assert html is not None and "<h3>" in html
    assert adapter.metrics.requests == 2
    assert adapter.metrics.retries == 1


def test_request_count_includes_failed_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    """超时/连接失败同样是已发出的请求，指标不能出现「requests=0 但 retries=1」。"""
    import requests

    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = _make_adapter([requests.Timeout("read timed out")])

    assert adapter.fetch_html("https://example.com/s", attempts=1) is None
    assert adapter.metrics.requests == 1
    assert adapter.metrics.blocked == 0


def test_request_interval_defaults_to_settings() -> None:
    adapter = _make_adapter([])
    assert adapter.request_interval() == float(settings.COLLECT_REQUEST_INTERVAL_SECONDS)
    assert adapter.request_jitter() == float(settings.COLLECT_REQUEST_JITTER_SECONDS)


# ---------------------------------------------------------------- 运行指标


def test_run_metrics_snapshot_is_camel_case() -> None:
    metrics = RunMetrics(adapter="fake")
    metrics.requests = 3
    metrics.skipped_no_time = 2
    snapshot = metrics.as_dict()
    assert snapshot["adapter"] == "fake"
    assert snapshot["requests"] == 3
    assert snapshot["skippedNoTime"] == 2
    assert isinstance(snapshot["durationMs"], int)


def test_run_metrics_reset_clears_counters() -> None:
    metrics = RunMetrics(adapter="fake")
    metrics.requests = 5
    metrics.blocked = 1
    metrics.reset("fake")
    assert metrics.requests == 0
    assert metrics.blocked == 0


# ---------------------------------------------------------------- 搜索词计划


def test_plan_queries_disabled_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", False, raising=False)
    assert query_planner.plan_queries("广东白云学院") == []


def test_plan_queries_combines_subject_and_negative_words(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", True, raising=False)
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_TTL_SECONDS", 0, raising=False)
    monkeypatch.setattr(
        query_planner,
        "_load_candidates",
        lambda keyword: ([keyword, "白云学院"], ["投诉", "乱收费", "退费"]),
    )
    planned = query_planner.plan_queries("广东白云学院", limit=6)
    assert planned[0] == "广东白云学院"
    assert "广东白云学院 投诉" in planned
    assert "白云学院 乱收费" in planned
    assert len(planned) <= 6


def test_plan_queries_without_negative_words_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", True, raising=False)
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_TTL_SECONDS", 0, raising=False)
    monkeypatch.setattr(query_planner, "_load_candidates", lambda keyword: ([keyword], []))
    # 只剩主体词时返回空列表，交给调用方回落到 COLLECT_PROBE_WORDS
    assert query_planner.plan_queries("广东白云学院") == []


def test_base_adapter_probe_queries_falls_back_to_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_PROBE_WORDS", "投诉,乱收费", raising=False)
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", False, raising=False)
    adapter = _make_adapter([])
    queries = adapter.probe_queries({"keyword": "广东白云学院"})
    assert queries[0] == "广东白云学院"
    assert "广东白云学院 投诉" in queries
