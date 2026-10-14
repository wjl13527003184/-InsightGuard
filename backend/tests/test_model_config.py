"""模型配置接口测试（FR-052 / NFR-008 / EDGE-007）。

前置条件：已执行 `python scripts/init_db.py` 完成建库与种子数据。
运行：`pytest -q`
"""

from __future__ import annotations

import itertools
import time

from tests.conftest import auth

API = "/api/v1"
#: 每次运行生成唯一后缀，避免与历史数据或并发运行互相干扰
SUFFIX = str(time.time_ns())[-9:]
_COUNTER = itertools.count()


def _name(prefix: str) -> str:
    """同名会被唯一性校验拦截，故每次调用都带自增序号。"""
    return f"{prefix}-{SUFFIX}-{next(_COUNTER)}"


def _create(client, headers: dict[str, str], **overrides) -> dict:
    payload: dict = {
        "name": _name("单测模型"),
        "modelType": "deepseek",
        "apiBase": "https://api.deepseek.com",
        "apiKey": "unit-test-key-ABCD1234",
        "temperature": 0.3,
        "maxTokens": 1024,
        "topP": 0.9,
        "timeoutSeconds": 20,
        "isEnabled": True,
        "remark": "单测创建",
    }
    payload.update(overrides)
    response = client.post(f"{API}/system/models", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _drop(client, headers: dict[str, str], *rows: dict) -> None:
    for row in rows:
        client.delete(f"{API}/system/models/{row['id']}", headers=headers)


def test_viewer_forbidden_on_models(client, viewer_token):
    """AC-006：只读访客访问模型配置一律 403。"""
    headers = auth(viewer_token)
    assert client.get(f"{API}/system/models", headers=headers).status_code == 403
    assert client.get(f"{API}/system/models/types", headers=headers).status_code == 403
    assert client.post(f"{API}/system/models", headers=headers, json={"name": "x"}).status_code == 403


def test_model_types_dictionary(client, admin_token):
    """模型类型字典供前端下拉与 API 地址联动。"""
    response = client.get(f"{API}/system/models/types", headers=auth(admin_token))
    assert response.status_code == 200
    items = response.json()["data"]
    assert {"deepseek", "openai", "qwen", "ollama", "custom"} <= {item["value"] for item in items}
    assert all("defaultApiBase" in item and "label" in item for item in items)


def test_api_key_masked_and_kept_on_update(client, admin_token):
    """NFR-008：密钥不出明文；回填掩码不覆盖真实密钥。"""
    headers = auth(admin_token)
    created = _create(client, headers)
    try:
        assert created["hasApiKey"] is True
        assert created["apiKey"] and "*" in created["apiKey"]
        assert "ABCD1234" not in created["apiKey"]

        kept = client.put(
            f"{API}/system/models/{created['id']}", headers=headers,
            json={"apiKey": created["apiKey"], "remark": "仅改备注", "version": created["version"]},
        ).json()["data"]
        assert kept["apiKey"] == created["apiKey"], "掩码值回填不应改动密钥"
        assert kept["remark"] == "仅改备注"

        rotated = client.put(
            f"{API}/system/models/{created['id']}", headers=headers,
            json={"apiKey": "another-unit-key-WXYZ9876", "version": kept["version"]},
        ).json()["data"]
        assert rotated["apiKey"] != kept["apiKey"], "换新密钥后掩码应变化"
        assert "WXYZ9876" not in rotated["apiKey"]
    finally:
        _drop(client, headers, created)


def test_model_crud_and_default_invariant(client, admin_token):
    """增删改查 + 「当前使用」互斥：禁用当前项后自动让位给其它启用项。"""
    headers = auth(admin_token)
    first = _create(client, headers, isEnabled=True, isDefault=True)
    second = _create(client, headers)
    try:
        assert first["isDefault"] is True

        rows = client.get(f"{API}/system/models", headers=headers).json()["data"]
        by_id = {row["id"]: row for row in rows}
        assert by_id[second["id"]]["isDefault"] is False, "新建启用项不应抢走当前使用"
        assert sum(1 for row in rows if row["isDefault"]) == 1

        switched = client.put(f"{API}/system/models/{second['id']}/default", headers=headers).json()["data"]
        assert switched["isDefault"] is True
        rows = client.get(f"{API}/system/models", headers=headers).json()["data"]
        defaults = [row for row in rows if row["isDefault"]]
        assert len(defaults) == 1 and defaults[0]["id"] == second["id"]

        # 禁用「当前使用」：标记必须让位，不能停留在禁用项上
        disabled = client.put(
            f"{API}/system/models/{second['id']}/status", headers=headers, json={"isEnabled": False}
        ).json()["data"]
        assert disabled["isEnabled"] is False and disabled["isDefault"] is False
        rows = client.get(f"{API}/system/models", headers=headers).json()["data"]
        defaults = [row for row in rows if row["isDefault"]]
        assert len(defaults) == 1
        assert defaults[0]["isEnabled"] is True and defaults[0]["id"] != second["id"]
    finally:
        _drop(client, headers, first, second)

    rows = client.get(f"{API}/system/models", headers=headers).json()["data"]
    assert {row["id"] for row in rows}.isdisjoint({first["id"], second["id"]}), "删除后不应再出现在列表"


def test_model_name_duplicate_conflicts(client, admin_token):
    """同名模型不允许重复登记。"""
    headers = auth(admin_token)
    created = _create(client, headers)
    try:
        dup = client.post(
            f"{API}/system/models", headers=headers,
            json={"name": created["name"], "modelType": "openai"},
        )
        assert dup.status_code == 409
        assert dup.json()["code"] == 40904
    finally:
        _drop(client, headers, created)


def test_model_version_conflict(client, admin_token):
    """EDGE-007：乐观锁拦截并发覆盖。"""
    headers = auth(admin_token)
    created = _create(client, headers)
    try:
        fresh = client.put(
            f"{API}/system/models/{created['id']}", headers=headers,
            json={"remark": "第一次修改", "version": created["version"]},
        ).json()["data"]
        assert fresh["version"] == created["version"] + 1

        stale = client.put(
            f"{API}/system/models/{created['id']}", headers=headers,
            json={"remark": "携带过期版本", "version": created["version"]},
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == 40902
    finally:
        _drop(client, headers, created)


def test_model_invalid_inputs_rejected(client, admin_token):
    """参数越界 / 地址非法 / 类型非法 / 未启用设为当前使用。"""
    headers = auth(admin_token)

    too_hot = client.post(
        f"{API}/system/models", headers=headers,
        json={"name": _name("温度越界"), "modelType": "custom", "temperature": 2.5},
    )
    assert too_hot.status_code == 400 and too_hot.json()["code"] == 40001

    missing_name = client.post(f"{API}/system/models", headers=headers, json={"modelType": "custom"})
    assert missing_name.status_code == 400

    bad_base = client.post(
        f"{API}/system/models", headers=headers,
        json={"name": _name("地址非法"), "modelType": "custom", "apiBase": "ftp://example.com"},
    )
    assert bad_base.status_code == 400 and bad_base.json()["code"] == 40001

    bad_type = client.post(
        f"{API}/system/models", headers=headers,
        json={"name": _name("类型非法"), "modelType": "not-a-type"},
    )
    assert bad_type.status_code == 400

    disabled = _create(client, headers, isEnabled=False)
    try:
        as_default = client.put(f"{API}/system/models/{disabled['id']}/default", headers=headers)
        assert as_default.status_code == 400
    finally:
        _drop(client, headers, disabled)


def test_model_missing_record_returns_404(client, admin_token):
    headers = auth(admin_token)
    assert client.put(f"{API}/system/models/99999999", headers=headers, json={"remark": "x"}).status_code == 404
    assert client.delete(f"{API}/system/models/99999999", headers=headers).status_code == 404
