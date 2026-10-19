"""预警域模型：分级规则、预警记录、发送日志、值班表、派单与时间线。"""

from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import (
    CHAR,
    BigInteger,
    Date,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, EntityMixin, TimestampMixin


class AlertRule(EntityMixin, Base):
    """分级预警规则：区间左闭右开，最高档闭区间（见 EDGE-009 / 附录 12.3）。"""

    __tablename__ = "alert_rule"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False, comment="low/mid/high")
    level_name: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    min_score: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment="含")
    max_score: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment="不含（最高档含）")
    max_inclusive: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False, comment="1 表示闭区间")
    channels: Mapped[str] = mapped_column(String(64), default="message,email", nullable=False, comment="逗号分隔")
    silence_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    upgrade_notify: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False, comment="静默期内升级补发")
    color: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_enabled: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)

    __table_args__ = (Index("idx_alert_rule_score", "min_score", "max_score"),)


class AlertRecord(EntityMixin, Base):
    """预警记录：静默期通过 silence_key 唯一索引原子去重（见 EDGE-012）。"""

    __tablename__ = "alert_record"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    silence_key: Mapped[str] = mapped_column(CHAR(40), nullable=False, comment="事件指纹")
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    risk_score: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    channels: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False, comment="pending/acking/acked/handled/revoked")
    silent_until: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="静默期截止（参与唯一键）")
    duty_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ack_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ack_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="预警标题快照")

    __table_args__ = (
        UniqueConstraint("silence_key", "level", "silent_until", name="uk_silence"),
        Index("idx_alert_status", "status", "created_at"),
        Index("idx_alert_level", "level", "created_at"),
        Index("idx_alert_post", "post_id"),
    )


class AlertSendLog(TimestampMixin, Base):
    """通道发送记录：可查询、可重试，模拟发送同样落库（见 R-08）。"""

    __tablename__ = "alert_send_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    alert_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, comment="message/email/sms/phone")
    target: Mapped[str | None] = mapped_column(String(128), nullable=True)
    payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="success", nullable=False, comment="success/failed")
    error_msg: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_simulated: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        Index("idx_sendlog_alert", "alert_id"),
        Index("idx_sendlog_status", "status", "created_at"),
    )


class DutyRoster(EntityMixin, Base):
    """值班表：支持跨零点班次与兜底接收人（见 EDGE-014）。"""

    __tablename__ = "duty_roster"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    duty_date: Mapped[date] = mapped_column(Date, nullable=False)
    weekday: Mapped[int | None] = mapped_column(SmallInteger, nullable=True, comment="0-6，按星期循环时使用")
    start_time: Mapped[time] = mapped_column(Time, nullable=False, default=time(0, 0))
    end_time: Mapped[time] = mapped_column(Time, nullable=False, default=time(23, 59, 59))
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dept: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_holiday: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    is_backup: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False, comment="1 兜底接收人")

    __table_args__ = (
        Index("idx_duty_date", "duty_date", "start_time"),
        Index("idx_duty_user", "user_id", "duty_date"),
    )


class DispatchOrder(EntityMixin, Base):
    """派单工单（FR-043）。"""

    __tablename__ = "dispatch_order"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_no: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    post_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dept: Mapped[str] = mapped_column(String(64), nullable=False)
    assignee_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    assigner_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False,
                                        comment="pending/accepted/processing/replied/ignored/closed/archived/false_positive")
    priority: Mapped[str] = mapped_column(String(16), default="normal", nullable=False, comment="low/normal/high")
    remark: Mapped[str | None] = mapped_column(String(512), nullable=True)
    dispatch_suggestion: Mapped[str | None] = mapped_column(Text, nullable=True, comment="派单时附带的 AI 摘要")
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_order_assignee", "assignee_id", "status"),
        Index("idx_order_dept", "dept", "status"),
        Index("idx_order_post", "post_id"),
    )


class DispatchTimeline(TimestampMixin, Base):
    """工单时间线：复盘依据（FR-045）。"""

    __tablename__ = "dispatch_timeline"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False, comment="create/accept/process/reply/close/archive/reopen")
    from_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    operator_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    operator_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    remark: Mapped[str | None] = mapped_column(String(512), nullable=True)

    __table_args__ = (Index("idx_timeline_order", "order_id", "created_at"),)
