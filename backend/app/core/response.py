"""统一响应体与分页封装（对应 NFR-015：接口规范统一）。

响应体固定为 `{code, message, data, traceId}`；分页固定为
`{page, pageSize, total, items}`（页码分页）或 `{cursor, hasMore, items}`（游标分页）。
"""

from __future__ import annotations

from typing import Any, Generic, Sequence, TypeVar

from pydantic import BaseModel, Field

from app.core.errors import Err
from app.core.logging import trace_id_ctx

T = TypeVar("T")


class ApiResponse(BaseModel):
    code: int = Err.OK
    message: str = "success"
    data: Any = None
    traceId: str = Field(default="-")


class PageResult(BaseModel, Generic[T]):
    page: int = 1
    pageSize: int = 20
    total: int = 0
    items: Sequence[T] = []


class CursorResult(BaseModel, Generic[T]):
    cursor: str | None = None
    hasMore: bool = False
    items: Sequence[T] = []


def ok(data: Any = None, message: str = "success") -> dict[str, Any]:
    """成功响应。"""
    return {
        "code": Err.OK,
        "message": message,
        "data": data,
        "traceId": trace_id_ctx.get(),
    }


def fail(code: int, message: str, data: Any = None) -> dict[str, Any]:
    """失败响应。"""
    return {
        "code": code,
        "message": message,
        "data": data,
        "traceId": trace_id_ctx.get(),
    }


def page(items: Sequence[Any], total: int, page_no: int, page_size: int) -> dict[str, Any]:
    return {
        "page": page_no,
        "pageSize": page_size,
        "total": total,
        "items": list(items),
    }


def cursor_page(items: Sequence[Any], next_cursor: str | None, has_more: bool) -> dict[str, Any]:
    return {
        "cursor": next_cursor,
        "hasMore": has_more,
        "items": list(items),
    }


class PageParams(BaseModel):
    """页码分页入参（默认 pageSize=20，最大 200）。"""

    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=200)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.pageSize
