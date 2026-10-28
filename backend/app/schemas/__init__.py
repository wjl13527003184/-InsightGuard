"""接口契约模型（仅用于 OpenAPI 文档，不参与运行时序列化）。

设计取舍：接口仍返回 `dict`（`ok()/page()` 组装），本包只用于**描述**响应结构——
通过 `responses={200: {"model": ...}}` 挂到路由上，让 `/openapi.json` 有真实类型，
前端可以据此生成 TS 类型（`docs/openapi.json` + openapi-typescript）。

为什么不直接用 `response_model`：那会启用 Pydantic 校验并按模型**过滤字段**，
现有 `dict` 里任何未声明的键都会被静默丢弃。在契约尚未完全收敛到模型的阶段，
「文档准确 + 运行零风险」比「强校验」更重要；等字段稳定后再逐个切成 `response_model`。
"""

from __future__ import annotations

from typing import Generic, Sequence, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ApiEnvelope(BaseModel, Generic[T]):
    """统一响应体外层：`{code, message, data, traceId}`。"""

    code: int = Field(default=0, description="0 表示成功，非 0 为业务错误码")
    message: str = "success"
    data: T | None = None
    traceId: str = Field(default="-", description="请求追踪码，排障时与后端日志对齐")


class PageData(BaseModel, Generic[T]):
    """页码分页载荷：`{page, pageSize, total, items}`。"""

    page: int = 1
    pageSize: int = 20
    total: int = 0
    items: Sequence[T] = []


class CursorData(BaseModel, Generic[T]):
    """游标分页载荷：`{cursor, hasMore, items}`。"""

    cursor: str | None = None
    hasMore: bool = False
    items: Sequence[T] = []


class OkData(BaseModel):
    """无结构载荷（如 `{started, taskId}` 这类简单确认），允许任意字段。"""

    model_config = ConfigDict(extra="allow")


__all__ = ["ApiEnvelope", "CursorData", "OkData", "PageData"]
