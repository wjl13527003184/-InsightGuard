"""报表中心与导出接口（FR-033 ~ FR-036）。"""

from __future__ import annotations

import os
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.response import ok, page as page_payload
from app.core.timeutil import parse_datetime
from app.db.session import get_db
from app.services import audit, report_service

router = APIRouter(prefix="/reports", tags=["报表中心"])

MEDIA_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
    "pdf": "application/pdf",
}


class ReportIn(BaseModel):
    type: str = Field(default="weekly", description="daily / weekly / custom / posts")
    rangeStart: str | None = Field(default=None, description="YYYY-MM-DD HH:mm:ss；为空则按类型取默认区间")
    rangeEnd: str | None = None
    fileFormat: str = Field(default="xlsx", description="xlsx / csv / pdf")
    dimensions: list[str] = Field(default_factory=list)
    dimFilter: dict[str, Any] = Field(default_factory=dict)
    postFilters: dict[str, Any] = Field(default_factory=dict)
    postLimit: int = Field(default=500, ge=0, le=5000)
    title: str | None = Field(default=None, max_length=255)


@router.get("/types", summary="报表类型与默认区间")
def types() -> dict:
    return ok(report_service.report_types())


@router.post("", summary="生成报表（异步任务，202 + taskId）")
def create_report(
    payload: ReportIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("report:create"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    default_start, default_end = report_service.default_range(payload.type)
    start = parse_datetime(payload.rangeStart) or default_start
    end = parse_datetime(payload.rangeEnd) or default_end
    task = report_service.create_task(
        db,
        report_type=payload.type,
        range_start=start,
        range_end=end,
        file_format=payload.fileFormat,
        dimensions=payload.dimensions,
        dim_filter={**payload.dimFilter, "postLimit": payload.postLimit},
        post_filters=payload.postFilters,
        created_by=user.id,
        idempotent_key=request.headers.get("idempotency-key"),
        title=payload.title,
    )
    audit.record(
        db, module="reports", action="create", user=user, target_type="report_task",
        target_id=task.id, after=payload.model_dump(exclude_none=True), request=request,
    )
    return ok(report_service.task_to_dict(task))


@router.get("", summary="报表任务列表")
def list_reports(
    user: Annotated[CurrentUser, Depends(require_permission("report:view"))],
    db: Annotated[Session, Depends(get_db)],
    type: str | None = None,
    status: str | None = None,
    mine: bool = Query(default=False, description="仅看自己创建的报表"),
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=200),
) -> dict:
    items, total = report_service.list_tasks(
        db, type_=type, status=status, created_by=user.id if mine else None, page=page, page_size=pageSize
    )
    return ok(page_payload(items, total, page, pageSize))


@router.get("/{task_id}", summary="报表任务状态与失败原因")
def get_report(
    task_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("report:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(report_service.task_to_dict(report_service.get_task(db, task_id)))


@router.get("/{task_id}/download", summary="下载报表文件")
def download(
    task_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("report:download", "report:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> FileResponse:
    task, path = report_service.resolve_download(db, task_id)
    filename = os.path.basename(path)
    return FileResponse(
        path,
        media_type=MEDIA_TYPES.get(task.file_format, "application/octet-stream"),
        filename=filename,
    )


@router.post("/{task_id}/retry", summary="失败报表重试")
def retry(
    task_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("report:create"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    task = report_service.get_task(db, task_id)
    from app.core import errors as E

    if task.status == "running":
        raise E.state_conflict("报表正在生成中，请稍后查看结果")
    task.status = "queued"
    task.error_msg = None
    task.finished_at = None
    db.flush()
    db.commit()  # 后台任务在独立会话中执行，需先可见
    from app.tasks import executor

    executor.submit(report_service.run_report, task_id)
    db.refresh(task)
    audit.record(
        db, module="reports", action="retry", user=user, target_type="report_task",
        target_id=task_id, request=request,
    )
    return ok(report_service.task_to_dict(task))


@router.delete("/{task_id}", summary="删除报表任务记录（含文件）")
def delete_report(
    task_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("report:create"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.core.timeutil import now

    task = report_service.get_task(db, task_id)
    if task.file_path and os.path.exists(task.file_path):
        try:
            os.remove(task.file_path)
        except OSError:
            pass
    task.deleted_at = now()
    db.flush()
    audit.record(
        db, module="reports", action="delete", user=user, target_type="report_task",
        target_id=task_id, request=request,
    )
    return ok({"id": task_id})
