"""采集凭据健康探测单测（v1.31）。

全部为假会话测试：不联网、不依赖数据库、不产生真实等待。
"""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import settings
from app.services import cookie_health_service as health
from app.services import cookie_store_service

_ENV_ATTR = {"baidu": "BAIDU_COOKIE", "weibo": "WEIBO_COOKIE", "bilibili": "BILIBILI_COOKIE"}


@pytest.fixture(autouse=True)
def _cookie_source_from_settings(monkeypatch: pytest.MonkeyPatch):
    """凭据健康单测只验证探针判定：Cookie 一律取 settings，不查库（库状态不可控）。"""
    monkeypatch.setattr(
        cookie_store_service,
        "cookie_header",
        lambda platform: str(getattr(settings, _ENV_ATTR[platform], "") or "").strip(),
    )


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        text: str = "",
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}
        self._payload = payload

    def json(self) -> dict[str, Any]:
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class FakeHttp:
    """只实现 get：记录调用参数，按预置返回。"""

    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def _probe(code: str, response: Any) -> dict[str, Any]:
    return health.probe_platform(code, http=FakeHttp(response))


def test_unconfigured_cookie_reports_unconfigured_without_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "BAIDU_COOKIE", "", raising=False)
    http = FakeHttp(FakeResponse())
    result = health.probe_platform("baidu", http=http)
    assert result["status"] == health.STATUS_UNCONFIGURED
    assert result["configured"] is False
    assert http.calls == []


def test_baidu_redirect_to_login_is_expired(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "BAIDU_COOKIE", "BDUSS=x", raising=False)
    result = _probe("baidu", FakeResponse(302, headers={"Location": "https://passport.baidu.com/v2/?login"}))
    assert result["status"] == health.STATUS_EXPIRED


def test_baidu_security_page_is_risk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "BAIDU_COOKIE", "BDUSS=x", raising=False)
    result = _probe("baidu", FakeResponse(200, text="<html>百度安全验证</html>"))
    assert result["status"] == health.STATUS_RISK


def test_baidu_normal_page_is_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "BAIDU_COOKIE", "BDUSS=x", raising=False)
    result = _probe("baidu", FakeResponse(200, text="<html>" + "结果" * 20_000 + "</html>"))
    assert result["status"] == health.STATUS_VALID
    assert result["latencyMs"] >= 0


def test_weibo_432_is_expired(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "WEIBO_COOKIE", "SUB=x", raising=False)
    assert _probe("weibo", FakeResponse(432))["status"] == health.STATUS_EXPIRED


def test_weibo_cards_are_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "WEIBO_COOKIE", "SUB=x", raising=False)
    result = _probe("weibo", FakeResponse(200, text='<div class="card-wrap">ok</div>'))
    assert result["status"] == health.STATUS_VALID


def test_bilibili_islogin_true_is_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "BILIBILI_COOKIE", "SESSDATA=x", raising=False)
    result = _probe("bilibili", FakeResponse(200, payload={"code": 0, "data": {"isLogin": True}}))
    assert result["status"] == health.STATUS_VALID


def test_bilibili_not_logged_in_is_expired(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "BILIBILI_COOKIE", "SESSDATA=x", raising=False)
    result = _probe("bilibili", FakeResponse(200, payload={"code": -101, "data": {}}))
    assert result["status"] == health.STATUS_EXPIRED


def test_probe_exception_degrades_to_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """探测异常不能让采集管理页 500：一律降级为 unknown 并带原因。"""
    monkeypatch.setattr(settings, "BAIDU_COOKIE", "BDUSS=x", raising=False)
    result = _probe("baidu", RuntimeError("boom"))
    assert result["status"] == health.STATUS_UNKNOWN
    assert "RuntimeError" in result["message"]


def test_probe_result_never_leaks_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    """接口与日志只允许出现结论，凭据值绝不能出现在结果里（NFR-008）。"""
    monkeypatch.setattr(settings, "BAIDU_COOKIE", "BDUSS=super-secret-value", raising=False)
    result = _probe("baidu", FakeResponse(200, text="<html>百度安全验证</html>"))
    assert "super-secret-value" not in str(result)


def test_unknown_platform_raises() -> None:
    with pytest.raises(KeyError):
        health.probe_platform("douyin", http=FakeHttp(FakeResponse()))
