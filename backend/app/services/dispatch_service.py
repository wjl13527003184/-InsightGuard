"""派单、归档与复盘服务（FR-043 / FR-044 / FR-045 / EDGE-033）。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.core import errors as E
from app.core.deps import CurrentUser
from app.core.logging import get_logger
from app.core.timeutil import now
from app.models.alert import AlertRecord, DispatchOrder, DispatchTimeline
from app.models.post import YuqingAnalysis, YuqingPost
from app.models.system import SysUser

logger = get_logger(__name__)

STATUS_FLOW: dict[str, set[str]] = {
    "pending": {"accepted", "processing", "replied", "ignored", "closed"},
    "accepted": {"processing", "replied", "ignored", "closed"},
    "processing": {"replied", "ignored", "closed"},
    "replied": {"closed", "archived", "processing"},
    "ignored": {"archived", "processing"},
    "closed": {"archived", "processing"},
    "archived": set(),
    "false_positive": set(),
}
STATUS_NAMES = {
    "pending": "待处理", "accepted": "已接单", "processing": "处理中", "replied": "已回复",
    "ignored": "已忽略", "closed": "已关闭", "archived": "已归档", "false_positive": "误报",
}


def _gen_order_no(db: Session) -> str:
    """生成当日派单号：取当日已有最大序号 +1。

    不能用 `count + 1`：一旦当日有工单被删除（或批量派单中途失败回滚），
    计数会回退到已占用的序号，触发 `dispatch_order.order_no` 唯一索引冲突。
    """
    prefix = now().strftime("DP%Y%m%d")
    last = db.execute(
        select(DispatchOrder.order_no)
        .where(DispatchOrder.order_no.like(f"{prefix}%"))
        .order_by(DispatchOrder.order_no.desc())
        .limit(1)
    ).scalar_one_or_none()
    suffix = last[len(prefix):] if last else ""
    seq = int(suffix) + 1 if suffix.isdigit() else 1
    return f"{prefix}{seq:04d}"


def _add_timeline(
    db: Session, order: DispatchOrder, action: str, from_status: str | None,
    to_status: str | None, user: CurrentUser | None, remark: str | None = None,
) -> None:
    db.add(
        DispatchTimeline(
            order_id=order.id,
            action=action,
            from_status=from_status,
            to_status=to_status,
            operator_id=user.id if user else None,
            operator_name=(user.nickname or user.username) if user else "system",
            remark=remark,
        )
    )


def create_orders(
    db: Session,
    *,
    post_ids: list[int],
    dept: str,
    assignee_id: int | None,
    priority: str = "normal",
    remark: str | None = None,
    user: CurrentUser | None = None,
    keep_existing: bool = True,
) -> dict[str, Any]:
    """批量派单；返回逐条结果（EDGE-008）。"""
    if not post_ids:
        raise E.param_invalid("请至少选择一条舆情")
    if assignee_id:
        assignee = db.get(SysUser, int(assignee_id))
        if assignee is None or assignee.deleted_at is not None:
            raise E.param_invalid("处置人不存在")
    if priority not in {"low", "normal", "high"}:
        raise E.param_invalid("priority 只能为 low / normal / high")

    success_ids: list[int] = []
    failed: list[dict[str, Any]] = []
    created: list[int] = []

    for post_id in post_ids:
        post = db.get(YuqingPost, int(post_id))
        if post is None or post.deleted_at is not None:
            failed.append({"id": post_id, "reason": "舆情不存在或已删除"})
            continue
        existing = db.execute(
            select(DispatchOrder).where(
                DispatchOrder.post_id == post.id,
                DispatchOrder.deleted_at.is_(None),
                # 终态（归档/忽略/关闭/误报）不阻塞再次派单：误报是终态而非「进行中」，
                # 否则被标过误报的舆情会永久无法重新派单（operator 也无权操作他人工单）。
                DispatchOrder.status.notin_(["archived", "ignored", "closed", "false_positive"]),
            )
        ).scalar_one_or_none()
        if existing is not None and keep_existing:
            failed.append({"id": post_id, "reason": f"已存在进行中的工单 {existing.order_no}"})
            continue

        analysis = db.execute(
            select(YuqingAnalysis).where(YuqingAnalysis.post_id == post.id)
        ).scalar_one_or_none()
        target_dept = dept or "未指派部门"
        order = DispatchOrder(
            order_no=_gen_order_no(db),
            post_id=post.id,
            event_id=post.event_id,
            dept=target_dept,
            assignee_id=int(assignee_id) if assignee_id else None,
            assigner_id=user.id if user else None,
            status="pending",
            priority=priority,
            remark=remark,
            dispatch_suggestion=(analysis.dispatch_suggestion if analysis else None)
            or (analysis.negative_summary if analysis else None),
        )
        db.add(order)
        db.flush()
        _add_timeline(db, order, "create", None, "pending", user, remark or f"派单至 {target_dept}")
        created.append(order.id)
        success_ids.append(post.id)

    db.flush()
    return {"successIds": success_ids, "failedItems": failed, "orderIds": created}


def list_orders(
    db: Session,
    filters: dict[str, Any],
    page: int = 1,
    page_size: int = 20,
    user: CurrentUser | None = None,
) -> tuple[list[dict[str, Any]], int]:
    assignee = aliased(SysUser)
    stmt = (
        select(DispatchOrder, YuqingPost, assignee.nickname, assignee.username, YuqingAnalysis)
        .outerjoin(YuqingPost, YuqingPost.id == DispatchOrder.post_id)
        .outerjoin(assignee, assignee.id == DispatchOrder.assignee_id)
        .outerjoin(YuqingAnalysis, YuqingAnalysis.post_id == DispatchOrder.post_id)
        .where(DispatchOrder.deleted_at.is_(None))
    )
    # EDGE-033：处置人默认只能看到自己的工单，除非显式查看部门范围
    if filters.get("assigneeId"):
        stmt = stmt.where(DispatchOrder.assignee_id == int(filters["assigneeId"]))
    elif filters.get("mine") and user is not None and not user.is_super:
        stmt = stmt.where(DispatchOrder.assignee_id == user.id)
    if filters.get("dept"):
        stmt = stmt.where(DispatchOrder.dept == filters["dept"])
    if filters.get("status"):
        statuses = filters["status"] if isinstance(filters["status"], list) else [filters["status"]]
        stmt = stmt.where(DispatchOrder.status.in_(statuses))
    if filters.get("keyword"):
        stmt = stmt.where(YuqingPost.title.like(f"%{filters['keyword']}%"))
    if filters.get("startTime"):
        stmt = stmt.where(DispatchOrder.created_at >= filters["startTime"])
    if filters.get("endTime"):
        stmt = stmt.where(DispatchOrder.created_at < filters["endTime"])

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(DispatchOrder.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    items = [
        {
            "id": order.id,
            "orderNo": order.order_no,
            "postId": order.post_id,
            "eventId": order.event_id,
            "dept": order.dept,
            "assigneeId": order.assignee_id,
            "assigneeName": assignee_nickname or assignee_username,
            "status": order.status,
            "statusName": STATUS_NAMES.get(order.status, order.status),
            "priority": order.priority,
            "remark": order.remark,
            "dispatchSuggestion": order.dispatch_suggestion,
            "acceptedAt": order.accepted_at.strftime("%Y-%m-%d %H:%M:%S") if order.accepted_at else None,
            "repliedAt": order.replied_at.strftime("%Y-%m-%d %H:%M:%S") if order.replied_at else None,
            "archivedAt": order.archived_at.strftime("%Y-%m-%d %H:%M:%S") if order.archived_at else None,
            "createdAt": order.created_at.strftime("%Y-%m-%d %H:%M:%S") if order.created_at else None,
            "postTitle": post.title if post else None,
            "platformCode": post.platform_code if post else None,
            "publishTime": post.publish_time.strftime("%Y-%m-%d %H:%M:%S") if post and post.publish_time else None,
            "riskScore": analysis.risk_score if analysis else None,
            "negativeLevel": analysis.negative_level if analysis else None,
            "emotionLevel": analysis.emotion_level if analysis else None,
            "negativeSummary": analysis.negative_summary if analysis else None,
            "version": order.version,
        }
        for order, post, assignee_nickname, assignee_username, analysis in rows
    ]
    return items, int(total)


def _check_scope(db: Session, order: DispatchOrder, user: CurrentUser) -> None:
    if user.is_super or "analyst" in user.roles:
        return
    if order.assignee_id == user.id:
        return
    if order.assigner_id == user.id:
        return
    if user.dept and order.dept == user.dept:
        return
    raise E.data_scope_forbidden("只能操作本人、本人创建或本部门的工单")


def get_order(db: Session, order_id: int, user: CurrentUser) -> DispatchOrder:
    order = db.get(DispatchOrder, order_id)
    if order is None or order.deleted_at is not None:
        raise E.not_found("工单不存在")
    _check_scope(db, order, user)
    return order


def update_status(
    db: Session, order_id: int, status: str, user: CurrentUser,
    remark: str | None = None, version: int | None = None,
) -> DispatchOrder:
    order = get_order(db, order_id, user)
    if version is not None and order.version != int(version):
        raise E.version_conflict()
    if status not in STATUS_FLOW:
        raise E.param_invalid(f"未知状态：{status}")
    allowed = STATUS_FLOW.get(order.status, set())
    if status not in allowed:
        raise E.state_conflict(
            f"工单当前状态为「{STATUS_NAMES.get(order.status, order.status)}」，"
            f"不允许流转为「{STATUS_NAMES.get(status, status)}」"
        )
    previous = order.status
    order.status = status
    order.version = (order.version or 1) + 1
    if status == "accepted":
        order.accepted_at = order.accepted_at or now()
    elif status == "replied":
        order.replied_at = now()
    elif status == "closed":
        order.closed_at = now()
    elif status == "archived":
        order.archived_at = now()
    if remark:
        order.remark = remark[:512]
    _add_timeline(db, order, f"update:{status}", previous, status, user, remark)

    analysis = db.execute(
        select(YuqingAnalysis).where(YuqingAnalysis.post_id == order.post_id)
    ).scalar_one_or_none()
    if analysis is not None:
        analysis.is_archived = 1 if status == "archived" else analysis.is_archived
    db.flush()
    return order


def archive_order(db: Session, order_id: int, user: CurrentUser, remark: str | None = None) -> DispatchOrder:
    order = get_order(db, order_id, user)
    if order.status not in {"replied", "ignored", "closed"}:
        raise E.state_conflict("仅「已回复 / 已忽略 / 已关闭」的工单可以归档")
    previous = order.status
    order.status = "archived"
    order.archived_at = now()
    order.version = (order.version or 1) + 1
    _add_timeline(db, order, "archive", previous, "archived", user, remark or "归档")
    analysis = db.execute(
        select(YuqingAnalysis).where(YuqingAnalysis.post_id == order.post_id)
    ).scalar_one_or_none()
    if analysis is not None:
        analysis.is_archived = 1
    db.flush()
    return order


def mark_false_positive_order(db: Session, post_id: int, user: CurrentUser) -> None:
    """误报时同步置工单状态（EDGE-027）。"""
    orders = db.execute(
        select(DispatchOrder).where(
            DispatchOrder.post_id == post_id,
            DispatchOrder.deleted_at.is_(None),
            DispatchOrder.status.notin_(["archived", "false_positive"]),
        )
    ).scalars().all()
    for order in orders:
        previous = order.status
        order.status = "false_positive"
        order.version = (order.version or 1) + 1
        _add_timeline(db, order, "false-positive", previous, "false_positive", user, "舆情被标记为误报")


def timeline(db: Session, order_id: int, user: CurrentUser) -> list[dict[str, Any]]:
    get_order(db, order_id, user)
    rows = db.execute(
        select(DispatchTimeline)
        .where(DispatchTimeline.order_id == order_id)
        .order_by(DispatchTimeline.id)
    ).scalars().all()
    return [
        {
            "id": row.id,
            "action": row.action,
            "fromStatus": row.from_status,
            "toStatus": row.to_status,
            "operatorId": row.operator_id,
            "operatorName": row.operator_name,
            "remark": row.remark,
            "createdAt": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else None,
        }
        for row in rows
    ]


def list_archives(
    db: Session, filters: dict[str, Any], page: int = 1, page_size: int = 20
) -> tuple[list[dict[str, Any]], int]:
    filters = {**filters, "status": ["archived"]}
    return list_orders(db, filters, page, page_size)


def _review_timeline(
    posts: list[YuqingPost], alerts: list[AlertRecord], orders: list[DispatchOrder]
) -> list[dict[str, Any]]:
    """把舆情、预警、派单/回复/归档拍平成一条按时间排序的事件流。"""
    timeline: list[dict[str, Any]] = []
    for post in posts:
        timeline.append({
            "type": "post", "time": post.publish_time.strftime("%Y-%m-%d %H:%M:%S") if post.publish_time else None,
            "title": f"平台「{post.platform_code}」新增舆情", "detail": (post.title or post.content)[:80],
        })
    for alert in alerts:
        timeline.append({
            "type": "alert", "time": alert.created_at.strftime("%Y-%m-%d %H:%M:%S") if alert.created_at else None,
            "title": f"触发 {alert.level} 级预警（风险分 {alert.risk_score}）",
            "detail": f"渠道：{alert.channels}，状态：{STATUS_NAMES.get(alert.status, alert.status)}",
        })
    for order in orders:
        timeline.append({
            "type": "dispatch", "time": order.created_at.strftime("%Y-%m-%d %H:%M:%S") if order.created_at else None,
            "title": f"派单至 {order.dept}（{order.order_no}）", "detail": order.remark or "",
        })
        if order.replied_at:
            timeline.append({
                "type": "reply", "time": order.replied_at.strftime("%Y-%m-%d %H:%M:%S"),
                "title": "处置完成并回复", "detail": order.remark or "",
            })
        if order.archived_at:
            timeline.append({
                "type": "archive", "time": order.archived_at.strftime("%Y-%m-%d %H:%M:%S"),
                "title": "工单归档", "detail": "",
            })
    timeline.sort(key=lambda item: item["time"] or "")
    return timeline


def _response_duration(orders: list[DispatchOrder], first_seen: datetime | None) -> dict[str, Any] | None:
    """首个回复时间 - 首次出现时间；没有回复则不产出（避免把「未处置」算成 0 耗时）。"""
    reply_times = [order.replied_at for order in orders if order.replied_at]
    if not reply_times:
        return None
    delta: timedelta = min(reply_times) - (first_seen or now())
    seconds = int(delta.total_seconds())
    return {"seconds": seconds, "text": f"{seconds // 3600}小时{seconds % 3600 // 60}分钟"}


def _channel_effect(send_logs: list[Any]) -> dict[str, dict[str, int]]:
    """按渠道汇总发送效果（总数 / 成功 / 失败 / 模拟）。"""
    stats: dict[str, dict[str, int]] = {}
    for log in send_logs:
        stat = stats.setdefault(log.channel, {"total": 0, "success": 0, "failed": 0, "simulated": 0})
        stat["total"] += 1
        stat["success"] += 1 if log.status == "success" else 0
        stat["failed"] += 1 if log.status == "failed" else 0
        stat["simulated"] += 1 if log.is_simulated else 0
    return stats


def review(db: Session, event_id: str) -> dict[str, Any]:
    """事件复盘视图：时间线、处置耗时、通知渠道效果（FR-045）。"""
    posts = db.execute(
        select(YuqingPost).where(YuqingPost.event_id == event_id, YuqingPost.deleted_at.is_(None))
        .order_by(YuqingPost.publish_time)
    ).scalars().all()
    if not posts:
        return {
            "eventId": event_id, "postCount": 0, "timeline": [],
            "note": "暂无数据（事件可能尚未生成或已被删除）",
        }

    post_ids = [post.id for post in posts]
    orders = db.execute(
        select(DispatchOrder).where(
            DispatchOrder.post_id.in_(post_ids), DispatchOrder.deleted_at.is_(None)
        ).order_by(DispatchOrder.id)
    ).scalars().all()
    alerts = db.execute(
        select(AlertRecord).where(
            AlertRecord.post_id.in_(post_ids), AlertRecord.deleted_at.is_(None)
        ).order_by(AlertRecord.id)
    ).scalars().all()

    from app.models.alert import AlertSendLog

    send_logs = db.execute(
        select(AlertSendLog).where(AlertSendLog.alert_id.in_([a.id for a in alerts] or [0]))
    ).scalars().all()

    first_seen = min((post.publish_time or post.collect_time) for post in posts)
    closed = [order.archived_at for order in orders if order.archived_at]
    return {
        "eventId": event_id,
        "postCount": len(posts),
        "platforms": sorted({post.platform_code for post in posts}),
        "alertCount": len(alerts),
        "orderCount": len(orders),
        "firstSeenAt": first_seen.strftime("%Y-%m-%d %H:%M:%S") if first_seen else None,
        "archivedAt": max(closed).strftime("%Y-%m-%d %H:%M:%S") if closed else None,
        "responseDuration": _response_duration(orders, first_seen),
        "channelEffect": _channel_effect(send_logs),
        "timeline": _review_timeline(posts, alerts, orders),
    }


def my_todo_summary(db: Session, user: CurrentUser) -> dict[str, Any]:
    counts = dict(
        db.execute(
            select(DispatchOrder.status, func.count())
            .where(DispatchOrder.deleted_at.is_(None))
            .group_by(DispatchOrder.status)
        ).all()
    )
    mine = dict(
        db.execute(
            select(DispatchOrder.status, func.count())
            .where(DispatchOrder.deleted_at.is_(None), DispatchOrder.assignee_id == user.id)
            .group_by(DispatchOrder.status)
        ).all()
    )
    return {
        "all": {STATUS_NAMES.get(k, k): int(v) for k, v in counts.items()},
        "mine": {STATUS_NAMES.get(k, k): int(v) for k, v in mine.items()},
        "myPending": int(mine.get("pending", 0)) + int(mine.get("accepted", 0)) + int(mine.get("processing", 0)),
    }
