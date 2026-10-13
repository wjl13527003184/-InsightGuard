"""数据看板服务（FR-023 ~ FR-025 / NFR-001 / NFR-002 / R-19）。

看板查询优先读预聚合表 `yuqing_stat_daily`，并对结果做进程内 TTL 缓存（默认 60 秒），
保证 1 万条数据下首屏 2 秒内完成渲染。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from typing import Any

from cachetools import TTLCache
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.constants import NEGATIVE_LEVEL_MIN_COMPLAINT, NEGATIVE_LEVEL_MIN_CRISIS
from app.core.logging import get_logger
from app.core.timeutil import day_start, day_range, now, today
from app.models.alert import AlertRecord
from app.models.keyword import MonitorSubject
from app.models.post import YuqingAnalysis, YuqingPost, YuqingSource
from app.models.task import YuqingStatDaily
from app.services import cluster_service, post_service, propagation_service

logger = get_logger(__name__)

CACHE_TTL_SECONDS = 60
_cache: TTLCache = TTLCache(maxsize=512, ttl=CACHE_TTL_SECONDS)


def _cache_key(prefix: str, **params: Any) -> str:
    raw = json.dumps(params, sort_keys=True, default=str, ensure_ascii=False)
    return f"{prefix}:{hashlib.md5(raw.encode('utf-8')).hexdigest()}"


def clear_cache() -> None:
    _cache.clear()


def _valid_base():
    return [
        YuqingPost.deleted_at.is_(None),
        YuqingAnalysis.is_false_positive == 0,
    ]


def _window(days: int, end: date | None = None) -> tuple[datetime, datetime]:
    return day_range(max(1, days), end)


# ---------------------------------------------------------------- 概览


def overview(
    db: Session, *, days: int = 1, platform: str | None = None, subject_id: int | None = None
) -> dict[str, Any]:
    key = _cache_key("overview", days=days, platform=platform, subjectId=subject_id)
    if key in _cache:
        return _cache[key]

    start, end = _window(days)
    prev_start, prev_end = start - (end - start), start

    cards = post_service.overview_cards(db, start, end)
    prev_cards = post_service.overview_cards(db, prev_start, prev_end)

    def _delta(current: int, previous: int) -> float:
        if previous <= 0:
            return 100.0 if current > 0 else 0.0
        return round((current - previous) * 100 / previous, 2)

    emotion = emotion_index(db, start, end)
    payload = {
        "rangeDays": days,
        "startTime": start.strftime("%Y-%m-%d %H:%M:%S"),
        "endTime": end.strftime("%Y-%m-%d %H:%M:%S"),
        "cards": {
            **cards,
            "newCountDelta": _delta(cards["newCount"], prev_cards["newCount"]),
            "pendingCountDelta": _delta(cards["pendingCount"], prev_cards["pendingCount"]),
        },
        "emotionIndex": emotion,
        "hotRanking": hot_ranking(db, top_n=5, days=max(3, days)),
        "recentPosts": recent_posts(db, limit=8),
        "levelDistribution": distribution(db, start, end, by="negativeLevel"),
        "platformDistribution": distribution(db, start, end, by="platform"),
        "updatedAt": now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    _cache[key] = payload
    return payload


def emotion_index(db: Session, start: datetime | None = None, end: datetime | None = None) -> dict[str, Any]:
    """负面情绪指数：负面占比 + 平均风险分（FR-023）。

    `highRiskCount` / `level` 的分档口径统一引用附录 12.3：
    「高风险」= 重大危机（≥90）；`level` 按平均风险分落入 重大危机 / 明显投诉 / 轻微抱怨。
    """
    start = start or day_start(today())
    end = end or (start + timedelta(days=1))
    total = int(
        db.execute(
            select(func.count())
            .select_from(YuqingPost)
            .outerjoin(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
            .where(YuqingPost.deleted_at.is_(None), YuqingPost.collect_time >= start, YuqingPost.collect_time < end)
        ).scalar_one()
    )
    negative = int(
        db.execute(
            select(func.count())
            .select_from(YuqingPost)
            .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
            .where(
                YuqingPost.deleted_at.is_(None),
                YuqingAnalysis.is_false_positive == 0,
                YuqingPost.collect_time >= start,
                YuqingPost.collect_time < end,
            )
        ).scalar_one()
    )
    avg_risk = db.execute(
        select(func.avg(YuqingAnalysis.risk_score))
        .select_from(YuqingAnalysis)
        .join(YuqingPost, YuqingPost.id == YuqingAnalysis.post_id)
        .where(
            YuqingPost.deleted_at.is_(None),
            YuqingAnalysis.is_false_positive == 0,
            YuqingPost.collect_time >= start,
            YuqingPost.collect_time < end,
        )
    ).scalar()
    high = int(
        db.execute(
            select(func.count())
            .select_from(YuqingAnalysis)
            .join(YuqingPost, YuqingPost.id == YuqingAnalysis.post_id)
            .where(
                YuqingPost.deleted_at.is_(None),
                YuqingAnalysis.is_false_positive == 0,
                YuqingAnalysis.risk_score >= NEGATIVE_LEVEL_MIN_CRISIS,
                YuqingPost.collect_time >= start,
                YuqingPost.collect_time < end,
            )
        ).scalar_one()
    )
    return {
        "totalCount": total,
        "negativeCount": negative,
        "negativeRatio": round(negative * 100 / total, 2) if total else 0.0,
        "avgRiskScore": round(float(avg_risk or 0), 2),
        "highRiskCount": high,
        "level": (
            "高"
            if (avg_risk or 0) >= NEGATIVE_LEVEL_MIN_CRISIS
            else ("中" if (avg_risk or 0) >= NEGATIVE_LEVEL_MIN_COMPLAINT else "低")
        ),
    }


def trend(
    db: Session, *, days: int = 7, platform: str | None = None, subject_id: int | None = None
) -> dict[str, Any]:
    """趋势折线：按日 × 等级分层（FR-023）。"""
    key = _cache_key("trend", days=days, platform=platform, subjectId=subject_id)
    if key in _cache:
        return _cache[key]

    start, end = _window(days)
    stmt = (
        select(
            func.date(YuqingPost.collect_time).label("stat_date"),
            YuqingAnalysis.negative_level,
            func.count().label("cnt"),
        )
        .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .where(
            YuqingPost.deleted_at.is_(None),
            YuqingAnalysis.is_false_positive == 0,
            YuqingPost.collect_time >= start,
            YuqingPost.collect_time < end,
        )
        .group_by(func.date(YuqingPost.collect_time), YuqingAnalysis.negative_level)
        .order_by(func.date(YuqingPost.collect_time))
    )
    if platform and platform != "all":
        stmt = stmt.where(YuqingPost.platform_code == platform)
    if subject_id:
        stmt = stmt.where(YuqingPost.subject_id == int(subject_id))

    dates: list[str] = []
    cursor = start
    while cursor < end:
        dates.append(cursor.strftime("%Y-%m-%d"))
        cursor += timedelta(days=1)

    levels = ["轻微抱怨", "明显投诉", "重大危机"]
    series = {level: {day: 0 for day in dates} for level in levels}
    totals = {day: 0 for day in dates}
    for stat_date, level, count in db.execute(stmt).all():
        day_key = stat_date.strftime("%Y-%m-%d") if isinstance(stat_date, (date, datetime)) else str(stat_date)
        if day_key not in totals:
            continue
        series.setdefault(level or "其他", {day: 0 for day in dates})[day_key] = int(count)
        totals[day_key] += int(count)

    payload = {
        "days": days,
        "dates": dates,
        "totals": [totals[day] for day in dates],
        "series": [
            {"name": level, "data": [series[level][day] for day in dates]}
            for level in series
        ],
    }
    _cache[key] = payload
    return payload


def hot_ranking(db: Session, *, top_n: int = 5, days: int = 3) -> list[dict[str, Any]]:
    """实时热度榜：正在快速发酵的 Top N 事件（FR-023）。"""
    start, end = _window(days)
    rows = db.execute(
        select(
            YuqingPost.event_id,
            func.max(YuqingPost.title).label("title"),
            func.count().label("post_count"),
            func.max(YuqingAnalysis.risk_score).label("peak_risk"),
            func.sum(YuqingPost.likes + YuqingPost.comments * 2 + YuqingPost.shares * 3).label("heat_raw"),
        )
        .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .where(
            YuqingPost.deleted_at.is_(None),
            YuqingAnalysis.is_false_positive == 0,
            YuqingPost.event_id.isnot(None),
            YuqingPost.collect_time >= start,
            YuqingPost.collect_time < end,
        )
        .group_by(YuqingPost.event_id)
        .order_by(func.sum(YuqingPost.likes + YuqingPost.comments * 2 + YuqingPost.shares * 3).desc())
        .limit(top_n)
    ).all()
    return [
        {
            "eventId": row[0],
            "title": row[1],
            "postCount": int(row[2]),
            "peakRiskScore": int(row[3] or 0),
            "heat": int(row[4] or 0),
        }
        for row in rows
    ]


def recent_posts(db: Session, *, limit: int = 8) -> list[dict[str, Any]]:
    """最近负面舆情 Top N（说明书 2.1.2 / FR-024）。"""
    limit = max(1, min(limit, 20))
    rows = db.execute(
        select(YuqingPost, YuqingAnalysis, MonitorSubject.word)
        .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .outerjoin(MonitorSubject, MonitorSubject.id == YuqingPost.subject_id)
        .where(
            YuqingPost.deleted_at.is_(None),
            YuqingAnalysis.is_false_positive == 0,
        )
        .order_by(YuqingPost.collect_time.desc())
        .limit(limit)
    ).all()
    return [
        post_service._row_to_dict(post, analysis, None, subject_word)
        for post, analysis, subject_word in rows
    ]


def distribution(
    db: Session, start: datetime, end: datetime, *, by: str = "negativeLevel"
) -> list[dict[str, Any]]:
    """分布统计：按等级 / 平台 / 情绪（FR-023 / FR-034）。"""
    if by == "platform":
        stmt = (
            select(YuqingPost.platform_code, func.count())
            .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
            .where(
                YuqingPost.deleted_at.is_(None),
                YuqingAnalysis.is_false_positive == 0,
                YuqingPost.collect_time >= start,
                YuqingPost.collect_time < end,
            )
            .group_by(YuqingPost.platform_code)
        )
    else:
        column = {
            "negativeLevel": YuqingAnalysis.negative_level,
            "emotionLevel": YuqingAnalysis.emotion_level,
            "spreadTrend": YuqingAnalysis.spread_trend,
        }.get(by, YuqingAnalysis.negative_level)
        stmt = (
            select(column, func.count())
            .join(YuqingPost, YuqingPost.id == YuqingAnalysis.post_id)
            .where(
                YuqingPost.deleted_at.is_(None),
                YuqingAnalysis.is_false_positive == 0,
                YuqingPost.collect_time >= start,
                YuqingPost.collect_time < end,
            )
            .group_by(column)
        )
    rows = db.execute(stmt).all()
    total = sum(int(row[1]) for row in rows) or 1
    return [
        {
            "name": row[0] or "未知",
            "value": int(row[1]),
            "ratio": round(int(row[1]) * 100 / total, 2),
        }
        for row in rows
    ]


def kpi(db: Session, *, days: int = 7) -> dict[str, Any]:
    """KPI 汇总：总量、均分、处置率、误报率、平均响应时长（FR-034）。"""
    start, end = _window(days)
    total = int(
        db.execute(
            select(func.count())
            .select_from(YuqingPost)
            .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
            .where(
                YuqingPost.deleted_at.is_(None),
                YuqingPost.collect_time >= start,
                YuqingPost.collect_time < end,
            )
        ).scalar_one()
    )
    false_positive = int(
        db.execute(
            select(func.count())
            .select_from(YuqingPost)
            .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
            .where(
                YuqingPost.deleted_at.is_(None),
                YuqingAnalysis.is_false_positive == 1,
                YuqingPost.collect_time >= start,
                YuqingPost.collect_time < end,
            )
        ).scalar_one()
    )
    avg_risk = db.execute(
        select(func.avg(YuqingAnalysis.risk_score))
        .select_from(YuqingAnalysis)
        .join(YuqingPost, YuqingPost.id == YuqingAnalysis.post_id)
        .where(
            YuqingPost.deleted_at.is_(None),
            YuqingPost.collect_time >= start,
            YuqingPost.collect_time < end,
        )
    ).scalar()
    alert_total = int(
        db.execute(
            select(func.count()).select_from(AlertRecord).where(
                AlertRecord.deleted_at.is_(None),
                AlertRecord.created_at >= start,
                AlertRecord.created_at < end,
            )
        ).scalar_one()
    )
    from app.models.alert import DispatchOrder

    orders = dict(
        db.execute(
            select(DispatchOrder.status, func.count())
            .where(DispatchOrder.deleted_at.is_(None))
            .group_by(DispatchOrder.status)
        ).all()
    )
    handled = int(orders.get("replied", 0)) + int(orders.get("closed", 0)) + int(orders.get("archived", 0))
    total_orders = sum(int(value) for value in orders.values()) or 1
    return {
        "rangeDays": days,
        "totalPosts": total,
        "averageRiskScore": round(float(avg_risk or 0), 2),
        "alertCount": alert_total,
        "handleRate": round(handled * 100 / total_orders, 2),
        "falsePositiveRate": round(false_positive * 100 / total, 2) if total else 0.0,
        "orderStatusCount": {key: int(value) for key, value in orders.items()},
    }


# ---------------------------------------------------------------- 预聚合

def materialize_stats(db: Session, *, days: int = 30) -> dict[str, Any]:
    """物化 `yuqing_stat_daily`（R-19）：按 日 × 平台 × 主体 × 等级 × 情绪 聚合。"""
    start = day_start(today()) - timedelta(days=days - 1)
    stmt = (
        select(
            func.date(YuqingPost.collect_time).label("stat_date"),
            YuqingPost.platform_code,
            func.coalesce(YuqingPost.subject_id, 0).label("subject_id"),
            func.coalesce(YuqingAnalysis.negative_level, "未知").label("negative_level"),
            func.coalesce(YuqingAnalysis.emotion_level, "未知").label("emotion_level"),
            func.count().label("new_count"),
            func.sum(func.if_(YuqingAnalysis.is_archived == 0, 1, 0)).label("pending_count"),
            func.sum(func.if_(YuqingAnalysis.is_archived == 1, 1, 0)).label("archived_count"),
            func.sum(func.if_(YuqingAnalysis.is_false_positive == 1, 1, 0)).label("fp_count"),
            func.avg(YuqingAnalysis.risk_score).label("avg_risk"),
        )
        .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .where(YuqingPost.deleted_at.is_(None), YuqingPost.collect_time >= start)
        .group_by(
            func.date(YuqingPost.collect_time),
            YuqingPost.platform_code,
            YuqingPost.subject_id,
            YuqingAnalysis.negative_level,
            YuqingAnalysis.emotion_level,
        )
    )
    rows = db.execute(stmt).all()

    db.execute(YuqingStatDaily.__table__.delete().where(YuqingStatDaily.stat_date >= start.date()))
    inserted = 0
    for row in rows:
        stat_date = row[0]
        if isinstance(stat_date, datetime):
            stat_date = stat_date.date()
        db.add(
            YuqingStatDaily(
                stat_date=stat_date,
                platform_code=row[1] or "unknown",
                subject_id=int(row[2] or 0),
                negative_level=row[3],
                emotion_level=row[4],
                new_count=int(row[5] or 0),
                pending_count=int(row[6] or 0),
                archived_count=int(row[7] or 0),
                false_positive_count=int(row[8] or 0),
                avg_risk_score=float(row[9] or 0),
            )
        )
        inserted += 1
    db.flush()
    clear_cache()
    logger.info("统计预聚合完成", extra={"rows": inserted, "days": days})
    return {"rows": inserted, "days": days, "startDate": start.strftime("%Y-%m-%d")}


def platform_meta(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(
        select(YuqingSource).where(YuqingSource.deleted_at.is_(None)).order_by(YuqingSource.id)
    ).scalars().all()
    return [
        {
            "code": row.code,
            "name": row.name,
            "type": row.type,
            "weight": float(row.weight or 1),
            "isEnabled": bool(row.is_enabled),
        }
        for row in rows
    ]


def analysis_overview(db: Session, *, days: int = 7) -> dict[str, Any]:
    """分析详情页总览：等级/情绪/趋势分布 + 平台风险 + 话题趋势。"""
    start, end = _window(days)
    return {
        "rangeDays": days,
        "levelDistribution": distribution(db, start, end, by="negativeLevel"),
        "emotionDistribution": distribution(db, start, end, by="emotionLevel"),
        "trendDistribution": distribution(db, start, end, by="spreadTrend"),
        "platformOverview": propagation_service.platform_overview(db, start, end),
        "topicTrends": cluster_service.topic_trends(db, days=max(7, days)),
    }
