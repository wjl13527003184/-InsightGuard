"""Cookie 库测试（v1.32）。

- 解析 / 掩码 / 过期时间：纯逻辑，不联网不依赖数据库；
- 接口 CRUD：走 TestClient，写入的临时 Cookie 在 finally 中删除（不留测试数据）。
"""

from __future__ import annotations

from datetime import datetime

from app.services import cookie_store_service as store
from tests.conftest import auth

API = "/api/v1"


# ---------------------------------------------------------------- 解析


def test_parse_header_string() -> None:
    items = store.parse_cookie_text("BDUSS=abc; PSTM=123456; BAIDUID=xyz")
    assert [item["name"] for item in items] == ["BDUSS", "PSTM", "BAIDUID"]
    assert items[0]["value"] == "abc"
    assert items[0]["path"] == "/"


def test_parse_multiline_and_value_with_equals() -> None:
    """值里含 `=` 很常见（BDUSS 就是），只能按第一个等号切。"""
    items = store.parse_cookie_text("SUB=abc==\nSUBP=def=")
    assert items[0]["name"] == "SUB"
    assert items[0]["value"] == "abc=="
    assert items[1]["value"] == "def="


def test_parse_chrome_json_export() -> None:
    text = (
        '[{"name":"SESSDATA","value":"v1","domain":".bilibili.com","path":"/",'
        '"expirationDate":1893456000}]'
    )
    items = store.parse_cookie_text(text)
    assert len(items) == 1
    assert items[0]["name"] == "SESSDATA"
    assert items[0]["domain"] == ".bilibili.com"
    assert isinstance(items[0]["expiresAt"], datetime)


def test_parse_attributes_attach_to_previous_cookie() -> None:
    """标准格式里的 Domain/Path/Expires 不能当成三条新 Cookie。"""
    text = (
        "BDUSS=abc; Domain=.baidu.com; Path=/; "
        "Expires=Wed, 09 Jun 2027 10:18:14 GMT; Secure"
    )
    items = store.parse_cookie_text(text)
    assert len(items) == 1
    assert items[0]["domain"] == ".baidu.com"
    assert items[0]["expiresAt"] is not None
    assert items[0]["expiresAt"].year == 2027


def test_parse_empty_input() -> None:
    assert store.parse_cookie_text("") == []
    assert store.parse_cookie_text("   \n  ") == []


def test_mask_value_hides_secrets() -> None:
    assert store.mask_value("") == ""
    assert store.mask_value("short") == "****"
    masked = store.mask_value("0123456789abcdef")
    assert masked == "01****ef"
    assert "0123456789abcdef" not in masked


def test_parse_expires_formats() -> None:
    assert store._parse_expires(1893456000).year == 2030
    assert store._parse_expires(1893456000000).year == 2030  # 毫秒时间戳
    assert store._parse_expires("2026-12-31 23:59:59").year == 2026
    assert store._parse_expires("") is None
    assert store._parse_expires("not-a-date") is None


def test_expiry_status_buckets() -> None:
    from datetime import timedelta

    from app.core.timeutil import now

    assert store._status_of(None) == "session"
    assert store._status_of(now() - timedelta(days=1)) == "expired"
    assert store._status_of(now() + timedelta(days=1)) == "soon"
    assert store._status_of(now() + timedelta(days=30)) == "ok"


# ---------------------------------------------------------------- 接口


def test_cookie_crud_hides_value_and_cleans_up(client, admin_token) -> None:
    headers = auth(admin_token)
    name = "__pytest_tmp_cookie"
    secret = "secret-value-123456"

    created = client.post(
        f"{API}/collect/cookies",
        headers=headers,
        json={
            "platformCode": "baidu",
            "name": name,
            "value": secret,
            "domain": ".baidu.com",
            "path": "/",
        },
    ).json()["data"]
    try:
        # 接口只回掩码，绝不回明文（NFR-008）
        assert "****" in created["value"]
        assert secret not in str(created)
        assert created["valueLength"] == len(secret)

        # 编辑时值留空 = 不修改（前端不回显真值，避免误覆盖成掩码）
        updated = client.put(
            f"{API}/collect/cookies/{created['id']}",
            headers=headers,
            json={"platformCode": "baidu", "name": name, "value": "", "domain": ".baidu.com"},
        ).json()["data"]
        assert updated["valueLength"] == len(secret)

        listing = client.get(
            f"{API}/collect/cookies", headers=headers, params={"platform": "baidu"}
        ).json()["data"]
        row = next(item for item in listing["items"] if item["name"] == name)
        assert "****" in row["value"]
        assert secret not in str(listing)
    finally:
        client.delete(f"{API}/collect/cookies/{created['id']}", headers=headers)

    after = client.get(
        f"{API}/collect/cookies", headers=headers, params={"platform": "baidu"}
    ).json()["data"]
    assert all(item["name"] != name for item in after["items"])


def test_cookie_export_masks_by_default(client, admin_token) -> None:
    """导出默认掩码。

    用例自建一条 Cookie 并在 finally 清理：此前直接断言"导出里必然有 ****"，
    隐含依赖业务库里已存在 baidu Cookie，换到独立测试库即失败（TEST-001）。
    """
    headers = auth(admin_token)
    created = client.post(
        f"{API}/collect/cookies",
        headers=headers,
        json={"platformCode": "baidu", "name": "__pytest_export", "value": "secret-export-1"},
    ).json()["data"]
    try:
        body = client.get(
            f"{API}/collect/cookies/export", headers=headers, params={"platform": "baidu"}
        ).json()["data"]
        assert "****" in body["content"]
        assert body["includeValues"] is False
        assert "secret-export-1" not in body["content"]
    finally:
        client.delete(f"{API}/collect/cookies/{created['id']}", headers=headers)


def test_cookie_import_rejects_unparsable_text(client, admin_token) -> None:
    response = client.post(
        f"{API}/collect/cookies/import",
        headers=auth(admin_token),
        json={"platformCode": "baidu", "text": "这不是 cookie", "mode": "merge"},
    )
    assert response.status_code == 400
