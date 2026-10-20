"""情感分析服务：规则打分 + LLM 增强（FR-015/FR-016/FR-022 / FR-037）。

模型模式（可热切换）：
  - `speed`     速度优先：只跑规则，不调用 LLM；
  - `precision` 精度优先：规则打底，LLM 复核风险分/等级/摘要/处置建议。
任何 LLM 异常都回落规则结果并标注 `model_version=rule-fallback`（EDGE-015）。
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import (
    SUGGESTION_TIER_HIGH_MIN,
    SUGGESTION_TIER_NORMAL_MIN,
    SUGGESTION_TIER_URGENT_MIN,
)
from app.core.logging import get_logger
from app.core.timeutil import now
from app.models.post import YuqingAnalysis, YuqingPost
from app.services import config_service, llm, stats
from app.services.matcher import MatchOutcome
from app.services.scoring import (
    LEVEL_COMPLAINT,
    LEVEL_CRISIS,
    LEVEL_MINOR,
    PostSignal,
    ScoreResult,
    score_post,
)

logger = get_logger(__name__)

VALID_EMOTIONS = {"愤怒", "不满", "失望", "中性"}
VALID_LEVELS = {LEVEL_MINOR, LEVEL_COMPLAINT, LEVEL_CRISIS}

_LEVEL_RULE = (
    "风险分口径：0-49 轻微抱怨；50-69 明显投诉；70-89 明显投诉；90-100 重大危机。"
    "情绪强度只能取：愤怒 / 不满 / 失望 / 中性。"
)

SYSTEM_PROMPT = (
    "你是校园负面舆情分析助手。只输出 JSON，不要输出解释文字或 Markdown 代码块。"
)


def build_prompt(post: YuqingPost, rule: ScoreResult, match: MatchOutcome | None) -> str:
    matched = "、".join(rule.signals.get("负面词") or []) or "无"
    return (
        "请对下面这条疑似校园负面舆情进行复核，输出 JSON：\n"
        '{"isNegative": true/false——正文是否确实表达了针对主体的负面情绪、负面影响或负面事实，'
        '"notNegativeReason": "isNegative 为 false 时必填，20 字内说明（如：疑问求助/正面语境/与主体无关/客观陈述）", '
        '"riskScore": 0-100 整数, "emotionLevel": "愤怒|不满|失望|中性", '
        '"negativeLevel": "轻微抱怨|明显投诉|重大危机", '
        '"negativeSummary": "不超过 60 字的负面核心句", '
        '"dispatchSuggestion": "不超过 120 字的处置建议", '
        '"riskDimensions": {"传播风险":0-10, "影响范围":0-10, "处置紧急度":0-10}}\n\n'
        f"{_LEVEL_RULE}\n"
        "判定标准（严格口径，宁缺毋滥）：\n"
        "1. 疑问/求助/咨询帖（问是否存在、怎么样、有没有）不是负面断言，isNegative=false；\n"
        "2. 命中的负面词处于正面语境（如「宿舍曝光…四人间超爽」里的「曝光」）时 isNegative=false；\n"
        "3. 官网、百科、招生简章、通知公告等中性信息 isNegative=false；\n"
        "4. 只有明确表达不满、投诉、损害、风险的事实或情绪才算负面。\n"
        f"规则引擎初判：风险分 {rule.risk_score}，等级 {rule.negative_level}，"
        f"情绪 {rule.emotion_level}，命中负面词：{matched}（关键词命中不等于负面，请按语义复核）。\n\n"
        f"平台：{post.platform_code}\n作者：{post.author or '未知'}\n"
        f"标题：{post.title}\n正文：{post.content[:800]}\n"
        f"互动数据：点赞 {post.likes} / 评论 {post.comments} / 转发 {post.shares}"
    )


def _sanitize_llm_result(data: dict[str, Any], rule: ScoreResult) -> dict[str, Any]:
    """校验 LLM 输出，非法字段一律回落规则结果（EDGE-015）。

    v1.7 严格口径：LLM 明确判定 isNegative=false（非负面）时，强制压分为
    观察级（≤20，低于预警线 50），摘要记录判定原因，避免关键词误命中触发预警。
    """
    result: dict[str, Any] = {
        "risk_score": rule.risk_score,
        "emotion_level": rule.emotion_level,
        "negative_level": rule.negative_level,
        "negative_summary": rule.negative_summary,
        "dispatch_suggestion": None,
        "dimensions": rule.dimensions,
        #: 语义复核结论：与「负面等级」解耦，供展示层区分「非负面」标签。
        "is_negative": True,
    }
    is_negative = data.get("isNegative")
    if is_negative is False:
        not_negative_reason = str(data.get("notNegativeReason") or "LLM 判定非负面").strip()
        result["risk_score"] = min(rule.risk_score, 20)
        result["emotion_level"] = "中性"
        result["negative_level"] = LEVEL_MINOR
        result["is_negative"] = False
        result["negative_summary"] = f"非负面（{not_negative_reason}）：{(rule.negative_summary or '')[:40]}"
        result["dispatch_suggestion"] = (
            f"LLM 复核判定非负面（{not_negative_reason}），纳入观察，无需处置。"
        )
        return result
    try:
        score = int(data.get("riskScore", rule.risk_score))
        result["risk_score"] = max(0, min(100, score))
    except (TypeError, ValueError):
        pass
    emotion = str(data.get("emotionLevel") or "").strip()
    if emotion in VALID_EMOTIONS:
        result["emotion_level"] = emotion
    level = str(data.get("negativeLevel") or "").strip()
    if level in VALID_LEVELS:
        result["negative_level"] = level
    summary = str(data.get("negativeSummary") or "").strip()
    if summary:
        result["negative_summary"] = summary[:500]
    suggestion = str(data.get("dispatchSuggestion") or "").strip()
    if suggestion:
        result["dispatch_suggestion"] = suggestion[:1000]
    dims = data.get("riskDimensions")
    if isinstance(dims, dict) and dims:
        merged = dict(rule.dimensions)
        for key, value in dims.items():
            try:
                merged[f"LLM-{key}"] = float(value)
            except (TypeError, ValueError):
                continue
        result["dimensions"] = merged
    return result


def rule_only_suggestion(rule: ScoreResult, dept: str | None) -> str:
    """LLM 不可用时的规则化处置建议模板（FR-022 降级）。"""
    if rule.risk_score >= SUGGESTION_TIER_URGENT_MIN:
        action = "建议 30 分钟内升级至分管领导，同步发布官方说明并启动线下核查"
    elif rule.risk_score >= SUGGESTION_TIER_HIGH_MIN:
        action = "建议 2 小时内由责任部门核实，准备统一口径回应"
    elif rule.risk_score >= SUGGESTION_TIER_NORMAL_MIN:
        action = "建议当日跟进核实，视情况在评论区公开回应"
    else:
        action = "建议纳入日常观察，持续跟踪是否升温"
    target = dept or "责任部门"
    return (
        f"风险分 {rule.risk_score}（{rule.negative_level}，情绪：{rule.emotion_level}，"
        f"传播趋势：{rule.spread_trend}）。{action}；责任部门：{target}。"
    )


def _rule_final(rule: ScoreResult) -> dict[str, Any]:
    """规则打分的默认结果集（LLM 复核成功时会被 `_sanitize_llm_result` 覆盖）。"""
    return {
        "risk_score": rule.risk_score,
        "emotion_level": rule.emotion_level,
        "negative_level": rule.negative_level,
        "negative_summary": rule.negative_summary,
        "dispatch_suggestion": None,
        "dimensions": rule.dimensions,
        "is_negative": True,
    }


def _llm_final(
    db: Session,
    post: YuqingPost,
    rule: ScoreResult,
    match: MatchOutcome | None,
    use_llm: bool,
) -> tuple[dict[str, Any] | None, str]:
    """尝试 LLM 复核，返回 (LLM 结果 | None, model_version)。

    `model_version` 的三态口径（FR-016）：
      - 复核成功 → 真实模型名（如 `deepseek-flash`）；
      - 已启用但调用失败/超时/熔断 → `rule-fallback`；
      - 未启用或速度模式 → `rule`，表示「本就没打算调 LLM」。
    """
    mode = str(config_service.get_value(db, "model_mode", "precision") or "precision")
    if not (use_llm and mode != "speed" and config_service.llm_enhance_enabled(db)):
        return None, llm.MODEL_RULE
    if not llm.available():
        return None, (llm.MODEL_RULE_FALLBACK if llm.settings.llm_enabled else llm.MODEL_RULE)
    data, used_model = llm.chat_json_with_model(build_prompt(post, rule, match), system=SYSTEM_PROMPT)
    if not data:
        return None, llm.MODEL_RULE_FALLBACK
    return _sanitize_llm_result(data, rule), llm.format_model_version(used_model)


def _fallback_suggestion(rule: ScoreResult, final: dict[str, Any], owner_dept: str | None) -> str:
    """LLM 未给出派单建议时按最终分数用规则生成，保证详情页总有可执行建议。"""
    return rule_only_suggestion(
        ScoreResult(
            risk_score=final["risk_score"],
            negative_level=final["negative_level"],
            emotion_level=final["emotion_level"],
            polarity=rule.polarity,
            polarity_score=rule.polarity_score,
            spread_score=rule.spread_score,
            spread_trend=rule.spread_trend,
            negative_summary=final["negative_summary"],
        ),
        owner_dept,
    )


def _upsert_row(
    db: Session,
    post: YuqingPost,
    rule: ScoreResult,
    final: dict[str, Any],
    model_version: str,
) -> YuqingAnalysis:
    """写入（或更新）`yuqing_analysis`，保持「一条舆情一条分析」的幂等口径。"""
    row = db.execute(
        select(YuqingAnalysis).where(
            YuqingAnalysis.post_id == post.id, YuqingAnalysis.deleted_at.is_(None)
        )
    ).scalar_one_or_none()
    if row is None:
        row = YuqingAnalysis(post_id=post.id)
        db.add(row)

    row.polarity = rule.polarity
    row.polarity_score = Decimal(str(rule.polarity_score))
    row.emotion_level = final["emotion_level"]
    row.negative_level = final["negative_level"]
    row.risk_score = int(final["risk_score"])
    row.risk_dimension_json = {
        "dimensions": final["dimensions"],
        "signals": rule.signals,
        "isNegative": bool(final.get("is_negative", True)),
    }
    row.negative_summary = final["negative_summary"]
    row.spread_score = Decimal(str(rule.spread_score))
    row.spread_trend = rule.spread_trend
    row.event_id = post.event_id
    row.dispatch_suggestion = final["dispatch_suggestion"]
    row.model_version = model_version
    row.analyzed_at = now()
    db.flush()
    return row


def analyze(
    db: Session,
    post: YuqingPost,
    match: MatchOutcome | None = None,
    *,
    platform_weight: float = 1.0,
    owner_dept: str | None = None,
    use_llm: bool = True,
) -> YuqingAnalysis:
    """对单条舆情执行分析并写入 `yuqing_analysis`（幂等：已存在则更新）。

    编排顺序：规则打分 → LLM 复核（可选，失败降级）→ 派单建议兜底 → 落库。
    """
    signal = PostSignal(
        title=post.title or "",
        content=post.content or "",
        likes=post.likes or 0,
        comments=post.comments or 0,
        shares=post.shares or 0,
        platform_weight=platform_weight,
        author=post.author,
    )
    rule = score_post(signal, match)

    final = _rule_final(rule)
    enhanced, model_version = _llm_final(db, post, rule, match, use_llm)
    if enhanced:
        final = enhanced
    if not final.get("dispatch_suggestion"):
        final["dispatch_suggestion"] = _fallback_suggestion(rule, final, owner_dept)

    return _upsert_row(db, post, rule, final, model_version)


def is_non_negative(row: YuqingAnalysis | None) -> bool:
    """是否为「语义复核判定非负面」的观察级记录。

    与 0-49 分的「轻微抱怨」档位解耦：这类记录风险分被压到 ≤20 便于观察，
    但不应在展示层被读成负面等级。优先读打分落库时写入的 `isNegative` 标记；
    v1.7~本版之前的历史数据没有该标记，用摘要前缀 + 观察级分数兜底识别。
    """
    if row is None:
        return False
    extra = row.risk_dimension_json if isinstance(row.risk_dimension_json, dict) else {}
    if "isNegative" in extra:
        return not bool(extra["isNegative"])
    return bool(
        (row.negative_summary or "").startswith("非负面（")
        and int(row.risk_score or 0) <= 20
    )


def analysis_to_dict(row: YuqingAnalysis | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "polarity": row.polarity,
        "polarityScore": float(row.polarity_score or 0),
        "emotionLevel": row.emotion_level,
        "negativeLevel": row.negative_level,
        "isNegative": not is_non_negative(row),
        "riskScore": row.risk_score,
        "riskDimensions": (row.risk_dimension_json or {}).get("dimensions"),
        "signals": (row.risk_dimension_json or {}).get("signals"),
        "negativeSummary": row.negative_summary,
        "spreadTrend": row.spread_trend,
        "spreadScore": float(row.spread_score or 0),
        "dispatchSuggestion": row.dispatch_suggestion,
        "modelVersion": row.model_version,
        "analyzedAt": row.analyzed_at.strftime("%Y-%m-%d %H:%M:%S") if row.analyzed_at else None,
        "isFalsePositive": bool(row.is_false_positive),
        "isArchived": bool(row.is_archived),
        "hasEmbedding": row.embedding is not None,
        "embeddingModel": row.embedding_model,
    }


def summary_stats(db: Session, start, end, group_by: str = "negativeLevel") -> dict[str, Any]:
    """情感分布 / 情绪强度分布 / 等级分布（FR-023 / FR-034）。"""
    column_map = {
        "negativeLevel": YuqingAnalysis.negative_level,
        "emotionLevel": YuqingAnalysis.emotion_level,
        "polarity": YuqingAnalysis.polarity,
    }
    column = column_map.get(group_by, YuqingAnalysis.negative_level)
    stmt = (
        select(column, func_count())
        .join(YuqingPost, YuqingPost.id == YuqingAnalysis.post_id)
        .where(
            stats.ANALYSIS_ALIVE_CONDITION,
            *stats.effective_conditions(start, end),
        )
        .group_by(column)
    )
    rows = db.execute(stmt).all()
    total = sum(int(row[1]) for row in rows) or 1
    distribution = [
        {"name": row[0] or "未知", "value": int(row[1]), "ratio": round(int(row[1]) * 100 / total, 2)}
        for row in rows
    ]
    avg_risk = db.execute(
        select(func_avg())
        .select_from(YuqingAnalysis)
        .join(YuqingPost, YuqingPost.id == YuqingAnalysis.post_id)
        .where(
            stats.ANALYSIS_ALIVE_CONDITION,
            *stats.effective_conditions(start, end),
        )
    ).scalar()
    return {
        "groupBy": group_by,
        "total": int(total) if rows else 0,
        "averageRiskScore": round(float(avg_risk or 0), 2),
        "distribution": distribution,
    }


def func_count():
    from sqlalchemy import func

    return func.count()


def func_avg():
    from sqlalchemy import func

    return func.avg(YuqingAnalysis.risk_score)


def explain_fallback() -> dict[str, Any]:
    """当前分析链路状态，供前端展示「AI 增强未启用」提示。"""
    return {
        "llm": llm.llm_status(),
        "ruleEngine": "jieba 分词 + 词典权重 + 传播热度加权",
        "modes": {"speed": "速度优先（仅规则）", "precision": "精度优先（规则 + LLM 复核）"},
    }


def parse_dimensions(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}
