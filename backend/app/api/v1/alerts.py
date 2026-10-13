"""预警中心接口（FR-028 ~ FR-032）。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.response import ok, page as page_payload
from app.core.timeutil import day_range, parse_datetime, today
from app.db.session import get_db
from app.services import alert_service, audit, config_service

router = APIRouter(tags=["预警中心"])


class RuleItemIn(BaseModel):
    level: str = Field(max_length=16)
    levelName: str | None = Field(default=None, max_length=32)
    minScore: int = Field(ge=0, le=100)
    maxScore: int = Field(ge=0, le=100)
    maxInclusive: bool = False
    channels: list[str] = Field(default_factory=list)
    silenceMinutes: int | None = Field(default=None, ge=1, le=1440)
    upgradeNotify: bool | None = None
    color: str | None = None
    isEnabled: bool | None = None
    version: int | None = None


class RulesIn(BaseModel):
    items: list[RuleItemIn] = Field(min_length=1)


class AckIn(BaseModel):
    status: str = Field(default="acked", description="acking / acked / handled")
    remark: str | None = Field(default=None, max_length=255)


class DutyIn(BaseModel):
    id: int | None = None
    dutyDate: str = Field(description="YYYY-MM-DD")
    startTime: str = Field(default="00:00", description="HH:mm")
    endTime: str = Field(default="23:59", description="HH:mm")
    userId: int
    phone: str | None = None
    dept: str | None = None
    isHoliday: bool = False
    isBackup: bool = False
    version: int | None = None


class TestNotifyIn(BaseModel):
    channels: list[str] = Field(default_factory=lambda: ["message"])
    title: str = Field(default="预警通道连通性测试", max_length=255)


@router.get("/alerts", summary="预警列表")
def list_alerts(
    user: Annotated[CurrentUser, Depends(require_permission("alert:view"))],
    db: Annotated[Session, Depends(get_db)],
    level: str | None = None,
    status: str | None = None,
    dutyUserId: int | None = None,
    minRisk: int | None = Query(default=None, ge=0, le=100),
    mine: bool = Query(default=False, description="仅看分派给我的预警"),
    days: int | None = Query(default=None, ge=1, le=365),
    startTime: str | None = None,
    endTime: str | None = None,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=200),
) -> dict:
    start = parse_datetime(startTime)
    end = parse_datetime(endTime)
    if start is None or end is None:
        if days:
            start, end = day_range(days)
    filters: dict[str, Any] = {
        "level": level,
        "status": status,
        "dutyUserId": user.id if mine else dutyUserId,
        "minRisk": minRisk,
        "startTime": start,
        "endTime": end,
    }
    items, total = alert_service.list_alerts(db, filters, page, pageSize)
    return ok(page_payload(items, total, page, pageSize))


@router.get("/alerts/rules", summary="分级预警规则")
def get_rules(
    _: Annotated[CurrentUser, Depends(require_permission("alert:view", "alert:rule"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(alert_service.rules_as_dicts(db))


@router.put("/alerts/rules", summary="更新分级预警规则（区间连续性校验）")
def update_rules(
    payload: RulesIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("alert:rule"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    before = alert_service.rules_as_dicts(db)
    alert_service.update_rules(db, [item.model_dump() for item in payload.items])
    after = alert_service.rules_as_dicts(db)
    audit.record(
        db, module="alert", action="rules:update", user=user, target_type="alert_rule",
        before={"rules": before}, after={"rules": after}, request=request,
    )
    return ok(after)


@router.get("/alerts/overview", summary="预警概览（总数 / 待确认 / 按等级 / 发送失败）")
def overview(
    _: Annotated[CurrentUser, Depends(require_permission("alert:view"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=7, ge=1, le=365),
) -> dict:
    start, end = day_range(days)
    return ok({
        **alert_service.alert_overview(db, start, end),
        "currentDuty": alert_service.resolve_duty(db),
        "silenceMinutes": int(config_service.get_value(db, "alert_silence_minutes", 30) or 30),
    })


@router.get("/alerts/duty", summary="值班表")
def list_duty(
    _: Annotated[CurrentUser, Depends(require_permission("alert:view", "alert:duty"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=14, ge=1, le=90),
) -> dict:
    from datetime import timedelta

    start = today()
    return ok({
        "items": alert_service.list_duty(db, start=start, end=start + timedelta(days=days - 1)),
        "current": alert_service.resolve_duty(db),
    })


@router.post("/alerts/duty", summary="新增 / 更新值班记录")
def upsert_duty(
    payload: DutyIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("alert:duty"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = alert_service.upsert_duty(db, payload.model_dump())
    audit.record(
        db, module="alert", action="duty:upsert", user=user, target_type="duty_roster",
        target_id=row.id, after=payload.model_dump(), request=request,
    )
    return ok({"id": row.id})


@router.delete("/alerts/duty/{duty_id}", summary="删除值班记录")
def delete_duty(
    duty_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("alert:duty"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    alert_service.delete_duty(db, duty_id)
    audit.record(
        db, module="alert", action="duty:delete", user=user, target_type="duty_roster",
        target_id=duty_id, request=request,
    )
    return ok({"id": duty_id})


@router.put("/alerts/{alert_id}/ack", summary="确认 / 处理预警")
def ack_alert(
    alert_id: int,
    payload: AckIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("alert:ack"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = alert_service.ack_alert(db, alert_id, user.id, payload.status, payload.remark)
    audit.record(
        db, module="alert", action=f"ack:{payload.status}", user=user, target_type="alert_record",
        target_id=alert_id, after={"status": row.status}, request=request,
    )
    return ok({"id": row.id, "status": row.status})


@router.get("/alerts/{alert_id}/notifications", summary="预警通知发送记录（含模拟标记）")
def notifications(
    alert_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("alert:view", "alert:log"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(alert_service.list_notifications(db, alert_id))


@router.post("/alerts/{alert_id}/notifications/retry", summary="重试指定通道通知")
def retry_notification(
    alert_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("alert:log", "alert:ack"))],
    db: Annotated[Session, Depends(get_db)],
    channel: str = Query(..., description="message / email / sms / phone"),
) -> dict:
    log = alert_service.retry_notification(db, alert_id, channel)
    audit.record(
        db, module="alert", action="notification:retry", user=user, target_type="alert_record",
        target_id=alert_id, after={"channel": channel, "status": log.status}, request=request,
    )
    return ok({
        "id": log.id,
        "channel": log.channel,
        "status": log.status,
        "isSimulated": bool(log.is_simulated),
        "errorMsg": log.error_msg,
    })


@router.post("/alerts/test-notify", summary="通道连通性测试（模拟发送并落库）")
def test_notify(
    payload: TestNotifyIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("alert:rule", "system:channel"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    import uuid

    from app.core.timeutil import now
    from app.models.alert import AlertRecord

    duty = alert_service.resolve_duty(db)
    alert = AlertRecord(
        post_id=0,
        event_id="channel-test",
        silence_key=uuid.uuid4().hex,
        level="low",
        risk_score=0,
        channels=",".join(payload.channels),
        status="pending",
        silent_until=now(),
        duty_user_id=duty.get("userId"),
        title=payload.title,
    )
    # 测试记录不参与唯一键约束，直接落库后删除，仅保留发送日志
    db.add(alert)
    db.flush()
    logs = alert_service.dispatch_notifications(db, alert, duty)
    db.delete(alert)
    db.flush()
    audit.record(
        db, module="alert", action="test-notify", user=user, after={"channels": payload.channels},
        request=request,
    )
    return ok([
        {
            "channel": log.channel,
            "target": log.target,
            "status": log.status,
            "isSimulated": bool(log.is_simulated),
            "errorMsg": log.error_msg,
        }
        for log in logs
    ])


@router.get("/alerts/{alert_id}", summary="预警详情（含关联舆情与发送记录）")
def alert_detail(
    alert_id: int,
    _: Annotated[CurrentUser, Depends(require_permission("alert:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from sqlalchemy import select

    from app.models.alert import AlertRecord
    from app.models.post import YuqingAnalysis, YuqingPost
    from app.services import post_service

    alert = db.get(AlertRecord, alert_id)
    if alert is None or alert.deleted_at is not None:
        from app.core import errors as E

        raise E.not_found("预警记录不存在")

    post = db.get(YuqingPost, alert.post_id) if alert.post_id else None
    analysis = None
    if post is not None:
        analysis = db.execute(
            select(YuqingAnalysis).where(YuqingAnalysis.post_id == post.id)
        ).scalar_one_or_none()

    return ok({
        "id": alert.id,
        "level": alert.level,
        "riskScore": alert.risk_score,
        "status": alert.status,
        "channels": [item for item in (alert.channels or "").split(",") if item],
        "silenceKey": alert.silence_key,
        "silentUntil": alert.silent_until.strftime("%Y-%m-%d %H:%M:%S") if alert.silent_until else None,
        "dutyUserId": alert.duty_user_id,
        "ackAt": alert.ack_at.strftime("%Y-%m-%d %H:%M:%S") if alert.ack_at else None,
        "handledAt": alert.handled_at.strftime("%Y-%m-%d %H:%M:%S") if alert.handled_at else None,
        "revokeReason": alert.revoke_reason,
        "createdAt": alert.created_at.strftime("%Y-%m-%d %H:%M:%S") if alert.created_at else None,
        "post": post_service._row_to_dict(post, analysis, None, None) if post else None,
        "notifications": alert_service.list_notifications(db, alert_id),
    })
