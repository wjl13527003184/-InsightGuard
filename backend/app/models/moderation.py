"""内容审核域模型（v1.27）：审核流水。

与 `sys_operation_log` 的分工：
  - `sys_operation_log`：**人工操作**审计（谁改了谁、改了什么）；
  - `moderation_log`：**内容判定**流水（这条内容被判定成什么、依据哪些词/变体、
    用的是哪一版规则与哪个模型），用于追溯与规则迭代。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import CHAR, BigInteger, Index, Integer, Numeric, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, EntityMixin


class ModerationLog(EntityMixin, Base):
    """一次「命中判定」的完整留痕（pass / review / block）。"""

    __tablename__ = "moderation_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    post_id: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, comment="命中的舆情 ID；拦截后仍入库故一般有值"
    )
    post_hash: Mapped[str] = mapped_column(CHAR(40), nullable=False, comment="内容指纹")
    platform_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    subject_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True, comment="命中片段（脱敏后截断）")

    conclusion: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="pass/review/block"
    )
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hit_fields: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="命中字段，逗号分隔：title/content/comments"
    )
    matched_words: Mapped[str | None] = mapped_column(String(512), nullable=True)
    variant_types: Mapped[str | None] = mapped_column(
        String(128), nullable=True, comment="命中的变体类型，逗号分隔：exact/inserted/synonym/typo"
    )
    matched_weight: Mapped[float] = mapped_column(
        Numeric(6, 2), default=0, nullable=False, comment="不同负面词的权重和"
    )
    risk_score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    rule_version: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="规则指纹（规则条数+更新时间）"
    )
    llm_model: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="LLM 模型或 rule")
    review_status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False,
        comment="pending/confirmed/rejected/none（pass 为 none）",
    )
    cost_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        Index("idx_moderation_conclusion", "conclusion", "created_at"),
        Index("idx_moderation_post", "post_id"),
        Index("idx_moderation_hash", "post_hash"),
        Index("idx_moderation_review", "review_status", "created_at"),
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "postId": self.post_id,
            "platformCode": self.platform_code,
            "subjectId": self.subject_id,
            "snippet": self.snippet,
            "conclusion": self.conclusion,
            "reason": self.reason,
            "hitFields": [item for item in (self.hit_fields or "").split(",") if item],
            "matchedWords": [item for item in (self.matched_words or "").split(",") if item],
            "variantTypes": [item for item in (self.variant_types or "").split(",") if item],
            "matchedWeight": float(self.matched_weight or 0),
            "riskScore": self.risk_score,
            "ruleVersion": self.rule_version,
            "llmModel": self.llm_model,
            "reviewStatus": self.review_status,
            "costMs": self.cost_ms,
            "createdAt": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else None,
        }


__all__ = ["ModerationLog"]
