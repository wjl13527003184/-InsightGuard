"""数据看板接口（FR-023 ~ FR-025）。"""

from __future__ import annotations

import json
import time
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import CurrentUser, require_permission
from app.core.response import ok
from app.core.timeutil import day_start, now, parse_datetime, today
from app.db.session import get_db, session_scope
from app.services import audit, dashboard_service

router = APIRouter(prefix="/dashboard", tags=["数据看板"])


@router.get("/overview", summary="看板总览（概览卡片 + 情绪指数 + 热度榜 + 最近舆情 + 分布）")
def overview(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=1, ge=1, le=90),
    platform: str | None = None,
    subjectId: int | None = None,
) -> dict:
    return ok(dashboard_service.overview(db, days=days, platform=platform, subject_id=subjectId))


@router.get("/trend", summary="负面舆情趋势（按日 × 等级分层）")
def trend(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=7, ge=1, le=90, description="7 或 30"),
    platform: str | None = None,
    subjectId: int | None = None,
) -> dict:
    return ok(dashboard_service.trend(db, days=days, platform=platform, subject_id=subjectId))


@router.get("/emotion-index", summary="负面情绪指数（含当日总量与高风险数）")
def emotion_index(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
    date: str | None = Query(default=None, description="YYYY-MM-DD，默认今天"),
) -> dict:
    start = day_start(parse_datetime(date) or today())
    return ok(dashboard_service.emotion_index(db, start, start + timedelta(days=1)))


@router.get("/hot-ranking", summary="实时热度榜 Top N")
def hot_ranking(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
    topN: int = Query(default=5, ge=1, le=20),
    days: int = Query(default=3, ge=1, le=30),
) -> dict:
    return ok(dashboard_service.hot_ranking(db, top_n=topN, days=days))


@router.get("/recent-posts", summary="最近负面舆情（Top 5~20）")
def recent_posts(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=8, ge=1, le=20),
) -> dict:
    return ok(dashboard_service.recent_posts(db, limit=limit))


@router.get("/distribution", summary="分布统计（等级 / 情绪 / 平台 / 传播趋势）")
def distribution(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
    by: str = Query(default="negativeLevel", description="negativeLevel / emotionLevel / platform / spreadTrend"),
    days: int = Query(default=7, ge=1, le=90),
) -> dict:
    from app.core.timeutil import day_range

    start, end = day_range(days)
    return ok(dashboard_service.distribution(db, start, end, by=by))


@router.get("/kpi", summary="KPI 指标（处置率 / 误报率 / 平均风险分）")
def kpi(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=7, ge=1, le=90),
) -> dict:
    return ok(dashboard_service.kpi(db, days=days))


@router.get("/platforms", summary="来源平台字典")
def platforms(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    # 返回完整字典：用于「编码 → 中文名」解析（列表来源列、详情页、回收站等，
    # 这些地方可能出现任意历史编码）。「来源平台」下拉请用
    # `/posts/filter-options` 的 platforms（只含库中真实有数据的平台）。
    return ok(dashboard_service.platform_meta(db))


@router.get("/meta", summary="看板元信息（刷新间隔 / 实时性口径 / 调度任务）")
def meta(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.services import config_service
    from app.tasks.scheduler import job_status

    return ok({
        "refreshSeconds": settings.DASHBOARD_REFRESH_SECONDS,
        "realtimeMinutes": int(config_service.get_value(db, "collect_realtime_minutes", 5) or 5),
        "materializeMinutes": settings.STAT_MATERIALIZE_MINUTES,
        "serverTime": now().strftime("%Y-%m-%d %H:%M:%S"),
        "jobs": job_status(),
    })


@router.post("/materialize", summary="手动触发统计预聚合")
def materialize(
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:config", "dashboard:view"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=30, ge=1, le=365),
) -> dict:
    result = dashboard_service.materialize_stats(db, days=days)
    audit.record(db, module="dashboard", action="materialize", user=user, after=result, request=request)
    return ok(result)


@router.get("/stream", summary="看板实时事件流（SSE，可选；不支持时前端回退 30s 轮询）")
def stream(
    _: Annotated[CurrentUser, Depends(require_permission("dashboard:view"))],
    interval: int = Query(default=30, ge=5, le=300),
    maxEvents: int = Query(default=20, ge=1, le=120),
) -> StreamingResponse:
    def event_generator():
        for index in range(maxEvents):
            with session_scope() as db:
                data = {
                    "seq": index,
                    "serverTime": now().strftime("%Y-%m-%d %H:%M:%S"),
                    "cards": dashboard_service.overview(db, days=1)["cards"],
                    "emotionIndex": dashboard_service.emotion_index(db),
                }
            yield f"event: dashboard\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            if index < maxEvents - 1:
                time.sleep(interval)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
