"""舆情监控列表与处置服务（FR-011 ~ FR-014、FR-017、EDGE-026/EDGE-027）。

统一「有效数据」口径：`deleted_at IS NULL AND is_false_positive = 0`（见 R-03 / C-12），
实现位于 `app/services/stats.py`，本模块按原路径再导出以保持兼容。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core import errors as E
from app.core.config import settings
from app.core.deps import CurrentUser
from app.core.logging import get_logger
from app.core.security import mask_text
from app.core.timeutil import now
from app.models.alert import AlertRecord, AlertSendLog, DispatchOrder
from app.models.keyword import MonitorSubject
from app.models.post import (
    YuqingAnalysis,
    YuqingCluster,
    YuqingFalsePositivePool,
    YuqingPost,
)
from app.models.task import AnalysisTask
from app.services import alert_service, analysis_service, dispatch_service, event_service
from app.services.stats import effective_conditions, valid_conditions

logger = get_logger(__name__)

SORT_OPTIONS = {
    "risk_desc": "风险分从高到低",
    "publish_desc": "发布时间从新到旧",
    "publish_asc": "发布时间从旧到新",
    "id_desc": "入库时间从新到旧",
}


def _latest_order_status_subquery():
    """处置状态取最新一条工单（未删除），无工单视为「待处理」。"""
    order = aliased(DispatchOrder)
    return (
        select(order.status)
        .where(order.post_id == YuqingPost.id, order.deleted_at.is_(None))
        .order_by(order.id.desc())
        .limit(1)
        .scalar_subquery()
    )


def build_query(filters: dict[str, Any]) -> Select:
    latest_status = _latest_order_status_subquery().label("dispatch_status")
    stmt = (
        select(YuqingPost, YuqingAnalysis, latest_status, MonitorSubject.word)
        .outerjoin(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .outerjoin(MonitorSubject, MonitorSubject.id == YuqingPost.subject_id)
        .where(*valid_conditions(bool(filters.get("includeFalsePositive"))))
    )
    if filters.get("startTime"):
        stmt = stmt.where(YuqingPost.collect_time >= filters["startTime"])
    if filters.get("endTime"):
        stmt = stmt.where(YuqingPost.collect_time < filters["endTime"])
    if filters.get("publishStart"):
        stmt = stmt.where(YuqingPost.publish_time >= filters["publishStart"])
    if filters.get("publishEnd"):
        stmt = stmt.where(YuqingPost.publish_time < filters["publishEnd"])
    if filters.get("platform") and filters["platform"] != "all":
        stmt = stmt.where(YuqingPost.platform_code == filters["platform"])
    if filters.get("subjectId"):
        stmt = stmt.where(YuqingPost.subject_id == int(filters["subjectId"]))
    if filters.get("negativeLevel"):
        stmt = stmt.where(YuqingAnalysis.negative_level == filters["negativeLevel"])
    if filters.get("emotionLevel"):
        stmt = stmt.where(YuqingAnalysis.emotion_level == filters["emotionLevel"])
    if filters.get("spreadTrend"):
        stmt = stmt.where(YuqingAnalysis.spread_trend == filters["spreadTrend"])
    if filters.get("riskMin") is not None:
        stmt = stmt.where(YuqingAnalysis.risk_score >= int(filters["riskMin"]))
    if filters.get("riskMax") is not None:
        stmt = stmt.where(YuqingAnalysis.risk_score <= int(filters["riskMax"]))
    if filters.get("keyword"):
        pattern = f"%{filters['keyword']}%"
        stmt = stmt.where(
            or_(
                YuqingPost.title.like(pattern),
                YuqingPost.content.like(pattern),
                YuqingPost.author.like(pattern),
            )
        )
    if filters.get("isArchived") is not None:
        stmt = stmt.where(YuqingAnalysis.is_archived == (1 if filters["isArchived"] else 0))
    if filters.get("falsePositiveOnly"):
        stmt = stmt.where(YuqingAnalysis.is_false_positive == 1)

    status = filters.get("dispatchStatus")
    if status:
        latest = _latest_order_status_subquery()
        statuses = status if isinstance(status, list) else [status]
        conds = []
        for item in statuses:
            if item == "pending":
                conds.append(or_(latest.is_(None), latest == "pending"))
            else:
                conds.append(latest == item)
        stmt = stmt.where(or_(*conds))
    return stmt


def list_posts(
    db: Session,
    filters: dict[str, Any],
    *,
    page: int = 1,
    page_size: int = 20,
    cursor: str | None = None,
    sort: str = "risk_desc",
) -> dict[str, Any]:
    """列表查询：游标分页（默认按风险分倒序）或页码分页。"""
    stmt = build_query(filters)

    if sort == "risk_desc":
        stmt = stmt.order_by(YuqingAnalysis.risk_score.desc(), YuqingPost.id.desc())
        keyset_column = (YuqingAnalysis.risk_score, YuqingPost.id)
    elif sort == "publish_asc":
        stmt = stmt.order_by(YuqingPost.publish_time.asc(), YuqingPost.id.asc())
        keyset_column = (YuqingPost.publish_time, YuqingPost.id)
    elif sort == "id_desc":
        stmt = stmt.order_by(YuqingPost.id.desc())
        keyset_column = (YuqingPost.id,)
    else:
        stmt = stmt.order_by(YuqingPost.publish_time.desc(), YuqingPost.id.desc())
        keyset_column = (YuqingPost.publish_time, YuqingPost.id)

    if cursor:
        parsed = _parse_cursor(cursor)
        if parsed:
            stmt = _apply_keyset(stmt, keyset_column, parsed, sort)

    limit = page_size + 1 if cursor else page_size
    offset = 0 if cursor else (page - 1) * page_size
    rows = db.execute(stmt.offset(offset).limit(limit)).all()

    has_more = False
    if cursor and len(rows) > page_size:
        rows = rows[:page_size]
        has_more = True

    items = [row_to_dict(*row) for row in rows]
    total = 0
    next_cursor = None
    if not cursor:
        count_stmt = select(func.count()).select_from(build_query(filters).subquery())
        total = int(db.execute(count_stmt).scalar_one())
    elif items and has_more:
        next_cursor = _make_cursor(items[-1], sort)

    return {
        "items": items,
        "total": total,
        "cursor": next_cursor,
        "hasMore": has_more,
    }


def _make_cursor(item: dict[str, Any], sort: str) -> str:
    if sort == "risk_desc":
        return f"{item.get('riskScore') or 0}:{item['id']}"
    if sort == "id_desc":
        return str(item["id"])
    if sort == "publish_asc":
        return f"{item.get('publishTime') or ''}|{item['id']}"
    return f"{item.get('publishTime') or ''}|{item['id']}"


def _parse_cursor(cursor: str) -> list[str] | None:
    if not cursor:
        return None
    return cursor.split("|") if "|" in cursor else cursor.split(":")


def _apply_keyset(stmt: Select, keyset_column: tuple, parsed: list[str], sort: str) -> Select:
    try:
        if sort == "id_desc":
            return stmt.where(YuqingPost.id < int(parsed[0]))
        if sort == "risk_desc":
            risk, last_id = int(parsed[0] or 0), int(parsed[1])
            return stmt.where(
                or_(
                    YuqingAnalysis.risk_score < risk,
                    and_(YuqingAnalysis.risk_score == risk, YuqingPost.id < last_id),
                )
            )
        from app.core.timeutil import parse_datetime

        last_time, last_id = parse_datetime(parsed[0]), int(parsed[1])
        if last_time is None:
            return stmt
        if sort == "publish_asc":
            return stmt.where(
                or_(
                    YuqingPost.publish_time > last_time,
                    and_(YuqingPost.publish_time == last_time, YuqingPost.id > last_id),
                )
            )
        return stmt.where(
            or_(
                YuqingPost.publish_time < last_time,
                and_(YuqingPost.publish_time == last_time, YuqingPost.id < last_id),
            )
        )
    except (IndexError, ValueError):
        return stmt


def row_to_dict(
    post: YuqingPost,
    analysis: YuqingAnalysis | None,
    dispatch_status: str | None,
    subject_word: str | None,
) -> dict[str, Any]:
    return {
        "id": post.id,
        "eventId": post.event_id,
        "title": post.title,
        "content": post.content[:300],
        "author": post.author,
        "platformCode": post.platform_code,
        "url": post.url,
        "publishTime": post.publish_time.strftime("%Y-%m-%d %H:%M:%S") if post.publish_time else None,
        "collectTime": post.collect_time.strftime("%Y-%m-%d %H:%M:%S") if post.collect_time else None,
        "likes": post.likes,
        "comments": post.comments,
        "shares": post.shares,
        "subjectId": post.subject_id,
        "subjectWord": subject_word,
        "matchedWords": [w for w in (post.matched_words or "").split(",") if w],
        "sourceType": post.source_type,
        "riskScore": analysis.risk_score if analysis else None,
        "negativeLevel": analysis.negative_level if analysis else None,
        "isNegative": (not analysis_service.is_non_negative(analysis)) if analysis else None,
        "emotionLevel": analysis.emotion_level if analysis else None,
        "negativeSummary": analysis.negative_summary if analysis else None,
        "spreadTrend": analysis.spread_trend if analysis else None,
        "polarity": analysis.polarity if analysis else None,
        "modelVersion": analysis.model_version if analysis else None,
        "isFalsePositive": bool(analysis.is_false_positive) if analysis else False,
        "isArchived": bool(analysis.is_archived) if analysis else False,
        "dispatchStatus": dispatch_status or "pending",
        "analysisMissing": analysis is None,
    }


def _detail_orders(db: Session, post_id: int) -> list[dict[str, Any]]:
    """详情页派单记录：按 id 倒序，只取未软删的。"""
    orders = db.execute(
        select(DispatchOrder)
        .where(DispatchOrder.post_id == post_id, DispatchOrder.deleted_at.is_(None))
        .order_by(DispatchOrder.id.desc())
    ).scalars().all()
    return [
        {
            "id": order.id,
            "orderNo": order.order_no,
            "dept": order.dept,
            "assigneeId": order.assignee_id,
            "status": order.status,
            "statusName": dispatch_service.STATUS_NAMES.get(order.status, order.status),
            "priority": order.priority,
            "remark": order.remark,
            "createdAt": order.created_at.strftime("%Y-%m-%d %H:%M:%S") if order.created_at else None,
        }
        for order in orders
    ]


def _detail_alerts(db: Session, post_id: int) -> list[dict[str, Any]]:
    """详情页预警记录 + 下发日志；日志按 alertId 归组，用一次 IN 查询取回（避免逐条查）。"""
    alerts = db.execute(
        select(AlertRecord)
        .where(AlertRecord.post_id == post_id, AlertRecord.deleted_at.is_(None))
        .order_by(AlertRecord.id.desc())
    ).scalars().all()
    alert_ids = [alert.id for alert in alerts]
    send_logs = (
        db.execute(
            select(AlertSendLog)
            .where(AlertSendLog.alert_id.in_(alert_ids))
            .order_by(AlertSendLog.id)
        ).scalars().all()
        if alert_ids
        else []
    )
    logs_by_alert: dict[int, list[dict[str, Any]]] = {}
    for log in send_logs:
        logs_by_alert.setdefault(log.alert_id, []).append(
            {
                "channel": log.channel,
                "target": mask_text(log.target or ""),
                "status": log.status,
                "isSimulated": bool(log.is_simulated),
                "createdAt": log.created_at.strftime("%Y-%m-%d %H:%M:%S") if log.created_at else None,
            }
        )
    return [
        {
            "id": alert.id,
            "level": alert.level,
            "riskScore": alert.risk_score,
            "status": alert.status,
            "channels": [c for c in (alert.channels or "").split(",") if c],
            "silentUntil": alert.silent_until.strftime("%Y-%m-%d %H:%M:%S") if alert.silent_until else None,
            "revokeReason": alert.revoke_reason,
            "notifications": logs_by_alert.get(alert.id, []),
        }
        for alert in alerts
    ]


def _detail_cluster(db: Session, analysis: YuqingAnalysis | None) -> dict[str, Any] | None:
    """详情页所属聚类摘要；未聚类时返回 None。"""
    cluster_id = analysis.cluster_id if analysis else None
    if not cluster_id:
        return None
    cluster = db.execute(
        select(YuqingCluster).where(YuqingCluster.id == cluster_id).limit(1)
    ).scalar_one_or_none()
    if cluster is None:
        return None
    return {
        "id": cluster.id,
        "name": cluster.name,
        "keywords": cluster.keywords,
        "heat": float(cluster.heat or 0),
        "trend": cluster.trend,
    }


def get_post_detail(db: Session, post_id: int) -> dict[str, Any]:
    latest_status = _latest_order_status_subquery().label("dispatch_status")
    row = db.execute(
        select(YuqingPost, YuqingAnalysis, latest_status, MonitorSubject.word)
        .outerjoin(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .outerjoin(MonitorSubject, MonitorSubject.id == YuqingPost.subject_id)
        .where(YuqingPost.id == post_id, YuqingPost.deleted_at.is_(None))
    ).first()
    if row is None:
        raise E.not_found("舆情不存在或已被删除")

    post, analysis, dispatch_status, subject_word = row
    data = row_to_dict(post, analysis, dispatch_status, subject_word)
    if analysis is not None:
        # 详情需要打分明细（riskDimensions / signals / spreadScore / dispatchSuggestion）。
        # 列表接口保持轻量，不把这些重字段塞进 row_to_dict。
        data.update(analysis_service.analysis_to_dict(analysis))
    data["content"] = post.content

    data["orders"] = _detail_orders(db, post_id)
    data["alerts"] = _detail_alerts(db, post_id)
    if post.event_id:
        data["event"] = event_service.event_summary(db, post.event_id)
    data["cluster"] = _detail_cluster(db, analysis)
    return data


# ---------------------------------------------------------------- 状态流转与处置


ALLOWED_POST_STATUS = {"processing", "replied", "ignored", "pending", "closed"}


def update_status(
    db: Session, post_id: int, status: str, user: CurrentUser, remark: str | None = None
) -> dict[str, Any]:
    """舆情处置状态流转：有工单则流转工单，无工单则自动建单后流转。"""
    post = db.get(YuqingPost, post_id)
    if post is None or post.deleted_at is not None:
        raise E.not_found("舆情不存在")
    if status not in ALLOWED_POST_STATUS:
        raise E.param_invalid(f"状态只能为 {'/'.join(sorted(ALLOWED_POST_STATUS))}")

    order = db.execute(
        select(DispatchOrder)
        .where(DispatchOrder.post_id == post_id, DispatchOrder.deleted_at.is_(None))
        .order_by(DispatchOrder.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if order is None:
        if status == "pending":
            return {"postId": post_id, "dispatchStatus": "pending"}
        subject = db.get(MonitorSubject, post.subject_id) if post.subject_id else None
        result = dispatch_service.create_orders(
            db,
            post_ids=[post_id],
            dept=(subject.owner_dept if subject and subject.owner_dept else user.dept or "未指派部门"),
            assignee_id=user.id,
            remark=remark or "由舆情列表快捷处置自动建单",
            user=user,
        )
        if not result["orderIds"]:
            raise E.conflict("自动建单失败：" + "; ".join(item["reason"] for item in result["failedItems"]))
        order = db.get(DispatchOrder, result["orderIds"][0])

    order = dispatch_service.update_status(db, order.id, status, user, remark)
    return {"postId": post_id, "orderId": order.id, "dispatchStatus": order.status}


def batch_action(db: Session, action: str, post_ids: list[int], payload: dict[str, Any], user: CurrentUser) -> dict[str, Any]:
    """批量操作：逐条结果返回（EDGE-008）。"""
    if not post_ids:
        raise E.param_invalid("请至少选择一条舆情")
    if len(post_ids) > settings.BATCH_MAX_IDS:
        raise E.param_invalid(f"单次批量操作最多 {settings.BATCH_MAX_IDS} 条，请分批处理")

    if action == "dispatch":
        return dispatch_service.create_orders(
            db,
            post_ids=post_ids,
            dept=payload.get("dept") or "未指派部门",
            assignee_id=payload.get("assigneeId"),
            priority=payload.get("priority", "normal"),
            remark=payload.get("remark"),
            user=user,
        )

    success_ids: list[int] = []
    failed: list[dict[str, Any]] = []
    for post_id in post_ids:
        try:
            if action == "ignore":
                update_status(db, int(post_id), "ignored", user, payload.get("remark") or "批量忽略")
            elif action == "delete":
                soft_delete(db, int(post_id), user)
            elif action == "restore":
                restore(db, int(post_id), user)
            elif action == "false-positive":
                mark_false_positive(db, int(post_id), user, payload.get("reason"))
            elif action == "revoke-false-positive":
                revoke_false_positive(db, int(post_id), user)
            elif action == "archive":
                order = db.execute(
                    select(DispatchOrder)
                    .where(DispatchOrder.post_id == int(post_id), DispatchOrder.deleted_at.is_(None))
                    .order_by(DispatchOrder.id.desc())
                    .limit(1)
                ).scalar_one_or_none()
                if order is None:
                    raise E.state_conflict("该舆情没有可归档的工单")
                dispatch_service.archive_order(db, order.id, user)
            else:
                raise E.param_invalid(f"不支持的批量操作：{action}")
            success_ids.append(int(post_id))
        except E.BizError as exc:
            failed.append({"id": int(post_id), "reason": exc.message})
    db.flush()
    return {"successIds": success_ids, "failedItems": failed, "action": action}


def soft_delete(db: Session, post_id: int, user: CurrentUser) -> None:
    post = db.get(YuqingPost, post_id)
    if post is None or post.deleted_at is not None:
        raise E.not_found("舆情不存在或已删除")
    post.deleted_at = now()


def restore(db: Session, post_id: int, user: CurrentUser) -> None:
    post = db.get(YuqingPost, post_id)
    if post is None:
        raise E.not_found("舆情不存在")
    if post.deleted_at is None:
        raise E.state_conflict("该舆情未被删除，无需恢复")
    post.deleted_at = None


def list_recycle(db: Session, page: int = 1, page_size: int = 20) -> tuple[list[dict[str, Any]], int]:
    stmt = (
        select(YuqingPost)
        .where(YuqingPost.deleted_at.isnot(None))
        .order_by(YuqingPost.deleted_at.desc())
    )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.offset((page - 1) * page_size).limit(page_size)).scalars().all()
    return (
        [
            {
                "id": row.id,
                "title": row.title,
                "platformCode": row.platform_code,
                "matchedWords": [w for w in (row.matched_words or "").split(",") if w],
                "deletedAt": row.deleted_at.strftime("%Y-%m-%d %H:%M:%S") if row.deleted_at else None,
            }
            for row in rows
        ],
        int(total),
    )


def mark_false_positive(db: Session, post_id: int, user: CurrentUser, reason: str | None = None) -> dict[str, Any]:
    """标记误报：不计入统计、预警撤回、进入反馈池、工单置误报（EDGE-027）。"""
    post = db.get(YuqingPost, post_id)
    if post is None or post.deleted_at is not None:
        raise E.not_found("舆情不存在")
    analysis = db.execute(
        select(YuqingAnalysis).where(YuqingAnalysis.post_id == post_id)
    ).scalar_one_or_none()
    if analysis is None:
        raise E.conflict("该舆情尚未完成分析，无法标记误报")
    if analysis.is_false_positive:
        raise E.state_conflict("该舆情已被标记为误报")

    analysis.is_false_positive = 1
    analysis.false_positive_by = user.id
    analysis.false_positive_at = now()

    db.add(
        YuqingFalsePositivePool(
            post_id=post_id,
            analysis_id=analysis.id,
            marked_by=user.id,
            marked_at=now(),
            reason=reason,
        )
    )
    revoked = alert_service.revoke_by_post(db, post_id, reason or "被人工标记为误报")
    dispatch_service.mark_false_positive_order(db, post_id, user)
    db.flush()
    return {"postId": post_id, "revokedAlerts": revoked}


def revoke_false_positive(db: Session, post_id: int, user: CurrentUser) -> dict[str, Any]:
    """撤销误报：恢复统计口径（FR-014）。"""
    post = db.get(YuqingPost, post_id)
    if post is None or post.deleted_at is not None:
        raise E.not_found("舆情不存在")
    analysis = db.execute(
        select(YuqingAnalysis).where(YuqingAnalysis.post_id == post_id)
    ).scalar_one_or_none()
    if analysis is None or not analysis.is_false_positive:
        raise E.state_conflict("该舆情不是误报，无需撤销")

    analysis.is_false_positive = 0
    analysis.false_positive_by = None
    analysis.false_positive_at = None

    pool_rows = db.execute(
        select(YuqingFalsePositivePool).where(
            YuqingFalsePositivePool.post_id == post_id,
            YuqingFalsePositivePool.revoked_at.is_(None),
        )
    ).scalars().all()
    for row in pool_rows:
        row.revoked_at = now()

    db.flush()
    return {"postId": post_id, "revoked": len(pool_rows)}


def reanalyze(db: Session, post_id: int, use_llm: bool = True) -> dict[str, Any]:
    """重新分析单条舆情（用于灵敏度调整或模型切换后重算）。"""
    from app.services.collect_service import _source_weight
    from app.services.matcher import get_matcher

    post = db.get(YuqingPost, post_id)
    if post is None or post.deleted_at is not None:
        raise E.not_found("舆情不存在")
    matcher = get_matcher(db)
    # v1.27：评论是独立审核通道，重算也必须带上，否则评论面风险会被漏掉
    match = matcher.match(post.title, post.content, post.comments_text)
    analysis = analysis_service.analyze(
        db, post, match,
        platform_weight=_source_weight(db, post.platform_code),
        use_llm=use_llm,
    )
    db.flush()
    return analysis_service.analysis_to_dict(analysis) or {}


def batch_reanalyze(db: Session, *, limit: int = 500, use_llm: bool = False) -> dict[str, Any]:
    """批量重算分析结果（供模型热切换后回填）。"""
    post_ids = db.execute(
        select(YuqingPost.id)
        .outerjoin(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .where(YuqingPost.deleted_at.is_(None), YuqingAnalysis.id.is_(None))
        .limit(limit)
    ).scalars().all()
    done = 0
    for post_id in post_ids:
        try:
            reanalyze(db, post_id, use_llm=use_llm)
            done += 1
        except E.BizError:
            continue
    return {"scanned": len(post_ids), "analyzed": done}


def overview_cards(db: Session, start, end) -> dict[str, Any]:
    """概览卡片：今日新增 / 待处理 / 已处理 / 已忽略 / 误报（FR-023）。"""
    base = (
        select(func.count())
        .select_from(YuqingPost)
        .outerjoin(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .where(YuqingPost.deleted_at.is_(None), YuqingPost.collect_time >= start, YuqingPost.collect_time < end)
    )
    new_count = int(db.execute(base).scalar_one())
    invalid = int(db.execute(base.where(YuqingAnalysis.is_false_positive == 1)).scalar_one())
    pending = int(db.execute(base.where(YuqingAnalysis.is_archived == 0)).scalar_one())
    archived = int(db.execute(base.where(YuqingAnalysis.is_archived == 1)).scalar_one())

    order_counts = dict(
        db.execute(
            select(DispatchOrder.status, func.count())
            .where(DispatchOrder.deleted_at.is_(None))
            .group_by(DispatchOrder.status)
        ).all()
    )
    return {
        "newCount": new_count,
        "pendingCount": pending,
        "handledCount": int(order_counts.get("replied", 0)) + int(order_counts.get("closed", 0)),
        "archivedCount": archived,
        "ignoredCount": int(order_counts.get("ignored", 0)),
        "falsePositiveCount": invalid,
        "dispatchStatusCount": {k: int(v) for k, v in order_counts.items()},
    }


def cluster_options(db: Session, start, end) -> list[dict[str, Any]]:
    rows = db.execute(
        select(YuqingCluster)
        .where(YuqingCluster.deleted_at.is_(None), YuqingCluster.window_end >= start)
        .order_by(YuqingCluster.heat.desc())
        .limit(50)
    ).scalars().all()
    return [
        {"id": row.id, "name": row.name, "heat": float(row.heat or 0), "sampleCount": row.sample_count}
        for row in rows
    ]


def has_analysis_task(db: Session, task_type: str) -> bool:
    return bool(
        db.execute(
            select(func.count())
            .select_from(AnalysisTask)
            .where(AnalysisTask.type == task_type, AnalysisTask.status.in_(["queued", "running"]))
        ).scalar_one()
    )


__all__ = [
    "list_posts", "get_post_detail", "update_status", "batch_action", "soft_delete",
    "restore", "list_recycle", "mark_false_positive", "revoke_false_positive",
    "reanalyze", "batch_reanalyze", "overview_cards", "cluster_options",
    "build_query", "valid_conditions", "effective_conditions", "row_to_dict", "exists",
    "SORT_OPTIONS",
]
