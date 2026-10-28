"""接口契约：关键列表接口必须在 OpenAPI 里有真实响应结构（RISK-006）。

改造前所有接口都是 `-> dict`，`/openapi.json` 里 200 响应是空 schema，
前端只能靠手抄字段（于是遍布 `Record<string, any>`），字段改名不会在编译期报错。

这里锁定「文档里有契约」这件事；等字段稳定后再把 `responses` 升级为
`response_model`（会启用严格校验与字段过滤）。
"""

from __future__ import annotations

import json

import pytest

from app.core.config import settings
from app.main import app


@pytest.fixture(scope="module")
def spec() -> dict:
    return app.openapi()


def _response_schema(spec: dict, path: str) -> str:
    operation = spec["paths"][f"{settings.API_PREFIX}{path}"]["get"]
    return json.dumps(operation["responses"]["200"], ensure_ascii=False)


def test_post_list_item_schema_exists(spec: dict) -> None:
    schemas = spec["components"]["schemas"]
    assert "PostListItem" in schemas
    item = schemas["PostListItem"]["properties"]
    # 列表页前端真正依赖的字段必须在契约里
    for field in ("id", "title", "platformCode", "riskScore", "dispatchStatus", "modelVersion"):
        assert field in item, f"PostListItem 缺少字段 {field}"


def test_post_list_response_is_documented(spec: dict) -> None:
    assert "PostListItem" in _response_schema(spec, "/posts")


def test_recycle_response_is_documented(spec: dict) -> None:
    assert "PostListItem" in _response_schema(spec, "/posts/recycle")


def test_envelope_shape_is_documented(spec: dict) -> None:
    names = [name for name in spec["components"]["schemas"] if name.startswith("ApiEnvelope")]
    assert names, "统一响应体（ApiEnvelope）未出现在 OpenAPI 中"
    envelope = spec["components"]["schemas"][names[0]]
    assert set(envelope["properties"]) >= {"code", "message", "data", "traceId"}
