"""内容审核服务（v1.27）：分级结论、审核流水与人工复核。

结论口径（三级处理策略）：

    pass    命中权重低于复核阈值 —— 正常入库，按原流程触发预警；
    review  命中权重 ≥ 复核阈值 —— 入库并挂起复核（**不推送预警**），人工确认后放行；
    block   命中权重 ≥ 拦截阈值（或安全类词叠加达标）—— 入库但**冻结**：
            不计入统计（`stats.py` 统一排除）、不推送预警、不派单，必须人工确认。

为什么 block 不物理丢弃：舆情系统的值是「留证」。直接丢弃会同时丢掉申诉依据、
漏报复盘样本与规则迭代数据；冻结后对外表现与拦截一致，但内容可追溯。

可信度来自三处：规则权重（词表 × 变体）、语义复核（LLM 判定非负面可降级）、
人工复核（最终裁决）。三者都写进 `moderation_log`，用于追溯与规则迭代。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.core.timeutil import now
from app.models.moderation import ModerationLog
from app.models.post import YuqingAnalysis, YuqingPost
from app.services import config_service
from app.services.matcher import MatchOutcome

logger = get_logger(__name__)

PASS = "pass"
REVIEW = "review"
BLOCK = "block"

#: 命中字段中文名
FIELD_LABELS = {"title": "标题", "content": "正文", "comments": "评论"}
#: 复核状态
REVIEW_NONE = "none"
REVIEW_PENDING = "pending"
REVIEW_CONFIRMED = "confirmed"
REVIEW_REJECTED = "rejected"


@dataclass(frozen=True)
class Decision:
    """一次审核判定：结论 + 依据 + 当时的阈值（阈值随配置变化，必须一起留痕）。"""

    conclusion: str
    reason: str
    weight: float
    block_weight: float
    review_weight: float

    @property
    def needs_human(self) -> bool:
        return self.conclusion in (REVIEW, BLOCK)

    @property
    def frozen(self) -> bool:
        return self.conclusion == BLOCK


#: 阈值缓存：批量入库时每条都读 sys_config 会多出 N 次查询，60 秒内复用
_threshold_cache: tuple[float, float, float] | None = None
_THRESHOLD_TTL_SECONDS = 60


def thresholds(db: Session | None = None) -> tuple[float, float]:
    """(拦截阈值, 复核阈值)：优先取 sys_config，回落 settings，并保证复核阈值不高于拦截。"""
    global _threshold_cache

    block = float(settings.MODERATION_BLOCK_WEIGHT)
    review = float(settings.MODERATION_REVIEW_WEIGHT)
    if db is not None:
        import time

        now_ts = time.monotonic()
        if _threshold_cache is not None and now_ts - _threshold_cache[0] < _THRESHOLD_TTL_SECONDS:
            return _threshold_cache[1], _threshold_cache[2]
        block = float(config_service.get_value(db, "moderation_block_weight", block) or block)
        review = float(config_service.get_value(db, "moderation_review_weight", review) or review)
        if review > block:
            review = block
        _threshold_cache = (now_ts, block, review)
        return block, review
    if review > block:
        review = block
    return block, review


def evaluate(
    match: MatchOutcome,
    *,
    llm_negative: bool | None = None,
    db: Session | None = None,
) -> Decision:
    """按规则权重与语义复核结论判定 pass / review / block。

    优先级：未命中 → pass；权重达拦截线（或安全类词叠加达标）→ block；
    语义复核明确非负面 → 降级 pass（拦截线以上除外，仍交人工）；
    权重达复核线 → review；否则 pass。
    """
    block_w, review_w = thresholds(db)
    if not match.hit:
        return Decision(PASS, "未命中「主体词 + 负面词」组合", 0.0, block_w, review_w)

    weight = round(match.unique_weight or match.matched_weight, 2)
    safety_hit = (match.category or "") == "安全" and weight >= review_w

    if weight >= block_w:
        # 规则要冻结、语义复核却说非负面 —— 两者冲突时交人工，不自动冻结也不静默放行
        if llm_negative is False:
            return Decision(
                REVIEW,
                f"命中权重 {weight:.2f} 达拦截线，但语义复核判定非负面，转人工复核",
                weight,
                block_w,
                review_w,
            )
        return Decision(BLOCK, f"命中权重 {weight:.2f} ≥ 拦截阈值 {block_w:.2f}", weight, block_w, review_w)
    if safety_hit:
        return Decision(
            BLOCK,
            f"命中安全类关键词，权重 {weight:.2f} ≥ 复核阈值 {review_w:.2f}",
            weight,
            block_w,
            review_w,
        )
    if llm_negative is False:
        return Decision(
            PASS, f"语义复核判定非负面，规则命中 {weight:.2f} 降级放行", weight, block_w, review_w
        )
    if weight >= review_w:
        return Decision(REVIEW, f"命中权重 {weight:.2f} ≥ 复核阈值 {review_w:.2f}", weight, block_w, review_w)
    return Decision(
        PASS, f"命中权重 {weight:.2f} 低于复核阈值 {review_w:.2f}", weight, block_w, review_w
    )


def _snippet(title: str | None, content: str | None, comments: str | None, match: MatchOutcome) -> str:
    """命中片段：优先截取命中位置附近，便于人工复核时不必再点开原文。"""
    pieces = []
    for name, value in (("title", title), ("content", content), ("comments", comments)):
        if not value:
            continue
        field_hits = [hit for hit in match.hits if hit.field == name]
        if field_hits:
            pos = field_hits[0].pos
            start = max(0, pos - 20)
            pieces.append(f"[{FIELD_LABELS[name]}] …{value[start:pos + 40]}…")
    text = " / ".join(pieces) if pieces else ((title or content or "")[:80])
    return text[:200]


def record(
    db: Session,
    *,
    post: YuqingPost,
    match: MatchOutcome,
    decision: Decision,
    title: str | None = None,
    content: str | None = None,
    comments: str | None = None,
    risk_score: int | None = None,
    llm_model: str | None = None,
    rule_version: str | None = None,
    cost_ms: int = 0,
) -> ModerationLog:
    """写入一条审核流水（命中才写：未命中的内容根本不进入审核环节）。"""
    row = ModerationLog(
        post_id=post.id,
        post_hash=post.dedup_hash or "",
        platform_code=post.platform_code,
        subject_id=match.subject_id,
        snippet=_snippet(title, content, comments, match),
        conclusion=decision.conclusion,
        reason=decision.reason[:250],
        hit_fields=",".join(match.fields)[:64],
        matched_words=",".join(match.matched_words)[:512],
        variant_types=",".join(match.variants)[:128],
        matched_weight=decision.weight,
        risk_score=risk_score,
        rule_version=rule_version,
        llm_model=llm_model,
        review_status=REVIEW_PENDING if decision.needs_human else REVIEW_NONE,
        cost_ms=cost_ms,
    )
    db.add(row)
    return row


# ---------------------------------------------------------------- 查询


def _log_query(
    *,
    conclusion: str | None = None,
    keyword: str | None = None,
    platform_code: str | None = None,
    review_status: str | None = None,
    days: int = 7,
):
    stmt = select(ModerationLog).where(ModerationLog.deleted_at.is_(None))
    if conclusion:
        stmt = stmt.where(ModerationLog.conclusion == conclusion)
    if review_status:
        stmt = stmt.where(ModerationLog.review_status == review_status)
    if platform_code:
        stmt = stmt.where(ModerationLog.platform_code == platform_code)
    if keyword:
        stmt = stmt.where(ModerationLog.matched_words.like(f"%{keyword}%"))
    if days > 0:
        stmt = stmt.where(ModerationLog.created_at >= now() - timedelta(days=days))
    return stmt


def list_logs(
    db: Session,
    *,
    conclusion: str | None = None,
    keyword: str | None = None,
    platform_code: str | None = None,
    review_status: str | None = None,
    days: int = 7,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    """审核流水分页查询（按命中时间倒序）。"""
    stmt = _log_query(
        conclusion=conclusion,
        keyword=keyword,
        platform_code=platform_code,
        review_status=review_status,
        days=days,
    )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(ModerationLog.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return [row.as_dict() for row in rows], int(total)


def logs_stats(db: Session, *, days: int = 7) -> dict[str, Any]:
    """审核统计：结论分布、待复核数、命中词 Top、变体命中占比（用于规则迭代）。"""
    stmt = _log_query(days=days)
    rows = db.execute(stmt.order_by(ModerationLog.id.desc()).limit(5000)).scalars().all()

    conclusions = {PASS: 0, REVIEW: 0, BLOCK: 0}
    word_counter: dict[str, int] = {}
    variant_counter: dict[str, int] = {}
    for row in rows:
        conclusions[row.conclusion] = conclusions.get(row.conclusion, 0) + 1
        for word in (row.matched_words or "").split(","):
            if word:
                word_counter[word] = word_counter.get(word, 0) + 1
        for variant in (row.variant_types or "").split(","):
            if variant:
                variant_counter[variant] = variant_counter.get(variant, 0) + 1

    pending = db.execute(
        select(func.count())
        .select_from(YuqingPost)
        .where(
            YuqingPost.deleted_at.is_(None),
            YuqingPost.review_status == REVIEW_PENDING,
        )
    ).scalar_one()

    top_words = sorted(word_counter.items(), key=lambda item: item[1], reverse=True)[:10]
    return {
        "days": days,
        "sampled": len(rows),
        "conclusions": conclusions,
        "pendingReview": int(pending),
        "topWords": [{"word": word, "count": count} for word, count in top_words],
        "variantTypes": [
            {"variant": variant, "count": count}
            for variant, count in sorted(variant_counter.items(), key=lambda item: item[1], reverse=True)
        ],
    }


def list_pending(
    db: Session, *, page: int = 1, page_size: int = 20
) -> tuple[list[dict[str, Any]], int]:
    """待人工复核队列：block（冻结）排在前面，其余按风险分倒序。"""
    stmt = select(YuqingPost).where(
        YuqingPost.deleted_at.is_(None),
        YuqingPost.review_status == REVIEW_PENDING,
    )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(
            (YuqingPost.moderation_conclusion == BLOCK).desc(),
            YuqingPost.id.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).scalars().all()

    items: list[dict[str, Any]] = []
    for row in rows:
        analysis = db.execute(
            select(YuqingAnalysis).where(YuqingAnalysis.post_id == row.id)
        ).scalar_one_or_none()
        items.append(
            {
                "id": row.id,
                "title": row.title,
                "content": (row.content or "")[:200],
                "platformCode": row.platform_code,
                "matchedWords": [w for w in (row.matched_words or "").split(",") if w],
                "conclusion": row.moderation_conclusion,
                "reviewStatus": row.review_status,
                "riskScore": analysis.risk_score if analysis else None,
                "publishedAt": row.publish_time.strftime("%Y-%m-%d %H:%M:%S") if row.publish_time else None,
            }
        )
    return items, int(total)


# ---------------------------------------------------------------- 人工复核


def review(
    db: Session,
    post: YuqingPost,
    *,
    action: str,
    user: Any = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """人工复核裁决（复核闭环的落点）。

    - `confirm`：确认真实负面 → 解除冻结（block 降为 pass），按当前风险分补触发预警；
    - `reject` ：判定误报 → 标记误报（不计统计、撤回预警），并把裁决写回审核流水，
      供「某变体/某词误杀率」统计与规则迭代使用。
    """
    from app.services import alert_service, post_service

    if post.review_status != REVIEW_PENDING:
        raise ValueError("该内容不处于待复核状态")

    log = db.execute(
        select(ModerationLog)
        .where(ModerationLog.post_id == post.id, ModerationLog.deleted_at.is_(None))
        .order_by(ModerationLog.id.desc())
    ).scalars().first()

    if action == "confirm":
        was_blocked = post.moderation_conclusion == BLOCK
        post.review_status = REVIEW_CONFIRMED
        if was_blocked:
            post.moderation_conclusion = PASS
        if log is not None:
            log.review_status = REVIEW_CONFIRMED
            log.reason = f"{log.reason or ''}｜人工确认放行"[:250]
        analysis = db.execute(
            select(YuqingAnalysis).where(YuqingAnalysis.post_id == post.id)
        ).scalar_one_or_none()
        if was_blocked and analysis is not None:
            alert_service.trigger(
                db, post=post, risk_score=analysis.risk_score, subject_id=post.subject_id
            )
        return {
            "id": post.id,
            "reviewStatus": post.review_status,
            "conclusion": post.moderation_conclusion,
        }

    if action == "reject":
        post.review_status = REVIEW_REJECTED
        post.moderation_conclusion = PASS
        if log is not None:
            log.review_status = REVIEW_REJECTED
            log.reason = f"{log.reason or ''}｜人工判误报：{reason or '未填原因'}"[:250]
        analysis = db.execute(
            select(YuqingAnalysis).where(YuqingAnalysis.post_id == post.id)
        ).scalar_one_or_none()
        if analysis is not None and not analysis.is_false_positive:
            post_service.mark_false_positive(db, post.id, user, reason)
        return {
            "id": post.id,
            "reviewStatus": post.review_status,
            "conclusion": post.moderation_conclusion,
        }

    raise ValueError("action 只能是 confirm 或 reject")


__all__ = [
    "BLOCK",
    "Decision",
    "PASS",
    "REVIEW",
    "REVIEW_CONFIRMED",
    "REVIEW_NONE",
    "REVIEW_PENDING",
    "REVIEW_REJECTED",
    "evaluate",
    "list_logs",
    "list_pending",
    "logs_stats",
    "record",
    "review",
    "thresholds",
]
