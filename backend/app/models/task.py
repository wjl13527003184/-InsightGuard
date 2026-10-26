"""任务与统计域模型：导入任务、报表任务、分析任务、日统计预聚合、采集适配器。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    DateTime,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, EntityMixin


class CollectTask(EntityMixin, Base):
    """采集/导入任务（FR-004、FR-006）。"""

    __tablename__ = "collect_task"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(16), default="import", nullable=False, comment="import/generate/adapter")
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    success: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unmatched: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="未命中关键词条数")
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False,
                                        comment="queued/running/success/failed/partial")
    error_detail: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True, comment="行级错误明细")
    idempotent_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    operator_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    param_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_msg: Mapped[str | None] = mapped_column(String(512), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_collect_status", "status", "created_at"),
        Index("idx_collect_type", "type", "created_at"),
    )


class ReportTask(EntityMixin, Base):
    """报表任务（FR-036）。"""

    __tablename__ = "report_task"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(16), default="daily", nullable=False, comment="daily/weekly/custom")
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    range_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    range_end: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    dimensions: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="逗号分隔")
    dim_filter: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    file_format: Mapped[str] = mapped_column(String(16), default="xlsx", nullable=False, comment="xlsx/csv/pdf")
    file_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    file_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False,
                                        comment="queued/running/success/failed")
    error_msg: Mapped[str | None] = mapped_column(String(512), nullable=True)
    summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True, comment="指标快照")
    created_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    idempotent_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    expire_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="文件保留截止")
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_report_status", "status", "created_at"),
        Index("idx_report_creator", "created_by", "created_at"),
    )


class AnalysisTask(EntityMixin, Base):
    """异步分析任务：聚类 / 向量化 / 指标物化（FR-019）。"""

    __tablename__ = "analysis_task"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(16), default="clustering", nullable=False,
                                      comment="clustering/embedding/kpi")
    params_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False,
                                        comment="queued/running/success/failed")
    progress: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False, comment="0-100")
    result_ref: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="结果引用，如簇 ID 列表")
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_msg: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("idx_atask_type_status", "type", "status"),)


class YuqingStatDaily(EntityMixin, Base):
    """日统计预聚合表：看板与报表共用口径（见 R-19 / NFR-001）。"""

    __tablename__ = "yuqing_stat_daily"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stat_date: Mapped[date] = mapped_column(Date, nullable=False)
    platform_code: Mapped[str] = mapped_column(String(32), nullable=False, default="all")
    subject_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    negative_level: Mapped[str] = mapped_column(String(16), nullable=False, default="all")
    emotion_level: Mapped[str] = mapped_column(String(16), nullable=False, default="all")
    new_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pending_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    handled_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ignored_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    false_positive_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    archived_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_risk_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    event_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    alert_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "stat_date", "platform_code", "subject_id", "negative_level", "emotion_level",
            name="uk_stat_dim",
        ),
        Index("idx_stat_date", "stat_date"),
    )


class CollectAdapter(EntityMixin, Base):
    """采集适配器登记（FR-006）：只登记已实现真实抓取的适配器，不含占位条目（v1.24）。"""

    __tablename__ = "collect_adapter"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    adapter_class: Mapped[str] = mapped_column(String(128), nullable=False)
    params_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    cron_expr: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_enabled: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    #: 最近一轮采集的运行指标快照（v1.21）：抓取/丢弃/风控/耗时，供页面与排障使用
    last_metrics_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
