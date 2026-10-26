"""关键词域模型：主体词、负面触发词、组合规则、白名单。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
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


class MonitorSubject(EntityMixin, Base):
    """主体词：如「深大食堂」「深圳大学热水」。"""

    __tablename__ = "monitor_subject"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    word: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, comment="主体词")
    alias: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="别名，逗号分隔")
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_enabled: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    hit_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, comment="命中数量统计")
    sense_level: Mapped[int | None] = mapped_column(SmallInteger, nullable=True, comment="灵敏度覆盖 1低 2中 3高")
    last_hit_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    owner_dept: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="默认派单部门")

    __table_args__ = (Index("idx_subject_enabled", "is_enabled", "deleted_at"),)


class MonitorNegativeWord(EntityMixin, Base):
    """负面触发词：如「难吃」「太贵」「投诉」。"""

    __tablename__ = "monitor_negative_word"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    word: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    weight: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False, default=Decimal("1.00"), comment="风险权重")
    category: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="价格/卫生/服务/安全")
    is_enabled: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    hit_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False, comment="manual/ai_recommend")
    last_hit_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("idx_negword_enabled", "is_enabled", "deleted_at"),)


class MonitorKeywordRule(EntityMixin, Base):
    """组合规则：主体词 + 负面词 的匹配约束。"""

    __tablename__ = "monitor_keyword_rule"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    subject_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("monitor_subject.id"), nullable=False)
    negative_word_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("monitor_negative_word.id"), nullable=False)
    match_window: Mapped[int] = mapped_column(Integer, default=30, nullable=False, comment="同句或 N 字窗口内命中")
    enable_negation: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False, comment="1 启用否定抑制")
    whitelist: Mapped[str | None] = mapped_column(Text, nullable=True, comment="豁免短语，逗号分隔")
    min_weight: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False, default=Decimal("0.00"), comment="触发所需最小权重和")
    is_enabled: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    hit_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    __table_args__ = (
        UniqueConstraint("subject_id", "negative_word_id", name="uk_rule_subject_word"),
        Index("idx_rule_enabled", "is_enabled"),
    )


class MonitorNegativeWordAlias(EntityMixin, Base):
    """负面词的变体 / 近义 / 错字写法（v1.27 内容审核）。

    用于识别规避写法与同义表达：
      - `synonym` 近义：曝光 → 揭露 / 爆料（语义等价，权重沿用主词）
      - `variant` 变体：曝光 → 曝 光 / 曝*光（归一化已能还原大部分，这里覆盖拆字表达）
      - `typo`    错字：投诉 → 投述 / 投宿（同音或形近误写）

    命中后 `variant_type` 会写入审核流水，便于观察「靠哪个变体抓到的」。
    """

    __tablename__ = "monitor_negative_word_alias"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    word_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("monitor_negative_word.id"), nullable=False, comment="所属负面词"
    )
    alias: Mapped[str] = mapped_column(String(64), nullable=False, comment="变体/近义写法")
    variant_type: Mapped[str] = mapped_column(
        String(16), default="synonym", nullable=False, comment="synonym/variant/typo"
    )
    is_enabled: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    hit_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    last_hit_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("word_id", "alias", name="uk_alias_word_alias"),
        Index("idx_alias_enabled", "is_enabled", "deleted_at"),
    )


class MonitorWhitelist(EntityMixin, Base):
    """全局白名单短语：命中即豁免，不入库。"""

    __tablename__ = "monitor_whitelist"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    phrase: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_enabled: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
