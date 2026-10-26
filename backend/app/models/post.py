"""舆情域模型：来源、舆情主体、倒排词、分析结果、事件、话题簇、传播图谱、误报池。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    JSON,
    BigInteger,
    DateTime,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, EntityMixin, TimestampMixin


class YuqingSource(EntityMixin, Base):
    """来源平台字典（校园墙 / 微博 / 贴吧 / 小红书 / 官方 / 导入）。"""

    __tablename__ = "yuqing_source"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    type: Mapped[str] = mapped_column(String(32), default="social", nullable=False, comment="social/forum/official/import")
    weight: Mapped[Decimal] = mapped_column(Numeric(4, 2), default=Decimal("1.00"), nullable=False, comment="传播权重")
    is_enabled: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)


class YuqingPost(EntityMixin, Base):
    """舆情主体：仅存命中「主体词 + 负面词」的负面记录。"""

    __tablename__ = "yuqing_post"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True, comment="事件归并 ID")
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str | None] = mapped_column(String(128), nullable=True)
    author_id: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="作者唯一标识，用于传播边")
    platform_code: Mapped[str] = mapped_column(String(32), nullable=False, default="import")
    url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    publish_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="发布时间，统计聚合基准")
    collect_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="采集/入库时间")
    likes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    comments: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    shares: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    subject_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, comment="命中的主体词")
    matched_rule_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    matched_words: Mapped[str | None] = mapped_column(String(512), nullable=True, comment="命中的负面词，逗号分隔")
    source_type: Mapped[str] = mapped_column(String(16), default="import", nullable=False, comment="import/generate/adapter")
    # v1.18：内容形态（post 帖子 / article 图文 / video 视频）。默认 post 保证存量数据口径不变，
    # 微信文章写 article，供列表与统计分析区分「短内容」与「长图文」。
    content_type: Mapped[str] = mapped_column(
        String(16), default="post", server_default=text("'post'"), nullable=False,
        comment="post/article/video",
    )
    collect_task_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    dedup_hash: Mapped[str] = mapped_column(CHAR(40), nullable=False, comment="内容指纹，防重复导入")
    # v1.27：评论正文独立存放。此前 B 站评论被拼进 `content`，
    # 导致「标题 / 正文 / 评论」无法分字段审核，也无法单独统计评论面的风险。
    comments_text: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="评论正文（UGC 独立审核通道）"
    )
    # v1.27 内容审核结论：block = 已冻结（计入拦截、不计入统计、不推送预警、必须人工确认）
    moderation_conclusion: Mapped[str] = mapped_column(
        String(16), default="pass", server_default=text("'pass'"), nullable=False,
        comment="pass/review/block",
    )
    review_status: Mapped[str] = mapped_column(
        String(16), default="none", server_default=text("'none'"), nullable=False,
        comment="none/pending/confirmed/rejected",
    )

    __table_args__ = (
        UniqueConstraint("dedup_hash", name="uk_post_dedup"),
        Index("idx_post_publish", "deleted_at", "publish_time"),
        Index("idx_post_platform", "platform_code", "publish_time"),
        Index("idx_post_subject", "subject_id", "publish_time"),
        Index("idx_post_event", "event_id"),
        Index("idx_post_moderation", "moderation_conclusion", "review_status"),
        Index("ft_post_title_content", "title", "content", mysql_prefix="FULLTEXT", mysql_with_parser="ngram"),
    )


class YuqingPostTerm(TimestampMixin, Base):
    """自建倒排表：jieba 分词结果，支撑关键词检索与命中统计（见 R-05）。"""

    __tablename__ = "yuqing_post_term"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    term: Mapped[str] = mapped_column(String(64), nullable=False)
    field: Mapped[str] = mapped_column(String(16), default="content", nullable=False, comment="title/content/author")
    pos: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="词在原文中的位置")

    __table_args__ = (
        Index("idx_term_post", "term", "post_id"),
        Index("idx_term_postid", "post_id"),
    )


class YuqingAnalysis(EntityMixin, Base):
    """分析结果：情感、等级、风险分、摘要、聚类、传播趋势、向量、误报与归档标记。"""

    __tablename__ = "yuqing_analysis"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="一对一")
    polarity: Mapped[str] = mapped_column(String(8), default="neg", nullable=False, comment="pos/neu/neg")
    polarity_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    emotion_level: Mapped[str] = mapped_column(String(16), default="不满", nullable=False, comment="愤怒/不满/失望/中性")
    negative_level: Mapped[str] = mapped_column(String(16), default="轻微抱怨", nullable=False, comment="轻微抱怨/明显投诉/重大危机")
    risk_score: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False, comment="风险分 0-100")
    risk_dimension_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True, comment="打分明细")
    negative_summary: Mapped[str | None] = mapped_column(String(512), nullable=True, comment="负面核心句")
    cluster_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    spread_trend: Mapped[str] = mapped_column(String(16), default="未知", nullable=False, comment="正在扩散/趋于平缓/即将爆发")
    spread_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary(4096), nullable=True, comment="float32 向量")
    embedding_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dispatch_suggestion: Mapped[str | None] = mapped_column(Text, nullable=True, comment="AI 处置建议")
    #: LLM 复核成功时记录实际模型名（如 deepseek-flash）；否则为 rule-fallback / rule
    model_version: Mapped[str] = mapped_column(String(32), default="rule", nullable=False, comment="模型名/rule/rule-fallback")
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_false_positive: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    false_positive_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    false_positive_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_archived: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)

    __table_args__ = (
        UniqueConstraint("post_id", name="uk_analysis_post"),
        Index("idx_analysis_risk", "risk_score", "analyzed_at"),
        Index("idx_analysis_cluster", "cluster_id"),
        Index("idx_analysis_fp", "is_false_positive", "negative_level"),
        Index("idx_analysis_event", "event_id"),
    )


class YuqingEvent(EntityMixin, Base):
    """事件：跨平台归并后的事件容器（静默期与聚类共用，见 R-02/FR-049）。"""

    __tablename__ = "yuqing_event"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    subject_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    platform_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    post_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    peak_risk_score: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False, comment="active/closed")

    __table_args__ = (
        Index("idx_event_subject", "subject_id", "last_seen_at"),
        Index("idx_event_status", "status", "last_seen_at"),
    )


class YuqingCluster(EntityMixin, Base):
    """热点话题簇。"""

    __tablename__ = "yuqing_cluster"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    keywords: Mapped[str | None] = mapped_column(String(512), nullable=True, comment="簇关键词，逗号分隔")
    heat: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    trend: Mapped[str] = mapped_column(String(16), default="flat", nullable=False, comment="up/flat/down")
    algorithm: Mapped[str] = mapped_column(String(32), default="tfidf-kmeans", nullable=False)
    run_task_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("idx_cluster_window", "window_start", "window_end"),
        Index("idx_cluster_heat", "heat"),
    )


class YuqingPropagationNode(TimestampMixin, Base):
    """传播节点：平台或账号。"""

    __tablename__ = "yuqing_propagation_node"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    post_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    node_type: Mapped[str] = mapped_column(String(16), default="author", nullable=False, comment="platform/author")
    node_key: Mapped[str] = mapped_column(String(128), nullable=False)
    node_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    platform_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    influence_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=Decimal("0.00"), nullable=False)
    is_kol: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    depth: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        Index("idx_node_event", "event_id"),
        Index("idx_node_kol", "is_kol", "influence_score"),
    )


class YuqingPropagationEdge(TimestampMixin, Base):
    """传播边：源节点 -> 目标节点。"""

    __tablename__ = "yuqing_propagation_edge"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_node_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    target_node_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    volume: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    edge_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("idx_edge_event", "event_id"),)


class YuqingFalsePositivePool(TimestampMixin, Base):
    """误报反馈池：用于规则/词典调优（FR-017 / S2）。"""

    __tablename__ = "yuqing_false_positive_pool"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    analysis_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    marked_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    marked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    feedback_used: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)

    __table_args__ = (Index("idx_fp_pool_used", "feedback_used"),)
