"""预警通知通道：站内信 / 邮件 / 短信 / 电话外呼，以及发送日志落库。

从 `alert_service` 拆出（文件过长，QUA-001 类）：本模块只关心「怎么发、发了什么」，
不管「何时该发」——档位解析、静默期、值班轮询仍在 `alert_service`。

口径（FR-029 / R-08）：
  - 每个渠道的每次尝试都落 `alert_send_log`，失败也要留痕以便重试；
  - 未配置的渠道按「模拟发送」处理并置 `is_simulated=1`，不伪装成真实送达；
  - 真实短信/电话网关本期不接入，明确返回失败原因，避免误报成功。
"""

from __future__ import annotations

import smtplib
from email.header import Header
from email.mime.text import MIMEText
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutil import now
from app.models.alert import AlertRecord, AlertSendLog
from app.models.post import YuqingAnalysis, YuqingPost
from app.models.system import SysMessage, SysUser
from app.services import config_service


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


def build_message(db: Session, alert: AlertRecord) -> tuple[str, str]:
    """组装通知标题与正文（风险分、负面摘要、处置建议、原文链接）。"""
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
    return title, body


def dispatch_notifications(db: Session, alert: AlertRecord, duty: dict[str, Any]) -> list[AlertSendLog]:
    """按预警配置的渠道依次下发，逐条落发送日志（未知渠道忽略）。"""
    title, body = build_message(db, alert)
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
