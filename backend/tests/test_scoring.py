"""规则打分与等级映射单元测试（FR-015 / 附录 12.3 / EDGE-009 / EDGE-010）。"""

from __future__ import annotations

import pytest

from app.services.matcher import MatchOutcome
from app.services.scoring import (
    LEVEL_COMPLAINT,
    LEVEL_CRISIS,
    LEVEL_MINOR,
    PostSignal,
    clamp,
    compute_spread,
    negative_level_of,
    resolve_alert_level,
    score_post,
)

RULES = [
    {"level": "low", "min_score": 50, "max_score": 70, "max_inclusive": False},
    {"level": "mid", "min_score": 70, "max_score": 90, "max_inclusive": False},
    {"level": "high", "min_score": 90, "max_score": 100, "max_inclusive": True},
]


def match(words: list[str], weight: float) -> MatchOutcome:
    return MatchOutcome(hit=True, subject_id=1, rule_id=1, matched_words=words, matched_weight=weight)


def test_clamp_boundaries():
    assert clamp(-10) == 0
    assert clamp(999) == 100
    assert clamp(42) == 42


def test_negative_level_mapping():
    assert negative_level_of(0) == LEVEL_MINOR
    assert negative_level_of(49) == LEVEL_MINOR
    assert negative_level_of(50) == LEVEL_COMPLAINT
    assert negative_level_of(89) == LEVEL_COMPLAINT
    assert negative_level_of(90) == LEVEL_CRISIS
    assert negative_level_of(100) == LEVEL_CRISIS


@pytest.mark.parametrize(
    ("score", "expected"),
    [(49, None), (50, "low"), (69, "low"), (70, "mid"), (89, "mid"), (90, "high"), (100, "high")],
)
def test_resolve_alert_level_left_closed_right_open(score, expected):
    """EDGE-009：左闭右开，最高档闭区间，70/90 临界值只命中唯一档位。"""
    rule = resolve_alert_level(score, RULES)
    assert (rule or {}).get("level") == expected


def test_low_risk_not_scored():
    signal = PostSignal(title="", content="深大食堂难吃", likes=0, comments=0, shares=0)
    result = score_post(signal, match(["难吃"], 1.2))
    assert result.risk_score < 50
    assert result.negative_level == LEVEL_MINOR


def test_high_risk_with_spread_and_safety():
    signal = PostSignal(
        title="深大食堂曝光",
        content="深大食堂吃出虫子，投诉无人处理，已经在微博曝光，太失望了",
        likes=5000, comments=1200, shares=800, platform_weight=1.5,
    )
    result = score_post(signal, match(["虫子", "曝光", "投诉"], 4.0))
    assert result.risk_score >= 70
    assert result.negative_level in {LEVEL_COMPLAINT, LEVEL_CRISIS}
    assert result.emotion_level in {"愤怒", "不满", "失望"}
    assert result.negative_summary


def test_negative_summary_picks_sentence_with_keyword():
    signal = PostSignal(
        title="讨论",
        content="今天天气不错。深大食堂难吃，希望改善。图书馆很好。",
    )
    result = score_post(signal, match(["难吃"], 1.2))
    assert "难吃" in result.negative_summary
    assert "图书馆" not in result.negative_summary


def test_spread_trend_thresholds():
    flat, trend_flat = compute_spread(PostSignal(likes=0, comments=0, shares=0))
    assert flat == 0
    assert trend_flat == "未知"

    _score, trend_high = compute_spread(
        PostSignal(likes=900, comments=900, shares=900, platform_weight=1.5)
    )
    assert trend_high == "即将爆发"


def test_score_is_deterministic():
    signal = PostSignal(title="深大食堂", content="深大食堂太贵了，没人管", likes=120, comments=30, shares=10)
    first = score_post(signal, match(["太贵", "没人管"], 2.4))
    second = score_post(signal, match(["太贵", "没人管"], 2.4))
    assert first.risk_score == second.risk_score
    assert first.dimensions == second.dimensions
