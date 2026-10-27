"""采集凭据健康模型（v1.31）。

第三方站点（百度系 / 微博 / B站）的登录态 Cookie 只能人工登录后复制，
没有可调用的服务端续期接口，因此本项目对它们只做「有效性探测 + 失效告警」，
不做任何伪造登录态 / 破解签名的动作（规格非目标第 1 条）。

每次探测结果落一行，按 `platform_code` 唯一；前端采集管理页据此显示红/黄/绿。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, EntityMixin


class CollectCredentialHealth(EntityMixin, Base):
    """采集凭据（登录态 Cookie）最近一次探测结果。"""

    __tablename__ = "collect_credential_health"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    #: 凭据归属：baidu / weibo / bilibili
    platform_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    #: valid / expired / risk / unconfigured / unknown
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    #: 人类可读结论（已脱敏，不含 Cookie 值）
    message: Mapped[str | None] = mapped_column(String(255), nullable=True)
    #: 探测耗时（毫秒），用于判断站点是否只是变慢
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: 触发方式：auto（后台定时）/ manual（页面按钮）/ collect（采集后回写）
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="auto")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
