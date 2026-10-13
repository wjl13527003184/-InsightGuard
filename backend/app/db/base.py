"""SQLAlchemy 声明基类与通用字段混入。

所有业务表统一带 `created_at / updated_at / deleted_at`；
主表额外带 `ext_json`（预留扩展字段，见原始需求）与 `version`（乐观锁，见 R-11）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, JSON, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.timeutil import now


class Base(DeclarativeBase):
    """全局声明基类。"""

    def to_dict(self, exclude: set[str] | None = None) -> dict[str, Any]:
        skip = exclude or set()
        result: dict[str, Any] = {}
        for column in self.__table__.columns:
            if column.name in skip:
                continue
            value = getattr(self, column.name, None)
            if isinstance(value, datetime):
                value = value.strftime("%Y-%m-%d %H:%M:%S")
            result[column.name] = value
        return result


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now, server_default=text("CURRENT_TIMESTAMP"), nullable=False, comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=now,
        onupdate=now,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        nullable=False,
        comment="更新时间",
    )


class SoftDeleteMixin:
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, index=True, comment="软删除时间，NULL 表示有效"
    )

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


class ExtJsonMixin:
    ext_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True, comment="预留扩展字段"
    )


class VersionMixin:
    version: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1"), nullable=False, comment="乐观锁版本号"
    )


class EntityMixin(TimestampMixin, SoftDeleteMixin, ExtJsonMixin, VersionMixin):
    """业务主表通用混入。"""
