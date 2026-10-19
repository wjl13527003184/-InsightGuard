"""派单、归档与复盘接口（FR-043 ~ FR-045）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.response import ok
from app.core.response import page as page_payload
from app.core.timeutil import parse_datetime
from app.db.session import get_db
from app.services import audit, dispatch_service

router = APIRouter(tags=["派单处置"])


class CreateOrderIn(BaseModel):
    postIds: list[int] = Field(min_length=1, max_length=500)
    dept: str = Field(min_length=1, max_length=64)
    assigneeId: int | None = None
    priority: str = Field(default="normal", description="low / normal / high")
    remark: str | None = Field(default=None, max_length=512)
    keepExisting: bool = Field(default=True, description="已存在进行中工单时是否跳过")


class OrderStatusIn(BaseModel):
    status: str = Field(description="accepted / processing / replied / ignored / closed / archived")
    remark: str | None = Field(default=None, max_length=512)
    version: int | None = None


@router.get("/dispatch-orders", summary="工单列表（支持「我的待办」）")
def list_orders(
    user: Annotated[CurrentUser, Depends(require_permission("monitor:task", "dispatch:update", "monitor:list"))],
    db: Annotated[Session, Depends(get_db)],
    mine: bool = Query(default=False, description="仅看分派给我的工单"),
    assigneeId: int | None = None,
    dept: str | None = None,
    status: str | None = Query(default=None, description="多个状态用逗号分隔"),
    keyword: str | None = None,
    startTime: str | None = None,
    endTime: str | None = None,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=200),
) -> dict:
    filters: dict[str, Any] = {
        "mine": mine,
        "assigneeId": assigneeId,
        "dept": dept,
        "status": [item for item in status.split(",") if item] if status else None,
        "keyword": keyword,
        "startTime": parse_datetime(startTime),
        "endTime": parse_datetime(endTime),
    }
    items, total = dispatch_service.list_orders(db, filters, page, pageSize, user)
    return ok(page_payload(items, total, page, pageSize))


@router.get("/dispatch-orders/my-todo", summary="我的待办概览（按状态计数）")
def my_todo(
    user: Annotated[CurrentUser, Depends(require_permission("monitor:task", "monitor:list"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(dispatch_service.my_todo_summary(db, user))


@router.post("/dispatch-orders", summary="批量派单")
def create_orders(
    payload: CreateOrderIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("dispatch:create"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    result = dispatch_service.create_orders(
        db,
        post_ids=payload.postIds,
        dept=payload.dept,
        assignee_id=payload.assigneeId,
        priority=payload.priority,
        remark=payload.remark,
        user=user,
        keep_existing=payload.keepExisting,
    )
    audit.record(
        db, module="dispatch", action="order:create", user=user, target_type="dispatch_order",
        after={"created": len(result["orderIds"]), "failed": len(result["failedItems"]),
               "dept": payload.dept, "assigneeId": payload.assigneeId},
        params={"postIds": payload.postIds[:50]}, request=request,
    )
    return ok(result)


@router.put("/dispatch-orders/{order_id}/status", summary="流转工单状态")
def update_status(
    order_id: int,
    payload: OrderStatusIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("dispatch:update"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    order = dispatch_service.update_status(
        db, order_id, payload.status, user, payload.remark, payload.version
    )
    audit.record(
        db, module="dispatch", action=f"order:status:{payload.status}", user=user,
        target_type="dispatch_order", target_id=order_id,
        after={"status": order.status, "remark": payload.remark}, request=request,
    )
    return ok({
        "id": order.id,
        "status": order.status,
        "statusName": dispatch_service.STATUS_NAMES.get(order.status, order.status),
    })


@router.get("/dispatch-orders/{order_id}/timeline", summary="工单时间线")
def timeline(
    order_id: int,
    user: Annotated[CurrentUser, Depends(require_permission("monitor:task", "dispatch:update"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(dispatch_service.timeline(db, order_id, user))


@router.post("/dispatch-orders/{order_id}/archive", summary="归档工单")
def archive(
    order_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("dispatch:archive"))],
    db: Annotated[Session, Depends(get_db)],
    remark: str | None = Query(default=None, max_length=512),
) -> dict:
    order = dispatch_service.archive_order(db, order_id, user, remark)
    audit.record(
        db, module="dispatch", action="order:archive", user=user, target_type="dispatch_order",
        target_id=order_id, after={"status": order.status}, request=request,
    )
    return ok({"id": order.id, "status": order.status})


@router.get("/archives", summary="归档中心（只读）")
def archives(
    _: Annotated[CurrentUser, Depends(require_permission("monitor:archive", "dispatch:archive"))],
    db: Annotated[Session, Depends(get_db)],
    dept: str | None = None,
    keyword: str | None = None,
    startTime: str | None = None,
    endTime: str | None = None,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=200),
) -> dict:
    items, total = dispatch_service.list_archives(
        db,
        {
            "dept": dept,
            "keyword": keyword,
            "startTime": parse_datetime(startTime),
            "endTime": parse_datetime(endTime),
        },
        page,
        pageSize,
    )
    return ok(page_payload(items, total, page, pageSize))


@router.get("/reviews/{event_id}", summary="事件复盘视图（时间线 / 处置耗时 / 渠道效果）")
def review(
    event_id: str,
    _: Annotated[CurrentUser, Depends(require_permission("dispatch:review", "analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(dispatch_service.review(db, event_id))
