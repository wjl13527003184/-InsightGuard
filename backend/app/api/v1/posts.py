"""舆情监控列表与处置接口（FR-011 ~ FR-014、FR-017）。"""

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
from app.schemas import ApiEnvelope, PageData
from app.schemas.post import PostListItem
from app.services import audit, dispatch_service, post_service, report_service

router = APIRouter(tags=["舆情监控"])


class StatusIn(BaseModel):
    status: str = Field(description="processing / replied / ignored / pending / closed")
    remark: str | None = Field(default=None, max_length=512)


class BatchIn(BaseModel):
    action: str = Field(description="dispatch / ignore / delete / restore / false-positive / revoke-false-positive / archive")
    ids: list[int] = Field(min_length=1, max_length=500)
    payload: dict[str, Any] = Field(default_factory=dict)


class FalsePositiveIn(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


class ExportIn(BaseModel):
    fileFormat: str = Field(default="xlsx", description="xlsx / csv / pdf")
    postLimit: int = Field(default=500, ge=0, le=5000)
    filters: dict[str, Any] = Field(default_factory=dict)


def filters_from_query(
    startTime: str | None = None,
    endTime: str | None = None,
    platform: str | None = None,
    subjectId: int | None = None,
    negativeLevel: str | None = None,
    emotionLevel: str | None = None,
    spreadTrend: str | None = None,
    dispatchStatus: str | None = None,
    riskMin: int | None = None,
    riskMax: int | None = None,
    keyword: str | None = None,
    isArchived: bool | None = None,
    falsePositiveOnly: bool | None = None,
    includeFalsePositive: bool | None = None,
) -> dict[str, Any]:
    return {
        "startTime": parse_datetime(startTime),
        "endTime": parse_datetime(endTime),
        "platform": platform,
        "subjectId": subjectId,
        "negativeLevel": negativeLevel,
        "emotionLevel": emotionLevel,
        "spreadTrend": spreadTrend,
        "dispatchStatus": [item for item in dispatchStatus.split(",") if item] if dispatchStatus else None,
        "riskMin": riskMin,
        "riskMax": riskMax,
        "keyword": keyword,
        "isArchived": isArchived,
        "falsePositiveOnly": falsePositiveOnly,
        "includeFalsePositive": includeFalsePositive,
    }


#: 文档契约（v1.36）：只用于 OpenAPI，不参与序列化，见 `app/schemas/__init__.py` 的取舍说明
_LIST_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {
        "model": ApiEnvelope[PageData[PostListItem]],
        "description": "传 `cursor` 时 `data` 形如 `{cursor, hasMore, items}`；否则为分页结构",
    }
}


@router.get("/posts", summary="舆情监控列表（支持游标分页）", responses=_LIST_RESPONSE)
def list_posts(
    _: Annotated[CurrentUser, Depends(require_permission("monitor:list", "monitor:task"))],
    db: Annotated[Session, Depends(get_db)],
    filters: Annotated[dict[str, Any], Depends(filters_from_query)],
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
    cursor: str | None = Query(default=None, description="游标分页：传上一页返回的 cursor"),
    sort: str = Query(default="risk_desc", description="risk_desc / publish_desc / publish_asc / id_desc"),
) -> dict:
    if filters.get("riskMin") is not None and filters.get("riskMax") is not None:
        if filters["riskMin"] > filters["riskMax"]:
            from app.core import errors as E

            raise E.range_invalid("风险分下限不能大于上限")
    if sort not in post_service.SORT_OPTIONS:
        from app.core import errors as E

        raise E.param_invalid(f"sort 只能为 {'/'.join(post_service.SORT_OPTIONS)}")
    return ok(
        post_service.list_posts(
            db, filters, page=page, page_size=pageSize, cursor=cursor, sort=sort
        )
    )


@router.get(
    "/posts/recycle",
    summary="回收站列表（软删除数据）",
    responses={200: {"model": ApiEnvelope[PageData[PostListItem]]}},
)
def recycle_bin(
    _: Annotated[CurrentUser, Depends(require_permission("monitor:recycle", "post:delete"))],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    items, total = post_service.list_recycle(db, page, pageSize)
    return ok(page_payload(items, total, page, pageSize))


@router.get("/posts/filter-options", summary="筛选条件元数据")
def filter_options(
    _: Annotated[CurrentUser, Depends(require_permission("monitor:list", "monitor:task"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.services import dashboard_service, keyword_service

    subjects, _total = keyword_service.list_subjects(db, page=1, page_size=200)
    return ok({
        # 数据驱动（v1.26）：只列库中真实有数据的平台，零数据的字典项不进下拉
        "platforms": dashboard_service.filterable_platforms(db),
        "subjects": [
            {"id": row.id, "word": row.word, "ownerDept": row.owner_dept, "isEnabled": bool(row.is_enabled)}
            for row in subjects
        ],
        "negativeLevels": ["轻微抱怨", "明显投诉", "重大危机"],
        "emotionLevels": ["愤怒", "不满", "失望", "中性"],
        "spreadTrends": ["即将爆发", "正在扩散", "趋于平缓", "未知"],
        "dispatchStatuses": [
            {"value": "pending", "label": "待处理"},
            {"value": "accepted", "label": "已接单"},
            {"value": "processing", "label": "处理中"},
            {"value": "replied", "label": "已回复"},
            {"value": "ignored", "label": "已忽略"},
            {"value": "closed", "label": "已关闭"},
            {"value": "archived", "label": "已归档"},
        ],
        "sorts": [{"value": key, "label": label} for key, label in post_service.SORT_OPTIONS.items()],
    })


@router.post("/posts/export", summary="按当前筛选条件导出舆情明细（异步任务）")
def export_posts(
    payload: ExportIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("post:export", "report:create"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.core.timeutil import day_range

    start, end = day_range(30)
    raw = payload.filters or {}
    start = parse_datetime(raw.get("startTime")) or start
    end = parse_datetime(raw.get("endTime")) or end
    post_filters = {**raw}
    post_filters["startTime"] = start
    post_filters["endTime"] = end
    task = report_service.create_task(
        db,
        report_type="posts",
        range_start=start,
        range_end=end,
        file_format=payload.fileFormat,
        dimensions=["time", "platform", "level", "emotion", "dispatch"],
        dim_filter={"postLimit": payload.postLimit},
        post_filters=post_filters,
        created_by=user.id,
        idempotent_key=request.headers.get("idempotency-key"),
        title="舆情明细导出",
    )
    audit.record(
        db, module="posts", action="export", user=user, target_type="report_task",
        target_id=task.id, after={"format": payload.fileFormat, "filters": post_filters}, request=request,
    )
    return ok(report_service.task_to_dict(task))


@router.get("/posts/{post_id}", summary="舆情详情（含分析、事件、工单、预警、话题簇）")
def detail(
    post_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("monitor:list", "monitor:task"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(post_service.get_post_detail(db, post_id))


@router.put("/posts/{post_id}/status", summary="处置状态流转（无工单时自动建单）")
def update_status(
    post_id: int,
    payload: StatusIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("post:update"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    result = post_service.update_status(db, post_id, payload.status, user, payload.remark)
    audit.record(
        db, module="posts", action="status:update", user=user, target_type="yuqing_post",
        target_id=post_id, after=result, request=request,
    )
    return ok(result)


@router.post("/posts/batch", summary="批量操作（派单 / 忽略 / 删除 / 恢复 / 误报 / 归档）")
def batch(
    payload: BatchIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("post:batch", "dispatch:create"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    result = post_service.batch_action(db, payload.action, payload.ids, payload.payload, user)
    audit.record(
        db, module="posts", action=f"batch:{payload.action}", user=user, target_type="yuqing_post",
        after={"success": len(result.get("successIds", [])), "failed": len(result.get("failedItems", []))},
        params={"ids": payload.ids[:50]}, request=request,
    )
    return ok(result)


@router.delete("/posts/{post_id}", summary="软删除舆情（移入回收站）")
def soft_delete(
    post_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("post:delete"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    post_service.soft_delete(db, post_id, user)
    audit.record(
        db, module="posts", action="delete", user=user, target_type="yuqing_post",
        target_id=post_id, request=request,
    )
    return ok({"id": post_id, "message": "已移入回收站"})


@router.post("/posts/{post_id}/restore", summary="从回收站恢复舆情")
def restore(
    post_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("post:restore", "post:delete"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    post_service.restore(db, post_id, user)
    audit.record(
        db, module="posts", action="restore", user=user, target_type="yuqing_post",
        target_id=post_id, request=request,
    )
    return ok({"id": post_id, "message": "已恢复"})


@router.put("/posts/{post_id}/false-positive", summary="标记误报（撤回预警并进入反馈池）")
def mark_false_positive(
    post_id: int,
    payload: FalsePositiveIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("post:false-positive"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    result = post_service.mark_false_positive(db, post_id, user, payload.reason)
    audit.record(
        db, module="posts", action="false-positive:mark", user=user, target_type="yuqing_post",
        target_id=post_id, after=result, request=request,
    )
    return ok(result)


@router.delete("/posts/{post_id}/false-positive", summary="撤销误报标记")
def revoke_false_positive(
    post_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("post:false-positive"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    result = post_service.revoke_false_positive(db, post_id, user)
    audit.record(
        db, module="posts", action="false-positive:revoke", user=user, target_type="yuqing_post",
        target_id=post_id, after=result, request=request,
    )
    return ok(result)


@router.post("/posts/{post_id}/reanalyze", summary="重新分析单条舆情")
def reanalyze(
    post_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("analysis:emotion"))],
    db: Annotated[Session, Depends(get_db)],
    useLlm: bool = Query(default=True, description="是否允许调用 LLM 复核"),
) -> dict:
    result = post_service.reanalyze(db, post_id, use_llm=useLlm)
    audit.record(
        db, module="analysis", action="reanalyze", user=user, target_type="yuqing_post",
        target_id=post_id, after={"riskScore": result.get("riskScore")}, request=request,
    )
    return ok(result)


@router.get("/posts/{post_id}/orders", summary="某条舆情的全部工单")
def post_orders(
    post_id: int,
    user: Annotated[CurrentUser, Depends(require_permission("monitor:list", "monitor:task"))],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    items, total = dispatch_service.list_orders(db, {"postId": post_id}, page, pageSize, user)
    return ok(page_payload(items, total, page, pageSize))
