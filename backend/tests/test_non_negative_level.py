"""非负面标记（isNegative）单测：语义结论与 0–49 分档解耦。

覆盖 v1.18 修复：LLM 判定非负面时，展示层应显示「非负面」，
而不是由风险分 20 落入 0–49 档得到的「轻微抱怨」。
"""

from __future__ import annotations

from types import SimpleNamespace

from app.services.analysis_service import _sanitize_llm_result, is_non_negative
from app.services.scoring import LEVEL_COMPLAINT, LEVEL_MINOR, ScoreResult


def _rule() -> ScoreResult:
    return ScoreResult(
        risk_score=58,
        negative_level=LEVEL_COMPLAINT,
        emotion_level="不满",
        polarity="neg",
        polarity_score=55.1,
        spread_score=0.0,
        spread_trend="未知",
        negative_summary="宿管态度很差",
    )


def test_llm_non_negative_keeps_observation_score_and_marks_flag():
    final = _sanitize_llm_result(
        {"isNegative": False, "notNegativeReason": "官方通知公告"},
        _rule(),
    )

    assert final["is_negative"] is False
    assert final["risk_score"] == 20
    assert final["emotion_level"] == "中性"
    # 分数档仍是 0–49，但展示层以 is_negative=False 覆盖为「非负面」
    assert final["negative_level"] == LEVEL_MINOR


def test_llm_negative_keeps_flag_true():
    final = _sanitize_llm_result({"isNegative": True, "riskScore": 58}, _rule())

    assert final["is_negative"] is True
    assert final["negative_level"] == LEVEL_COMPLAINT


def test_is_non_negative_prefers_stored_flag():
    row = SimpleNamespace(
        risk_dimension_json={"isNegative": False},
        negative_summary="",
        risk_score=20,
    )

    assert is_non_negative(row) is True


def test_is_non_negative_falls_back_to_legacy_summary():
    row = SimpleNamespace(
        risk_dimension_json=None,
        negative_summary="非负面（官方工作部署通告）：……",
        risk_score=20,
    )

    assert is_non_negative(row) is True


def test_negative_analysis_is_not_marked_non_negative():
    row = SimpleNamespace(
        risk_dimension_json={"isNegative": True},
        negative_summary="食堂吃出虫子，太失望了",
        risk_score=58,
    )

    assert is_non_negative(row) is False
