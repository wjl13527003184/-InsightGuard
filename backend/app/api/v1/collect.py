"""数据采集与导入接口（FR-003 ~ FR-006）。"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import CurrentUser, require_permission
from app.core.response import ok
from app.core.response import page as page_payload
from app.db.session import get_db
from app.services import audit, collect_service, config_service, cookie_health_service

router = APIRouter(tags=["数据采集"])


class GenerateIn(BaseModel):
    count: int = Field(default=200, ge=1, le=50000, description="生成条数")
    daySpan: int = Field(default=14, ge=1, le=90, description="时间跨度（天）")
    negativeRatio: float = Field(default=0.7, ge=0, le=1, description="负面比例，其余为正向样本")
    subjectId: int | None = Field(default=None, description="限定主体词；为空则覆盖全部")
    synchronous: bool = Field(default=False, description="是否同步返回结果（小数据量时使用）")


@router.post("/posts/import", summary="导入 CSV / Excel 舆情数据")
def import_posts(
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("collect:import"))],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(..., description="CSV / XLSX 文件"),
    fieldMapping: str | None = Form(default=None, description="自定义列映射 JSON，如 {\"内容\":\"content\"}"),
    dryRun: bool = Form(default=False, description="仅校验不入库"),
) -> dict:
    content = file.file.read()
    mapping = None
    if fieldMapping:
        try:
            mapping = json.loads(fieldMapping)
        except json.JSONDecodeError:
            mapping = None
    idempotent_key = request.headers.get("idempotency-key")
    task = collect_service.create_import_task(
        db,
        file_bytes=content,
        file_name=file.filename or "upload.csv",
        field_mapping=mapping,
        operator_id=user.id,
        dry_run=dryRun,
        idempotent_key=idempotent_key,
        sense_level=config_service.sense_level(db),
    )
    audit.record(
        db, module="collect", action="import:dry-run" if dryRun else "import",
        user=user, target_type="collect_task", target_id=task.id,
        after={"fileName": file.filename, "sizeBytes": len(content), "dryRun": dryRun},
        request=request,
    )
    return ok(collect_service.task_to_dict(task))


@router.post("/posts/generate", summary="生成模拟舆情数据（演示与验收）")
def generate_posts(
    payload: GenerateIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("collect:generate"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    task = collect_service.create_generate_task(
        db,
        count=payload.count,
        operator_id=user.id,
        day_span=payload.daySpan,
        negative_ratio=payload.negativeRatio,
        subject_id=payload.subjectId,
        synchronous=payload.synchronous,
    )
    audit.record(
        db, module="collect", action="generate", user=user, target_type="collect_task",
        target_id=task.id, after=payload.model_dump(), request=request,
    )
    return ok(collect_service.task_to_dict(task))


@router.get("/collect/tasks", summary="采集任务列表")
def list_tasks(
    _: Annotated[CurrentUser, Depends(require_permission("collect:task", "collect:import"))],
    db: Annotated[Session, Depends(get_db)],
    type: str | None = Query(default=None, description="import / generate / adapter"),
    status: str | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    items, total = collect_service.list_tasks(db, type_=type, status=status, page=page, page_size=pageSize)
    return ok(page_payload(items, total, page, pageSize))


@router.get("/collect/tasks/{task_id}", summary="采集任务详情与进度")
def get_task(
    task_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("collect:task", "collect:import"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(collect_service.task_to_dict(collect_service.get_task(db, task_id)))


@router.get("/collect/tasks/{task_id}/errors", summary="下载行级错误明细（CSV）")
def download_errors(
    task_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("collect:task", "collect:import"))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    task = collect_service.get_task(db, task_id)
    return Response(
        content=collect_service.errors_csv(task),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="import_errors_{task_id}.csv"'},
    )


@router.get("/collect/adapters", summary="采集适配器清单（含注册状态与上次运行结果）")
def list_adapters(
    _: Annotated[CurrentUser, Depends(require_permission("collect:task", "system:config"))],
) -> dict:
    return ok(collect_service.list_adapters())


@router.get("/collect/credentials", summary="采集凭据（第三方 Cookie）健康状态")
def list_credentials(
    _: Annotated[CurrentUser, Depends(require_permission("collect:task", "system:config"))],
) -> dict:
    return ok(cookie_health_service.list_health())


@router.post("/collect/credentials/probe", summary="立即探测采集凭据是否仍有效")
def probe_credentials(
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("collect:import", "system:config"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    # 同步探测：最多 3 次轻量请求（每平台 1 次，超时 10s），失败也只影响该平台
    results = cookie_health_service.probe_all(source="manual")
    audit.record(
        db, module="collect", action="credential:probe", user=user,
        after={"results": [
            {"platform": item["platformCode"], "status": item["status"]} for item in results
        ]},
        request=request,
    )
    return ok(results)


@router.post("/collect/adapters/{code}/run", summary="触发一次采集适配器抓取并入库")
def run_adapter(
    code: str,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("collect:import"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    # 走带状态回写的入口：手动触发与调度器共用一套 last_run_at / last_status 语义，
    # 否则「上次运行」永远停留在旧值。
    result = collect_service.run_adapter_task(code)
    audit.record(
        db, module="collect", action="adapter:run", user=user, target_type="collect_adapter",
        target_id=code, after=result, request=request,
    )
    return ok(result)


class ScheduleIn(BaseModel):
    isEnabled: bool = Field(description="true 启用定时自动采集 / false 停用")


@router.put("/collect/adapters/{code}/schedule", summary="启用/停用适配器定时自动采集")
def schedule_adapter(
    code: str,
    payload: ScheduleIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("collect:import"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = collect_service.set_adapter_enabled(db, code, payload.isEnabled)
    audit.record(
        db, module="collect", action="adapter:schedule", user=user, target_type="collect_adapter",
        target_id=code, after={"isEnabled": payload.isEnabled}, request=request,
    )
    return ok(row)


@router.get("/collect/templates", summary="导入模板字段说明")
def templates(
    _: Annotated[CurrentUser, Depends(require_permission("collect:import"))],
) -> dict:
    return ok({
        "requiredFields": ["content（正文/内容）"],
        "optionalFields": ["title", "author", "platform", "url", "publish_time", "likes", "comments", "shares"],
        "defaultMapping": collect_service.DEFAULT_FIELD_MAP,
        "limits": {
            "maxFileMB": settings.IMPORT_MAX_FILE_MB,
            "maxRows": settings.IMPORT_MAX_ROWS,
            "asyncThresholdRows": settings.IMPORT_ASYNC_THRESHOLD_ROWS,
            "maxTitleLength": collect_service.MAX_TITLE,
            "maxAuthorLength": collect_service.MAX_AUTHOR,
            "maxBatchIds": settings.BATCH_MAX_IDS,
            "maxExportRows": settings.EXPORT_MAX_ROWS,
        },
        "sampleCsv": "标题,内容,作者,平台,链接,发布时间,点赞,评论,转发\n深大食堂反馈,深大食堂难吃，希望改善,匿名同学,校园墙,https://example.com/1,2026-10-01 12:30:00,120,30,5",
    })
