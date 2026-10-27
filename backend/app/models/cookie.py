"""采集 Cookie 库模型（v1.32）。

背景：v1.31 之前 Cookie 只能写在 `backend/.env` 的单行长串里（`k1=v1; k2=v2`），
非技术用户改起来容易漏分号、贴错平台。本表把 Cookie 拆成「一行一个键值」，
支持可视化增删改、批量导入导出，并记录域名 / 路径 / 过期时间。

安全口径（NFR-008）：
  - 值一律 Fernet 加密落库（`enc:v1:` 前缀），接口只返回掩码；
  - 写接口收到掩码占位值（含 `*`）时保持原值，避免前端回填把真值覆盖成 `****`。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, EntityMixin


class CollectCookie(EntityMixin, Base):
    """一条采集 Cookie（按平台 + 键名唯一）。"""

    __tablename__ = "collect_cookie"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    #: baidu / weibo / bilibili（与适配器读取口径一致）
    platform_code: Mapped[str] = mapped_column(String(32), nullable=False)
    #: Cookie 键名，如 BDUSS / SUB / SESSDATA
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    #: 加密后的 Cookie 值
    value_cipher: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: 生效域名（用于提示与导出，采集时不回填浏览器）
    domain: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    #: 生效路径
    path: Mapped[str] = mapped_column(String(64), nullable=False, default="/")
    #: 过期时间（人工登记或导入时解析；为空表示「会话级/未知」）
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    #: 来源：manual（页面录入）/ import（批量导入）/ env（从 .env 迁移）
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")

    __table_args__ = (
        UniqueConstraint("platform_code", "name", name="uk_cookie_platform_name"),
        Index("idx_cookie_platform", "platform_code"),
    )
