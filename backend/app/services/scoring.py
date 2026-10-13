"""规则打分引擎：风险分、负面等级、情绪强度、传播趋势、负面摘要。

对应 FR-015 与附录 12.3 的唯一口径：
    0–49   轻微抱怨（不预警）
    50–69  明显投诉（低档：站内信 + 邮件）
    70–89  明显投诉（中档：短信）
    90–100 重大危机（高档：电话 + 短信 + 邮件）
纯函数实现，便于单元测试（NFR-017）。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from app.core.constants import (
    NEGATIVE_LEVEL_MIN_COMPLAINT,
    NEGATIVE_LEVEL_MIN_CRISIS,
    POLARITY_NEGATIVE_MIN,
    SPREAD_TREND_EXPLODING_MIN,
    SPREAD_TREND_SPREADING_MIN,
)
from app.services.matcher import MatchOutcome, split_sentences

# ---------------------------------------------------------------- 词典

#: 愤怒类信号
ANGRY_WORDS = (
    "曝光", "投诉", "举报", "欺骗", "维权", "黑心", "无良", "愤怒", "气死", "过分",
    "退钱", "诈骗", "垃圾", "恶心", "严查", "追责", "必须处理", "忍无可忍",
)
#: 失望类信号
DISAPPOINTED_WORDS = (
    "失望", "寒心", "心凉", "再也不", "算了", "无奈", "无语", "寒了心", "懒得",
)
#: 不满类信号（默认档）
DISSATISFIED_WORDS = (
    "不满", "太贵", "难吃", "涨价", "缩水", "减量", "排队", "脏", "异味", "没人管",
    "差评", "坑", "糊弄", "敷衍", "投诉无门",
)
#: 安全与财产类高风险信号
SAFETY_WORDS = ("食物中毒", "中毒", "受伤", "坍塌", "漏电", "起火", "安全", "事故", "虫子", "苍蝇", "老鼠", "异物")
FINANCE_WORDS = ("收费", "退费", "乱收费", "扣费", "涨价", "价格", "钱", "费用", "押金")

EMOTION_ANGRY = "愤怒"
EMOTION_DISSATISFIED = "不满"
EMOTION_DISAPPOINTED = "失望"
EMOTION_NEUTRAL = "中性"

LEVEL_MINOR = "轻微抱怨"
LEVEL_COMPLAINT = "明显投诉"
LEVEL_CRISIS = "重大危机"

TREND_EXPLODING = "即将爆发"
TREND_SPREADING = "正在扩散"
TREND_FLAT = "趋于平缓"
TREND_UNKNOWN = "未知"


@dataclass
class PostSignal:
    """打分输入信号（与 ORM 解耦，便于测试）。"""

    title: str = ""
    content: str = ""
    likes: int = 0
    comments: int = 0
    shares: int = 0
    platform_weight: float = 1.0
    author: str | None = None


@dataclass
class ScoreResult:
    risk_score: int
    negative_level: str
    emotion_level: str
    polarity: str
    polarity_score: float
    spread_score: float
    spread_trend: str
    negative_summary: str
    dimensions: dict[str, float] = field(default_factory=dict)
    signals: dict[str, list[str]] = field(default_factory=dict)


def _count_hits(text: str, words: tuple[str, ...]) -> tuple[int, list[str]]:
    hits: list[str] = []
    for word in words:
        if word in text:
            hits.append(word)
    return len(hits), hits


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _dedup(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


def extract_negative_summary(text: str, matched_words: list[str]) -> str:
    """抽取包含负面词的句子作为负面核心句（取最长者）。"""
    if not text:
        return ""
    sentences = [text[start:end].strip() for start, end in split_sentences(text)]
    candidates = [
        sentence
        for sentence in sentences
        if any(word in sentence for word in matched_words)
    ]
    if not candidates:
        candidates = [text.strip()]
    best = max(candidates, key=len)
    return best[:500]


def compute_spread(signal: PostSignal) -> tuple[float, str]:
    """传播热度与趋势：0.5×赞 + 0.3×评 + 0.2×转，再乘平台权重。"""
    raw = 0.5 * signal.likes + 0.3 * signal.comments + 0.2 * signal.shares
    weighted = raw * max(0.1, signal.platform_weight)
    # 以 1000 为“高热度”参考点做对数压缩
    score = clamp(100.0 * math.log10(weighted + 1) / math.log10(1001), 0, 100)
    if score >= SPREAD_TREND_EXPLODING_MIN:
        trend = TREND_EXPLODING
    elif score >= SPREAD_TREND_SPREADING_MIN:
        trend = TREND_SPREADING
    elif score > 0:
        trend = TREND_FLAT
    else:
        trend = TREND_UNKNOWN
    return round(score, 2), trend


def detect_emotion(text: str) -> tuple[str, list[str]]:
    angry_n, angry_hits = _count_hits(text, ANGRY_WORDS)
    disappointed_n, disappointed_hits = _count_hits(text, DISAPPOINTED_WORDS)
    dissatisfied_n, dissatisfied_hits = _count_hits(text, DISSATISFIED_WORDS)
    if angry_n >= 2 or (angry_n >= 1 and dissatisfied_n >= 2):
        return EMOTION_ANGRY, angry_hits
    if angry_n == 1:
        return EMOTION_ANGRY, angry_hits
    if dissatisfied_n >= 1:
        return EMOTION_DISSATISFIED, dissatisfied_hits
    if disappointed_n >= 1:
        return EMOTION_DISAPPOINTED, disappointed_hits
    return EMOTION_NEUTRAL, []


def score_post(signal: PostSignal, match: MatchOutcome | None = None) -> ScoreResult:
    """规则打分主函数，返回完整分析结果。"""
    text = f"{signal.title} {signal.content}"
    matched_words = list(match.matched_words) if match else []
    matched_weight = float(match.matched_weight) if match else 0.0

    angry_n, angry_hits = _count_hits(text, ANGRY_WORDS)
    disappointed_n, disappointed_hits = _count_hits(text, DISAPPOINTED_WORDS)
    dissatisfied_n, dissatisfied_hits = _count_hits(text, DISSATISFIED_WORDS)
    safety_n, safety_hits = _count_hits(text, SAFETY_WORDS)
    finance_n, finance_hits = _count_hits(text, FINANCE_WORDS)

    emotion_level, emotion_hits = detect_emotion(text)

    # ---------- 维度得分（合计上限 100）----------
    dim_word = clamp(min(30.0, matched_weight * 8.0), 0, 30)          # 负面词权重
    dim_emotion = clamp(angry_n * 6 + dissatisfied_n * 2 + disappointed_n * 1.5, 0, 20)
    spread_score, spread_trend = compute_spread(signal)
    dim_spread = clamp(spread_score * 0.25, 0, 25)                    # 传播热度
    dim_platform = clamp((max(0.1, signal.platform_weight) - 0.5) * 6, 0, 10)
    dim_risk = clamp(safety_n * 8 + finance_n * 3, 0, 15)             # 安全 / 财产

    risk = clamp(dim_word + dim_emotion + dim_spread + dim_platform + dim_risk)
    risk_score = int(round(risk))

    if risk_score >= NEGATIVE_LEVEL_MIN_CRISIS:
        negative_level = LEVEL_CRISIS
    elif risk_score >= NEGATIVE_LEVEL_MIN_COMPLAINT:
        negative_level = LEVEL_COMPLAINT
    else:
        negative_level = LEVEL_MINOR

    polarity_score = round(clamp(risk * 0.95 + min(5.0, matched_weight)), 2)
    polarity = "neg" if risk_score >= POLARITY_NEGATIVE_MIN else ("neu" if risk_score > 0 else "neu")

    summary_source = signal.content or signal.title
    negative_summary = extract_negative_summary(summary_source, matched_words or list(emotion_hits))

    return ScoreResult(
        risk_score=risk_score,
        negative_level=negative_level,
        emotion_level=emotion_level,
        polarity=polarity,
        polarity_score=polarity_score,
        spread_score=spread_score,
        spread_trend=spread_trend,
        negative_summary=re.sub(r"\s+", " ", negative_summary).strip(),
        dimensions={
            "负面词权重": round(dim_word, 2),
            "情绪强度": round(dim_emotion, 2),
            "传播热度": round(dim_spread, 2),
            "平台权重": round(dim_platform, 2),
            "风险属性": round(dim_risk, 2),
            "合计": risk_score,
        },
        signals={
            "负面词": matched_words,
            "情绪词": _dedup(emotion_hits + angry_hits + dissatisfied_hits + disappointed_hits),
            "风险词": _dedup(safety_hits + finance_hits),
        },
    )


def resolve_alert_level(risk_score: int, rules: list[dict]) -> dict | None:
    """按左闭右开（最高档闭区间）匹配预警档位（EDGE-009/EDGE-010）。"""
    score = int(clamp(risk_score))
    for rule in sorted(rules, key=lambda item: item["min_score"]):
        low = int(rule["min_score"])
        high = int(rule["max_score"])
        inclusive = bool(rule.get("max_inclusive"))
        if score >= low and (score <= high if inclusive else score < high):
            return rule
    return None


def negative_level_of(risk_score: int) -> str:
    if risk_score >= NEGATIVE_LEVEL_MIN_CRISIS:
        return LEVEL_CRISIS
    if risk_score >= NEGATIVE_LEVEL_MIN_COMPLAINT:
        return LEVEL_COMPLAINT
    return LEVEL_MINOR


_URL_RE = re.compile(r"^https?://[\w\-.:/?=&%#]+$", re.IGNORECASE)


def is_valid_url(value: str | None) -> bool:
    return bool(value) and bool(_URL_RE.match(value.strip()))
