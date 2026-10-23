"""登录图形验证码用例（FR-001 / v1.20 增量）。

覆盖：服务端生成、图片不泄露答案、有效期、一次性消费、错误次数上限、
缺失/错误/过期阻止登录、IP 与账号双维度频率限制。
"""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.services import captcha_service

API = "/api/v1"


@pytest.fixture()
def captcha_on():
    """显式开启验证码；conftest 的 session 级 autouse fixture 默认关闭它。"""
    previous = settings.CAPTCHA_ENABLED
    settings.CAPTCHA_ENABLED = True
    captcha_service.reset()
    try:
        yield
    finally:
        settings.CAPTCHA_ENABLED = previous
        captcha_service.reset()


def _issue(client, username: str | None = "admin") -> dict:
    response = client.get(f"{API}/auth/captcha", params={"username": username} if username else None)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["enabled"] is True
    assert data["captchaId"]
    assert data["image"].startswith("data:image/png;base64,")
    assert data["expiresIn"] >= 30
    return data


def _login(client, captcha_id: str, captcha_code: str) -> dict:
    response = client.post(
        f"{API}/auth/login",
        json={
            "username": "admin",
            "password": settings.DEMO_SEED_PASSWORD,
            "captchaId": captcha_id,
            "captchaCode": captcha_code,
        },
    )
    return {"status": response.status_code, "body": response.json()}


def test_captcha_response_has_no_plain_answer(client, captcha_on):
    """接口只回图片与 id，答案只存在服务端。"""
    data = _issue(client)
    assert "code" not in data
    assert "captchaCode" not in data
    assert captcha_service.peek_code(data["captchaId"])
    assert len(captcha_service.peek_code(data["captchaId"]) or "") == settings.CAPTCHA_LENGTH


def test_login_without_captcha_is_blocked(client, captcha_on):
    """EDGE-034：缺失验证码时阻止登录并给出明确提示。"""
    body = _login(client, "", "")
    assert body["status"] == 400
    assert body["body"]["code"] == 40004
    assert "验证码" in body["body"]["message"]


def test_login_with_valid_captcha_succeeds(client, captcha_on):
    """大小写不敏感，验证码通过后正常签发令牌。"""
    data = _issue(client)
    code = captcha_service.peek_code(data["captchaId"]) or ""
    result = _login(client, data["captchaId"], code.lower())
    assert result["status"] == 200, result
    assert result["body"]["data"]["accessToken"]


def test_captcha_is_one_time(client, captcha_on):
    """EDGE-035：同一 captchaId 校验通过后立即作废，重放被拒。"""
    data = _issue(client)
    code = captcha_service.peek_code(data["captchaId"]) or ""
    assert _login(client, data["captchaId"], code)["status"] == 200
    replay = _login(client, data["captchaId"], code)
    assert replay["status"] == 400
    assert replay["body"]["code"] == 40005


def test_captcha_expired_is_blocked(client, captcha_on):
    """EDGE-036：过期验证码阻止登录。"""
    data = _issue(client)
    code = captcha_service.peek_code(data["captchaId"]) or ""
    assert captcha_service.expire(data["captchaId"]) is True
    result = _login(client, data["captchaId"], code)
    assert result["status"] == 400
    assert result["body"]["code"] == 40006


def test_captcha_wrong_code_capped(client, captcha_on):
    """错误次数达到上限后作废，需重新获取，避免在线枚举。"""
    data = _issue(client)
    for _ in range(settings.CAPTCHA_MAX_VERIFY_ATTEMPTS):
        result = _login(client, data["captchaId"], "0000")
        assert result["status"] == 400
        assert result["body"]["code"] == 40005
    assert captcha_service.peek_code(data["captchaId"]) is None


def test_captcha_rate_limit_by_ip(client, captcha_on, monkeypatch):
    """同一 IP 短时间内高频获取验证码返回 429。"""
    monkeypatch.setattr(settings, "CAPTCHA_IP_LIMIT_PER_MINUTE", 2)
    monkeypatch.setattr(settings, "CAPTCHA_ACCOUNT_LIMIT_PER_MINUTE", 99)
    _issue(client)
    _issue(client)
    response = client.get(f"{API}/auth/captcha")
    assert response.status_code == 429
    assert response.json()["code"] == 42901


def test_captcha_rate_limit_by_account(client, captcha_on, monkeypatch):
    """同一账号短时间内高频获取验证码返回 429（换 IP 也受限）。"""
    monkeypatch.setattr(settings, "CAPTCHA_IP_LIMIT_PER_MINUTE", 99)
    monkeypatch.setattr(settings, "CAPTCHA_ACCOUNT_LIMIT_PER_MINUTE", 1)
    _issue(client, "admin")
    response = client.get(f"{API}/auth/captcha", params={"username": "admin"})
    assert response.status_code == 429
    assert response.json()["code"] == 42901


def test_captcha_disabled_returns_flag(client):
    """应急停用时接口返回 enabled=false，前端据此隐藏输入项。"""
    response = client.get(f"{API}/auth/captcha")
    assert response.status_code == 200
    assert response.json()["data"]["enabled"] is False
