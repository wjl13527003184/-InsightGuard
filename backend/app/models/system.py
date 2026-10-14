"""系统域模型：用户、角色、权限、操作日志、配置、字典、站内消息、模型配置。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, EntityMixin, SoftDeleteMixin, TimestampMixin

# ---------------------------------------------------------------- 关联表

sys_user_role = Table(
    "sys_user_role",
    Base.metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("user_id", BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False),
    Column("role_id", BigInteger, ForeignKey("sys_role.id", ondelete="CASCADE"), nullable=False),
    UniqueConstraint("user_id", "role_id", name="uk_user_role"),
)

sys_role_permission = Table(
    "sys_role_permission",
    Base.metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("role_id", BigInteger, ForeignKey("sys_role.id", ondelete="CASCADE"), nullable=False),
    Column("permission_id", BigInteger, ForeignKey("sys_permission.id", ondelete="CASCADE"), nullable=False),
    UniqueConstraint("role_id", "permission_id", name="uk_role_permission"),
)


# ---------------------------------------------------------------- 用户/角色/权限


class SysUser(EntityMixin, Base):
    __tablename__ = "sys_user"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="登录账号")
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False, comment="bcrypt 哈希")
    nickname: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="昵称")
    email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dept: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="所属部门，用于数据范围")
    status: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False, comment="1 启用 0 禁用")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    login_fail_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="锁定截止时间")
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True)

    roles: Mapped[list["SysRole"]] = relationship(
        secondary=sys_user_role, lazy="selectin", back_populates="users"
    )

    __table_args__ = (
        Index("idx_user_status", "status", "deleted_at"),
        Index("idx_user_dept", "dept"),
    )


class SysRole(EntityMixin, Base):
    __tablename__ = "sys_role"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="角色编码")
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_builtin: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False, comment="1 内置不可删")

    users: Mapped[list[SysUser]] = relationship(
        secondary=sys_user_role, lazy="noload", back_populates="roles"
    )
    permissions: Mapped[list["SysPermission"]] = relationship(
        secondary=sys_role_permission, lazy="selectin", back_populates="roles"
    )


class SysPermission(EntityMixin, Base):
    __tablename__ = "sys_permission"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, comment="权限码")
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    type: Mapped[str] = mapped_column(String(16), default="menu", nullable=False, comment="menu/button/api")
    parent_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sys_permission.id"), nullable=True)
    route_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    menu_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    icon: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    roles: Mapped[list[SysRole]] = relationship(
        secondary=sys_role_permission, lazy="noload", back_populates="permissions"
    )


# ---------------------------------------------------------------- 日志 / 配置


class SysOperationLog(TimestampMixin, Base):
    """操作日志：无软删除（审计数据必须保留）。"""

    __tablename__ = "sys_operation_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    operator_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    operator_name: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    module: Mapped[str] = mapped_column(String(64), nullable=False, comment="模块")
    action: Mapped[str] = mapped_column(String(64), nullable=False, comment="动作")
    target_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    before_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    after_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    params_masked: Mapped[str | None] = mapped_column(Text, nullable=True, comment="脱敏后的请求参数")
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ua: Mapped[str | None] = mapped_column(String(512), nullable=True)
    result: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False, comment="1 成功 0 失败")
    error_msg: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cost_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        Index("idx_oplog_module_time", "module", "created_at"),
        Index("idx_oplog_operator_time", "operator_id", "created_at"),
        Index("idx_oplog_result", "result", "created_at"),
    )


class SysConfig(EntityMixin, Base):
    __tablename__ = "sys_config"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    config_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    config_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_type: Mapped[str] = mapped_column(String(16), default="string", nullable=False, comment="string/int/bool/json")
    group_name: Mapped[str] = mapped_column(String(64), default="common", nullable=False)
    is_secret: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False, comment="1 需掩码/加密")
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (Index("idx_config_group", "group_name"),)


class SysDict(EntityMixin, Base):
    __tablename__ = "sys_dict"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dict_type: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    dict_name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)


class SysDictItem(EntityMixin, Base):
    __tablename__ = "sys_dict_item"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dict_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    item_key: Mapped[str] = mapped_column(String(64), nullable=False)
    item_value: Mapped[str] = mapped_column(String(128), nullable=False)
    color: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="前端标签颜色")
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (UniqueConstraint("dict_type", "item_key", name="uk_dict_item"),)


class SysMessage(EntityMixin, Base):
    """站内消息（FR-048）。"""

    __tablename__ = "sys_message"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    biz_type: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="alert/dispatch/system")
    biz_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_read: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("idx_message_user_read", "user_id", "is_read"),)


class SysModel(EntityMixin, Base):
    """大模型配置（FR-052）：支持登记多个模型，按需启用并指定「当前使用」。

    `api_key` 以 Fernet 加密落库（`enc:v1:` 前缀），任何接口响应只返回掩码（NFR-008）。
    """

    __tablename__ = "sys_model"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="模型名称，如 deepseek-chat")
    model_type: Mapped[str] = mapped_column(
        String(32), default="deepseek", nullable=False, comment="deepseek/openai/qwen/ollama/custom"
    )
    api_base: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="API 地址")
    api_key: Mapped[str | None] = mapped_column(String(512), nullable=True, comment="加密存储的 API 密钥")
    temperature: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=Decimal("0.20"), nullable=False)
    max_tokens: Mapped[int] = mapped_column(Integer, default=2048, nullable=False)
    top_p: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=Decimal("1.00"), nullable=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    is_enabled: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    is_default: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False, comment="1 表示当前使用")
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (
        Index("idx_model_enabled", "is_enabled", "is_default"),
        Index("idx_model_type", "model_type"),
    )
