"""分析详情接口：情感分析、热点聚类、传播图谱、向量化（FR-015 ~ FR-022）。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.response import ok, page as page_payload
from app.core.timeutil import day_range, parse_datetime
from app.db.session import get_db
from app.services import (
    analysis_service,
    audit,
    cluster_service,
    dashboard_service,
    embedding_service,
    post_service,
    propagation_service,
)

router = APIRouter(tags=["分析详情"])


class ClusterRunIn(BaseModel):
    windowStart: str | None = Field(default=None, description="YYYY-MM-DD HH:mm:ss；默认近 7 天")
    windowEnd: str | None = None
    minSample: int | None = Field(default=None, ge=2, le=1000)
    algorithm: str = Field(default="tfidf-kmeans")


class EmbeddingRunIn(BaseModel):
    limit: int = Field(default=2000, ge=1, le=50000)


@router.get("/analysis/status", summary="分析链路状态（规则引擎 / LLM 熔断 / 模型模式）")
def status(
    _: Annotated[CurrentUser, Depends(require_permission("analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.services import config_service

    return ok({
        **analysis_service.explain_fallback(),
        "modelMode": config_service.get_value(db, "model_mode", "precision"),
        "senseLevel": config_service.sense_level(db),
        "embedding": embedding_service.status(db),
    })


@router.get("/analysis/emotion/summary", summary="情感倾向 / 情绪强度 / 等级分布")
def emotion_summary(
    _: Annotated[CurrentUser, Depends(require_permission("analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=7, ge=1, le=90),
    groupBy: str = Query(default="negativeLevel", description="negativeLevel / emotionLevel / polarity"),
    startTime: str | None = None,
    endTime: str | None = None,
) -> dict:
    start = parse_datetime(startTime)
    end = parse_datetime(endTime)
    if start is None or end is None:
        start, end = day_range(days)
    if start >= end:
        from app.core import errors as E

        raise E.range_invalid("时间区间起点必须早于终点")
    data = analysis_service.summary_stats(db, start, end, group_by=groupBy)
    return ok({
        **data,
        "startTime": start.strftime("%Y-%m-%d %H:%M:%S"),
        "endTime": end.strftime("%Y-%m-%d %H:%M:%S"),
        "byLevel": analysis_service.summary_stats(db, start, end, group_by="negativeLevel"),
        "byEmotion": analysis_service.summary_stats(db, start, end, group_by="emotionLevel"),
    })


@router.get("/analysis/overview", summary="分析总览（分布 + 平台风险 + 话题趋势）")
def overview(
    _: Annotated[CurrentUser, Depends(require_permission("analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=7, ge=1, le=90),
) -> dict:
    return ok(dashboard_service.analysis_overview(db, days=days))


@router.post("/analysis/cluster/run", summary="执行热点聚类（异步任务，返回 202 + taskId）")
def run_cluster(
    payload: ClusterRunIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("analysis:cluster"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    default_start, default_end = day_range(7)
    window_start = parse_datetime(payload.windowStart) or default_start
    window_end = parse_datetime(payload.windowEnd) or default_end
    task = cluster_service.create_cluster_task(
        db,
        window_start=window_start,
        window_end=window_end,
        min_sample=payload.minSample,
        algorithm=payload.algorithm,
        created_by=user.id,
    )
    audit.record(
        db, module="analysis", action="cluster:run", user=user, target_type="analysis_task",
        target_id=task.id, after=payload.model_dump(), request=request,
    )
    return ok(cluster_service.task_to_dict(task))


@router.get("/analysis/tasks", summary="分析任务列表")
def list_tasks(
    _: Annotated[CurrentUser, Depends(require_permission("analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
    type: str | None = Query(default=None, description="clustering / embedding"),
    status: str | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    items, total = cluster_service.list_analysis_tasks(
        db, type_=type, status=status, page=page, page_size=pageSize
    )
    return ok(page_payload(items, total, page, pageSize))


@router.get("/analysis/tasks/{task_id}", summary="分析任务进度与结果")
def get_task(
    task_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(cluster_service.task_to_dict(cluster_service.get_task(db, task_id)))


@router.get("/clusters", summary="话题簇列表")
def list_clusters(
    _: Annotated[CurrentUser, Depends(require_permission("analysis:view", "analysis:cluster"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=14, ge=1, le=90),
    subjectId: int | None = None,
    minHeat: float | None = None,
    trend: str | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    start, end = day_range(days)
    items, total = cluster_service.list_clusters(
        db,
        {"startTime": start, "endTime": end, "subjectId": subjectId, "minHeat": minHeat, "trend": trend},
        page,
        pageSize,
    )
    return ok(page_payload(items, total, page, pageSize))


@router.get("/clusters/{cluster_id}", summary="话题簇详情与代表样本")
def cluster_detail(
    cluster_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
    sampleLimit: int = Query(default=20, ge=1, le=100),
) -> dict:
    return ok(cluster_service.cluster_detail(db, cluster_id, sample_limit=sampleLimit))


@router.get("/posts/{post_id}/propagation", summary="传播路径与影响力图谱")
def propagation(
    post_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("analysis:propagation", "analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
    depth: int = Query(default=2, ge=0, le=3),
    minInfluence: float = Query(default=0.0, ge=0, le=100),
) -> dict:
    return ok(propagation_service.get_propagation(db, post_id, depth=depth, min_influence=minInfluence))


@router.post("/posts/{post_id}/embedding", summary="为单条舆情生成语义向量")
def embed_post(
    post_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("search:semantic", "analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from sqlalchemy import select

    from app.models.post import YuqingAnalysis, YuqingPost

    post = db.get(YuqingPost, post_id)
    if post is None or post.deleted_at is not None:
        from app.core import errors as E

        raise E.not_found("舆情不存在")
    analysis = db.execute(
        select(YuqingAnalysis).where(YuqingAnalysis.post_id == post_id)
    ).scalar_one_or_none()
    if analysis is None:
        from app.core import errors as E

        raise E.conflict("该舆情尚未完成分析，无法生成向量")
    embedding_service.embed_one(db, analysis, post)
    db.flush()
    return ok({"postId": post_id, "embeddingModel": analysis.embedding_model})


@router.post("/analysis/embedding/run", summary="批量补齐语义向量（异步任务）")
def run_embedding(
    payload: EmbeddingRunIn,
    user: Annotated[CurrentUser, Depends(require_permission("analysis:view", "search:semantic"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    task = cluster_service.create_embedding_task(db, limit=payload.limit, created_by=user.id)
    return ok(cluster_service.task_to_dict(task))


@router.get("/analysis/embedding/status", summary="向量化状态")
def embedding_status(
    _: Annotated[CurrentUser, Depends(require_permission("analysis:view", "search:semantic"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(embedding_service.status(db))


@router.post("/analysis/reanalyze/batch", summary="批量重算分析（模型/灵敏度调整后使用）")
def batch_reanalyze(
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("analysis:emotion"))],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=500, ge=1, le=5000),
    useLlm: bool = Query(default=False),
) -> dict:
    result = post_service.batch_reanalyze(db, limit=limit, use_llm=useLlm)
    audit.record(
        db, module="analysis", action="reanalyze:batch", user=user, after=result, request=request
    )
    return ok(result)


@router.get("/analysis/review/{event_id}", summary="事件复盘视图")
def review(
    event_id: str,
    _: Annotated[CurrentUser, Depends(require_permission("dispatch:review", "analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.services import dispatch_service

    return ok(dispatch_service.review(db, event_id))
