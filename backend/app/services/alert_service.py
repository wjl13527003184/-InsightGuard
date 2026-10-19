"""预警服务：分级规则、静默期防轰炸、值班轮询、多通道通知与发送日志。

对应 FR-028 ~ FR-032、EDGE-009 ~ EDGE-014。
设计要点：
  - 区间左闭右开，最高档闭区间（EDGE-009）；
  - 静默期：最新同事件记录未过期则跳过；并发同档触发由
    `uk_silence (silence_key, level, silent_until)` 唯一索引兜底（silent_until 截断到分钟）；
  - 静默期内等级升高允许补发一次（EDGE-013）；
  - 通知渠道全部落 `alert_send_log`，模拟渠道 `is_simulated=1`（R-08）。
"""

from __future__ import annotations

import smtplib
import threading
from datetime import datetime, timedelta
from datetime import time as dtime
from email.header import Header
from email.mime.text import MIMEText
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.logging import get_logger
from app.core.security import is_masked, mask_partial_fields, mask_text
from app.core.timeutil import now
from app.models.alert import AlertRecord, AlertRule, AlertSendLog, DutyRoster
from app.models.post import YuqingAnalysis, YuqingPost
from app.models.system import SysMessage, SysUser
from app.services import config_service, event_service

logger = get_logger(__name__)

LEVEL_RANK = {"low": 1, "mid": 2, "high": 3}
CHANNEL_NAMES = {
    "message": "站内信",
    "email": "邮件",
    "sms": "短信",
    "phone": "电话",
}
STATUS_PENDING = "pending"
STATUS_ACKED = "acked"
STATUS_HANDLED = "handled"
STATUS_REVOKED = "revoked"

#: 进程内静默锁，降低并发窗口内的竞态概率（跨进程仍由唯一索引保证）
_silence_locks: dict[str, threading.Lock] = {}
_silence_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _silence_guard:
        if key not in _silence_locks:
            _silence_locks[key] = threading.Lock()
        return _silence_locks[key]


# ---------------------------------------------------------------- 规则


def list_rules(db: Session, *, only_enabled: bool = False) -> list[AlertRule]:
    stmt = select(AlertRule).where(AlertRule.deleted_at.is_(None))
    if only_enabled:
        stmt = stmt.where(AlertRule.is_enabled == 1)
    return list(db.execute(stmt.order_by(AlertRule.min_score)).scalars())


def rules_as_dicts(db: Session, *, only_enabled: bool = False) -> list[dict[str, Any]]:
    return [
        {
            "id": row.id,
            "level": row.level,
            "levelName": row.level_name,
            "minScore": row.min_score,
            "maxScore": row.max_score,
            "maxInclusive": bool(row.max_inclusive),
            "channels": [c for c in (row.channels or "").split(",") if c],
            "silenceMinutes": row.silence_minutes,
            "upgradeNotify": bool(row.upgrade_notify),
            "color": row.color,
            "isEnabled": bool(row.is_enabled),
            "version": row.version,
        }
        for row in list_rules(db, only_enabled=only_enabled)
    ]


def validate_rules(payloads: list[dict[str, Any]]) -> None:
    """校验区间合法性与连续性（EDGE-009）。

    规则（与说明书「50-70 站内信 / 70-90 短信 / 90 以上电话」一致）：
      1. 允许最低档自 0 以上起步 —— 低于该阈值的舆情仅入库与看板展示、不触发预警；
      2. 相邻档位必须首尾相接，不允许出现空档或重叠；
      3. 仅最高档允许闭区间，且必须覆盖到 100 分。
    """
    if not payloads:
        raise E.param_invalid("至少需要一条预警规则")
    ordered = sorted(payloads, key=lambda item: int(item["minScore"]))
    for index, item in enumerate(ordered):
        low, high = int(item["minScore"]), int(item["maxScore"])
        if low >= high:
            raise E.range_invalid(f"区间不合法：{low} >= {high}")
        if index < len(ordered) - 1:
            nxt = ordered[index + 1]
            if int(nxt["minScore"]) != high:
                raise E.range_invalid(f"区间不连续：{high} 与 {nxt['minScore']} 之间存在空档或重叠")
            if item.get("maxInclusive"):
                raise E.range_invalid("仅最高档允许闭区间")

    top = ordered[-1]
    if int(top["maxScore"]) != 100 or not top.get("maxInclusive"):
        raise E.range_invalid("最高档必须为闭区间且覆盖到 100 分，否则 100 分将无法触发预警")


def update_rules(db: Session, payloads: list[dict[str, Any]]) -> list[AlertRule]:
    for item in payloads:
        if not item.get("level"):
            raise E.param_invalid("level 必填")
        channels = item.get("channels")
        if channels is not None and not channels:
            raise E.param_invalid(f"等级 {item['level']} 至少选择一个通知渠道")
    validate_rules(payloads)

    # 预警等级通常只有 3~5 档，但仍一次性取回后按 level 建索引，避免逐档 SELECT
    existing = {
        str(row.level): row
        for row in db.execute(select(AlertRule).where(AlertRule.deleted_at.is_(None))).scalars()
    }
    result: list[AlertRule] = []
    for item in payloads:
        row = existing.get(str(item["level"]))
        if row is None:
            row = AlertRule(level=item["level"])
            db.add(row)
        if item.get("version") is not None and row.id and row.version != int(item["version"]):
            raise E.version_conflict()
        row.level_name = item.get("levelName") or row.level_name or item["level"]
        row.min_score = int(item["minScore"])
        row.max_score = int(item["maxScore"])
        row.max_inclusive = 1 if item.get("maxInclusive") else 0
        if item.get("channels") is not None:
            row.channels = ",".join(item["channels"]) if isinstance(item["channels"], list) else str(item["channels"])
        if item.get("silenceMinutes") is not None:
            row.silence_minutes = int(item["silenceMinutes"])
        if item.get("upgradeNotify") is not None:
            row.upgrade_notify = 1 if item["upgradeNotify"] else 0
        if item.get("color") is not None:
            row.color = item["color"]
        if item.get("isEnabled") is not None:
            row.is_enabled = 1 if item["isEnabled"] else 0
        row.version = (row.version or 1) + 1
        result.append(row)
    db.flush()
    return result


def resolve_level(risk_score: int, rules: list[AlertRule]) -> AlertRule | None:
    """左闭右开匹配唯一档位（含最高档闭区间）。"""
    score = max(0, min(100, int(risk_score)))
    for row in sorted(rules, key=lambda item: item.min_score):
        if row.is_enabled != 1:
            continue
        if score >= row.min_score and (score <= row.max_score if row.max_inclusive else score < row.max_score):
            return row
    return None


# ---------------------------------------------------------------- 值班轮询


def resolve_duty(db: Session, at: datetime | None = None) -> dict[str, Any]:
    """按值班表确定通知对象，支持跨零点班次与兜底接收人（EDGE-014）。"""
    moment = at or now()
    current_time = moment.time()
    rows = list(
        db.execute(
            select(DutyRoster).where(DutyRoster.deleted_at.is_(None)).order_by(DutyRoster.duty_date)
        ).scalars()
    )
    normal = [row for row in rows if not row.is_backup]
    for row in normal:
        start, end = row.start_time, row.end_time
        same_day = row.duty_date == moment.date()
        prev_day = row.duty_date == (moment.date() - timedelta(days=1))
        if start <= end:
            if same_day and start <= current_time <= end:
                return {"userId": row.user_id, "phone": row.phone, "dept": row.dept, "fallback": False}
        else:
            # 跨零点班次：当天 [start, 24:00) 或次日 [00:00, end]
            if (same_day and current_time >= start) or (prev_day and current_time <= end):
                return {"userId": row.user_id, "phone": row.phone, "dept": row.dept, "fallback": False}

    backups = [row for row in rows if row.is_backup]
    if backups:
        row = backups[0]
        return {"userId": row.user_id, "phone": row.phone, "dept": row.dept, "fallback": True}

    admin = db.execute(
        select(SysUser).where(SysUser.username == "admin", SysUser.deleted_at.is_(None))
    ).scalar_one_or_none()
    if admin is None:
        return {"userId": None, "phone": None, "dept": None, "fallback": True}
    return {"userId": admin.id, "phone": admin.phone, "dept": admin.dept, "fallback": True}


def list_duty(db: Session, *, start=None, end=None, include_backup: bool = True) -> list[dict[str, Any]]:
    stmt = select(DutyRoster).where(DutyRoster.deleted_at.is_(None))
    if start:
        stmt = stmt.where(DutyRoster.duty_date >= start)
    if end:
        stmt = stmt.where(DutyRoster.duty_date <= end)
    if not include_backup:
        stmt = stmt.where(DutyRoster.is_backup == 0)
    rows = db.execute(stmt.order_by(DutyRoster.duty_date, DutyRoster.start_time)).scalars().all()
    user_names = {
        row.id: row.nickname or row.username
        for row in db.execute(select(SysUser)).scalars()
    }
    return [
        mask_partial_fields({
            "id": row.id,
            "dutyDate": row.duty_date.strftime("%Y-%m-%d"),
            "weekday": row.weekday,
            "startTime": row.start_time.strftime("%H:%M"),
            "endTime": row.end_time.strftime("%H:%M"),
            "userId": row.user_id,
            "userName": user_names.get(row.user_id, "-"),
            "phone": row.phone,
            "dept": row.dept,
            "isHoliday": bool(row.is_holiday),
            "isBackup": bool(row.is_backup),
            "version": row.version,
        })
        for row in rows
    ]


def upsert_duty(db: Session, payload: dict[str, Any]) -> DutyRoster:
    duty_date = payload.get("dutyDate")
    if not duty_date:
        raise E.param_invalid("值班日期必填")
    if isinstance(duty_date, str):
        from app.core.timeutil import parse_datetime

        parsed = parse_datetime(duty_date)
        if parsed is None:
            raise E.param_invalid("值班日期格式应为 YYYY-MM-DD")
        duty_date = parsed.date()

    def _parse_time(value: Any, default: dtime) -> dtime:
        if value in (None, ""):
            return default
        if isinstance(value, dtime):
            return value
        text = str(value).strip()
        for fmt in ("%H:%M:%S", "%H:%M"):
            try:
                return datetime.strptime(text, fmt).time()
            except ValueError:
                continue
        raise E.param_invalid(f"时间格式应为 HH:mm，收到：{value}")

    start = _parse_time(payload.get("startTime"), dtime(0, 0))
    end = _parse_time(payload.get("endTime"), dtime(23, 59, 59))
    if start == end:
        raise E.range_invalid("开始时间与结束时间不能相同")

    user_id = payload.get("userId")
    if not user_id:
        raise E.param_invalid("值班人必填")
    user = db.get(SysUser, int(user_id))
    if user is None or user.deleted_at is not None:
        raise E.not_found("值班人不存在")

    row_id = payload.get("id")
    row = db.get(DutyRoster, int(row_id)) if row_id else None
    if row is None:
        row = DutyRoster(duty_date=duty_date, weekday=duty_date.weekday())
        db.add(row)
    if payload.get("version") is not None and row.id and row.version != int(payload["version"]):
        raise E.version_conflict()
    row.duty_date = duty_date
    row.weekday = duty_date.weekday()
    row.start_time = start
    row.end_time = end
    row.user_id = user.id
    # 值班表接口返回的是脱敏号码，表单回填后提交会带来掩码值，此时回落到用户真实手机号
    submitted_phone = payload.get("phone")
    row.phone = user.phone if is_masked(submitted_phone) else (submitted_phone or user.phone)
    row.dept = payload.get("dept") or user.dept
    row.is_holiday = 1 if payload.get("isHoliday") else 0
    row.is_backup = 1 if payload.get("isBackup") else 0
    row.version = (row.version or 1) + 1
    db.flush()
    return row


def delete_duty(db: Session, duty_id: int) -> None:
    row = db.get(DutyRoster, duty_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("值班记录不存在")
    row.deleted_at = now()


# ---------------------------------------------------------------- 通道发送


def _send_message(db: Session, alert: AlertRecord, duty: dict[str, Any], title: str, body: str) -> AlertSendLog:
    target = duty.get("userId")
    if target:
        db.add(
            SysMessage(
                user_id=int(target),
                title=title[:255],
                content=body,
                biz_type="alert",
                biz_id=str(alert.id),
            )
        )
    return AlertSendLog(
        alert_id=alert.id, channel="message", target=str(target or "-"),
        payload=body[:2000], status="success", is_simulated=1, cost_ms=1,
    )


def _send_email(db: Session, alert: AlertRecord, duty: dict[str, Any], title: str, body: str) -> AlertSendLog:
    """SMTP 可用时真实发送；未配置则记录模拟发送（R-08）。"""
    host = config_service.get_value(db, "smtp_host", "") or ""
    port = int(config_service.get_value(db, "smtp_port", 465) or 465)
    account = config_service.get_value(db, "smtp_user", "") or ""
    password = config_service.get_value(db, "smtp_password", "") or ""
    sender = config_service.get_value(db, "smtp_from", "") or account
    use_ssl = bool(config_service.get_value(db, "smtp_ssl", True))

    user = db.get(SysUser, int(duty["userId"])) if duty.get("userId") else None
    to_addr = (user.email if user and user.email else None) or "duty@example.edu.cn"

    if not host or not account:
        return AlertSendLog(
            alert_id=alert.id, channel="email", target=to_addr, payload=f"{title}\n{body}"[:2000],
            status="success", is_simulated=1, cost_ms=2,
            error_msg=None,
        )

    started = now()
    try:
        message = MIMEText(body, "plain", "utf-8")
        message["Subject"] = Header(title, "utf-8")
        message["From"] = sender
        message["To"] = to_addr
        if use_ssl:
            server = smtplib.SMTP_SSL(host, port, timeout=8)
        else:
            server = smtplib.SMTP(host, port, timeout=8)
            server.starttls()
        with server:
            if account:
                server.login(account, password)
            server.sendmail(sender, [to_addr], message.as_string())
        cost = int((now() - started).total_seconds() * 1000)
        return AlertSendLog(
            alert_id=alert.id, channel="email", target=to_addr, payload=body[:2000],
            status="success", is_simulated=0, cost_ms=cost,
        )
    except Exception as exc:  # noqa: BLE001 - 发送失败必须落库并允许重试
        return AlertSendLog(
            alert_id=alert.id, channel="email", target=to_addr, payload=body[:2000],
            status="failed", is_simulated=0, error_msg=str(exc)[:500],
        )


def _send_sms(db: Session, alert: AlertRecord, duty: dict[str, Any], title: str, body: str) -> AlertSendLog:
    provider = config_service.get_value(db, "sms_provider", "mock") or "mock"
    api_key = config_service.get_value(db, "sms_api_key", "") or ""
    target = duty.get("phone") or "-"
    if provider == "mock" or not api_key:
        return AlertSendLog(
            alert_id=alert.id, channel="sms", target=target,
            payload=f"【模拟短信】{title}：{body}"[:2000],
            status="success", is_simulated=1, cost_ms=3,
            error_msg=None if provider == "mock" else "未配置 sms_api_key，已按模拟发送处理",
        )
    # 真实网关接入位：不同服务商协议差异较大，此处统一记录待发报文，避免误报成功
    return AlertSendLog(
        alert_id=alert.id, channel="sms", target=target,
        payload=f"{title}：{body}"[:2000], status="failed", is_simulated=0,
        error_msg=f"短信网关 {provider} 未接入真实发送协议（本期范围外），请配置 mock 或补充适配器",
    )


def _send_phone(db: Session, alert: AlertRecord, duty: dict[str, Any], title: str, body: str) -> AlertSendLog:
    enabled = bool(config_service.get_value(db, "phone_alert_enabled", True))
    target = duty.get("phone") or "-"
    if not enabled:
        return AlertSendLog(
            alert_id=alert.id, channel="phone", target=target, payload=body[:2000],
            status="failed", is_simulated=1, error_msg="电话外呼已关闭",
        )
    return AlertSendLog(
        alert_id=alert.id, channel="phone", target=target,
        payload=f"【模拟外呼任务】{title}：{body}"[:2000],
        status="success", is_simulated=1, cost_ms=5,
        error_msg="本期不接入真实电话外呼网关，仅生成呼出任务记录",
    )


_SENDERS = {
    "message": _send_message,
    "email": _send_email,
    "sms": _send_sms,
    "phone": _send_phone,
}


def dispatch_notifications(db: Session, alert: AlertRecord, duty: dict[str, Any]) -> list[AlertSendLog]:
    post = db.get(YuqingPost, alert.post_id)
    analysis = db.execute(
        select(YuqingAnalysis).where(YuqingAnalysis.post_id == alert.post_id)
    ).scalar_one_or_none()
    title = f"【{alert.level.upper()}级预警】{alert.title or (post.title if post else '舆情预警')}"
    body = (
        f"风险分：{alert.risk_score}\n"
        f"负面等级：{analysis.negative_level if analysis else '-'}\n"
        f"来源平台：{post.platform_code if post else '-'}\n"
        f"负面摘要：{(analysis.negative_summary if analysis else '') or '-'}\n"
        f"处置建议：{(analysis.dispatch_suggestion if analysis else '') or '-'}\n"
        f"链接：{post.url if post and post.url else '-'}"
    )
    logs: list[AlertSendLog] = []
    for channel in [c for c in (alert.channels or "").split(",") if c]:
        sender = _SENDERS.get(channel)
        if sender is None:
            continue
        log = sender(db, alert, duty, title, body)
        db.add(log)
        logs.append(log)
    db.flush()
    return logs


# ---------------------------------------------------------------- 预警触发


def _latest_alert(db: Session, silence_key: str) -> AlertRecord | None:
    """取同静默键最近一条未撤回的预警（加行锁，配合进程内锁串行化）。"""
    return db.execute(
        select(AlertRecord)
        .where(
            AlertRecord.silence_key == silence_key,
            AlertRecord.deleted_at.is_(None),
            AlertRecord.status != STATUS_REVOKED,
        )
        .order_by(AlertRecord.id.desc())
        .limit(1)
        .with_for_update()
    ).scalar_one_or_none()


def _silence_blocked(rule: AlertRule, latest: AlertRecord | None, window_start: datetime, force: bool) -> bool:
    """静默期内是否拦截本次触发：等级升高且规则允许补发时放行（EDGE-013）。"""
    if latest is None or latest.silent_until <= window_start:
        return False
    upgrade = LEVEL_RANK.get(rule.level, 0) > LEVEL_RANK.get(latest.level, 0)
    return not force and not (bool(rule.upgrade_notify) and upgrade)


def _create_alert(
    db: Session,
    post: YuqingPost,
    rule: AlertRule,
    *,
    risk_score: int,
    event_id: str,
    silence_key: str,
    silent_until: datetime,
    duty: dict[str, Any],
) -> AlertRecord | None:
    """新建预警记录；并发同档触发由唯一索引兜底（EDGE-012），冲突时返回 None。"""
    alert = AlertRecord(
        post_id=post.id,
        event_id=event_id,
        silence_key=silence_key,
        level=rule.level,
        risk_score=int(risk_score),
        channels=rule.channels,
        status=STATUS_PENDING,
        silent_until=silent_until,
        duty_user_id=duty.get("userId"),
        title=(post.title or post.content or "")[:255],
    )
    db.add(alert)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return None
    return alert


def trigger(
    db: Session,
    *,
    post: YuqingPost,
    risk_score: int,
    subject_id: int | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """按风险分触发预警；返回触发结果（供 AC-003 断言）。

    流程：解析档位 → 计算静默键 → 静默期判定 → 建记录（唯一索引兜底）→ 下发通知。
    """
    rules = list_rules(db, only_enabled=True)
    rule = resolve_level(risk_score, rules)
    if rule is None:
        return {"triggered": False, "reason": "风险分未达到任何预警档位", "riskScore": risk_score}

    event_id = post.event_id or event_service.compute_event_id(subject_id, post.title, post.content)
    silence_key = event_service.compute_silence_key(event_id, subject_id)
    silence_minutes = int(rule.silence_minutes or config_service.get_value(db, "alert_silence_minutes", 30) or 30)
    window_start = now()
    silent_until = (window_start + timedelta(minutes=silence_minutes)).replace(second=0, microsecond=0)

    with _lock_for(silence_key):
        latest = _latest_alert(db, silence_key)
        if _silence_blocked(rule, latest, window_start, force):
            return {
                "triggered": False,
                "reason": f"静默期内，同事件 {silent_until.strftime('%H:%M')} 前不再重复报警",
                "silentUntil": latest.silent_until.strftime("%Y-%m-%d %H:%M:%S"),
                "alertId": latest.id,
                "upgrade": False,
            }

        duty = resolve_duty(db, window_start)
        alert = _create_alert(
            db, post, rule,
            risk_score=risk_score,
            event_id=event_id,
            silence_key=silence_key,
            silent_until=silent_until,
            duty=duty,
        )
        if alert is None:
            return {
                "triggered": False,
                "reason": "并发触发已被静默期拦截（唯一索引兜底）",
                "silentUntil": silent_until.strftime("%Y-%m-%d %H:%M:%S"),
            }

        logs = dispatch_notifications(db, alert, duty)
        logger.info(
            "预警已触发",
            extra={
                "alertId": alert.id,
                "level": rule.level,
                "riskScore": risk_score,
                "channels": alert.channels,
                "dutyFallback": duty.get("fallback"),
            },
        )
        return {
            "triggered": True,
            "alertId": alert.id,
            "level": rule.level,
            "levelName": rule.level_name,
            "channels": [c for c in (rule.channels or "").split(",") if c],
            "silentUntil": silent_until.strftime("%Y-%m-%d %H:%M:%S"),
            "dutyUserId": duty.get("userId"),
            "dutyFallback": duty.get("fallback"),
            "sendLogCount": len(logs),
            "sendLogIds": [log.id for log in logs],
            "upgrade": bool(latest is not None and latest.silent_until > window_start),
        }


def revoke_by_post(db: Session, post_id: int, reason: str) -> int:
    """误报标记后撤回该舆情的预警记录（EDGE-027）。"""
    rows = db.execute(
        select(AlertRecord).where(
            AlertRecord.post_id == post_id,
            AlertRecord.deleted_at.is_(None),
            AlertRecord.status != STATUS_REVOKED,
        )
    ).scalars().all()
    for row in rows:
        row.status = STATUS_REVOKED
        row.revoke_reason = reason[:255]
    if rows:
        db.flush()
    return len(rows)


# ---------------------------------------------------------------- 查询与处置


def list_alerts(
    db: Session, filters: dict[str, Any], page: int = 1, page_size: int = 20
) -> tuple[list[dict[str, Any]], int]:
    stmt = (
        select(AlertRecord, YuqingPost.title, YuqingPost.platform_code, YuqingPost.url)
        .outerjoin(YuqingPost, YuqingPost.id == AlertRecord.post_id)
        .where(AlertRecord.deleted_at.is_(None))
    )
    if filters.get("level"):
        stmt = stmt.where(AlertRecord.level == filters["level"])
    if filters.get("status"):
        stmt = stmt.where(AlertRecord.status == filters["status"])
    if filters.get("dutyUserId"):
        stmt = stmt.where(AlertRecord.duty_user_id == int(filters["dutyUserId"]))
    if filters.get("minRisk") is not None:
        stmt = stmt.where(AlertRecord.risk_score >= int(filters["minRisk"]))
    if filters.get("startTime"):
        stmt = stmt.where(AlertRecord.created_at >= filters["startTime"])
    if filters.get("endTime"):
        stmt = stmt.where(AlertRecord.created_at < filters["endTime"])
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(AlertRecord.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()

    send_counts = dict(
        db.execute(
            select(AlertSendLog.alert_id, func.count())
            .group_by(AlertSendLog.alert_id)
        ).all()
    )
    items = [
        {
            "id": alert.id,
            "postId": alert.post_id,
            "eventId": alert.event_id,
            "level": alert.level,
            "riskScore": alert.risk_score,
            "channels": [c for c in (alert.channels or "").split(",") if c],
            "status": alert.status,
            "silentUntil": alert.silent_until.strftime("%Y-%m-%d %H:%M:%S") if alert.silent_until else None,
            "dutyUserId": alert.duty_user_id,
            "ackBy": alert.ack_by,
            "ackAt": alert.ack_at.strftime("%Y-%m-%d %H:%M:%S") if alert.ack_at else None,
            "handledAt": alert.handled_at.strftime("%Y-%m-%d %H:%M:%S") if alert.handled_at else None,
            "revokeReason": alert.revoke_reason,
            "title": alert.title or post_title,
            "platformCode": platform,
            "url": url,
            "sendLogCount": int(send_counts.get(alert.id, 0)),
            "createdAt": alert.created_at.strftime("%Y-%m-%d %H:%M:%S") if alert.created_at else None,
        }
        for alert, post_title, platform, url in rows
    ]
    return items, int(total)


def ack_alert(db: Session, alert_id: int, user_id: int, status: str = STATUS_ACKED, remark: str | None = None) -> AlertRecord:
    alert = db.get(AlertRecord, alert_id)
    if alert is None or alert.deleted_at is not None:
        raise E.not_found("预警记录不存在")
    if alert.status == STATUS_REVOKED:
        raise E.state_conflict("该预警已被撤回（舆情被标记为误报）")
    allowed = {STATUS_ACKED, STATUS_HANDLED, "acking"}
    if status not in allowed:
        raise E.param_invalid(f"状态只能为 {'/'.join(allowed)}")
    alert.status = status
    alert.ack_by = user_id
    alert.ack_at = alert.ack_at or now()
    if status == STATUS_HANDLED:
        alert.handled_at = now()
    if remark:
        alert.revoke_reason = None if status != STATUS_REVOKED else remark
    db.flush()
    return alert


def list_notifications(db: Session, alert_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        select(AlertSendLog)
        .where(AlertSendLog.alert_id == alert_id)
        .order_by(AlertSendLog.id)
    ).scalars().all()
    return [
        {
            "id": row.id,
            "channel": row.channel,
            "channelName": CHANNEL_NAMES.get(row.channel, row.channel),
            "target": mask_text(row.target or ""),
            "payload": row.payload,
            "status": row.status,
            "errorMsg": row.error_msg,
            "isSimulated": bool(row.is_simulated),
            "retryCount": row.retry_count,
            "costMs": row.cost_ms,
            "createdAt": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else None,
        }
        for row in rows
    ]


def retry_notification(db: Session, alert_id: int, channel: str) -> AlertSendLog:
    alert = db.get(AlertRecord, alert_id)
    if alert is None or alert.deleted_at is not None:
        raise E.not_found("预警记录不存在")
    if channel not in _SENDERS:
        raise E.param_invalid(f"不支持的通道：{channel}")
    failed = db.execute(
        select(AlertSendLog).where(
            AlertSendLog.alert_id == alert_id,
            AlertSendLog.channel == channel,
        )
    ).scalars().all()
    duty = resolve_duty(db, now())
    post = db.get(YuqingPost, alert.post_id)
    title = f"【重发】{alert.title or (post.title if post else '舆情预警')}"
    body = f"风险分：{alert.risk_score}，等级：{alert.level}（第 {len(failed) + 1} 次发送）"
    log = _SENDERS[channel](db, alert, duty, title, body)
    log.retry_count = len(failed) + 1
    db.add(log)
    db.flush()
    return log


def test_notify(db: Session, channels: list[str], title: str) -> list[AlertSendLog]:
    """通道连通性测试：临时预警记录落库 → 发送 → 立即删除，仅保留发送日志。

    原先这段 add/flush → dispatch → delete/flush 的手工事务写在路由里，
    一旦中间抛错就会留下未清理的临时预警记录，故下沉到 service 统一管理。
    """
    import uuid

    duty = resolve_duty(db)
    alert = AlertRecord(
        post_id=0,
        event_id="channel-test",
        silence_key=uuid.uuid4().hex,
        level="low",
        risk_score=0,
        channels=",".join(channels),
        status=STATUS_PENDING,
        silent_until=now(),
        duty_user_id=duty.get("userId"),
        title=title,
    )
    # 测试记录不参与唯一键约束，直接落库后删除，仅保留发送日志
    db.add(alert)
    db.flush()
    try:
        logs = dispatch_notifications(db, alert, duty)
    finally:
        db.delete(alert)
        db.flush()
    return logs


def alert_detail(db: Session, alert_id: int) -> dict[str, Any]:
    """预警详情：记录本身 + 关联舆情（含分析结果）+ 发送明细（FR-030）。"""
    from app.services import post_service  # 延迟导入：post_service 依赖本模块，避免循环

    alert = db.get(AlertRecord, alert_id)
    if alert is None or alert.deleted_at is not None:
        raise E.not_found("预警记录不存在")

    post = db.get(YuqingPost, alert.post_id) if alert.post_id else None
    analysis = None
    if post is not None:
        analysis = db.execute(
            select(YuqingAnalysis).where(YuqingAnalysis.post_id == post.id)
        ).scalar_one_or_none()

    return {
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
        "post": post_service.row_to_dict(post, analysis, None, None) if post else None,
        "notifications": list_notifications(db, alert_id),
    }


def alert_overview(db: Session, start, end) -> dict[str, Any]:
    total = db.execute(
        select(func.count()).select_from(AlertRecord).where(
            AlertRecord.deleted_at.is_(None),
            AlertRecord.created_at >= start,
            AlertRecord.created_at < end,
        )
    ).scalar_one()
    pending = db.execute(
        select(func.count()).select_from(AlertRecord).where(
            AlertRecord.deleted_at.is_(None),
            AlertRecord.status == STATUS_PENDING,
            AlertRecord.created_at >= start,
            AlertRecord.created_at < end,
        )
    ).scalar_one()
    by_level = dict(
        db.execute(
            select(AlertRecord.level, func.count())
            .where(
                AlertRecord.deleted_at.is_(None),
                AlertRecord.created_at >= start,
                AlertRecord.created_at < end,
            )
            .group_by(AlertRecord.level)
        ).all()
    )
    failed_sends = db.execute(
        select(func.count()).select_from(AlertSendLog).where(AlertSendLog.status == "failed")
    ).scalar_one()
    return {
        "total": int(total),
        "pending": int(pending),
        "byLevel": {key: int(value) for key, value in by_level.items()},
        "failedSends": int(failed_sends),
    }


__all__ = [
    "list_rules", "rules_as_dicts", "update_rules", "validate_rules", "resolve_level",
    "resolve_duty", "list_duty", "upsert_duty", "delete_duty",
    "trigger", "revoke_by_post", "list_alerts", "ack_alert",
    "list_notifications", "retry_notification", "alert_overview", "alert_detail", "test_notify",
    "LEVEL_RANK", "STATUS_PENDING", "STATUS_ACKED", "STATUS_HANDLED", "STATUS_REVOKED",
]
