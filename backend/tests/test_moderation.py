"""内容审核单测（v1.27）：分字段命中、变体识别与分级结论。

全部为纯函数/内存对象，不访问数据库——按项目流程，pytest 跑在演示库上，
这里刻意不造任何数据。
"""

from __future__ import annotations

from app.services import moderation_service as ms
from app.services.matcher import CompiledRule, KeywordMatcher, MatchOutcome


def build_matcher() -> KeywordMatcher:
    rules = [
        CompiledRule(
            rule_id=1, subject_id=1, subject_word="深大食堂", subject_tokens=["深大食堂"],
            negative_word_id=1, negative_word="曝光", weight=1.8,
            match_window=30, enable_negation=True, whitelist=[], min_weight=0.0,
            owner_dept="后勤部", sense_level=None, category="服务",
            aliases=[("揭露", "synonym")],
        ),
        CompiledRule(
            rule_id=2, subject_id=1, subject_word="深大食堂", subject_tokens=["深大食堂"],
            negative_word_id=2, negative_word="强制", weight=1.8,
            match_window=30, enable_negation=True, whitelist=[], min_weight=0.0,
            owner_dept="后勤部", sense_level=None, category="服务",
        ),
    ]
    return KeywordMatcher(rules, ["正常排队"], 2)


# ---------------------------------------------------------------- 分字段


def test_hit_field_title():
    outcome = build_matcher().match("深大食堂曝光", "", None)
    assert outcome.hit and outcome.fields == ["title"]


def test_hit_field_content():
    outcome = build_matcher().match("公告", "深大食堂曝光卫生问题", None)
    assert outcome.hit and outcome.fields == ["content"]


def test_hit_field_comments():
    outcome = build_matcher().match("公告", "深大食堂", "曝光 太脏了")
    assert outcome.hit and outcome.fields == ["comments"], outcome.as_summary()


def test_hit_positions_map_back_to_original_text():
    outcome = build_matcher().match("深大食堂曝光", "", None)
    hit = outcome.hits[0]
    assert hit.term == "曝光" and hit.field == "title"
    assert outcome.hits[0].pos >= 0


# ---------------------------------------------------------------- 变体


def test_variant_inserted_space_is_normalized():
    outcome = build_matcher().match("", "深大食堂曝 光", None)
    assert outcome.hit is True, outcome.as_summary()
    assert outcome.variants == ["normalized"], "靠归一化还原的命中要单独标记，便于观察规避手法"


def test_variant_inserted_chinese_char():
    outcome = build_matcher().match("", "深大食堂曝个光", None)
    assert outcome.hit is True, outcome.as_summary()
    assert "inserted" in outcome.variants


def test_variant_synonym_alias():
    outcome = build_matcher().match("", "深大食堂揭露卫生问题", None)
    assert outcome.hit is True, outcome.as_summary()
    assert outcome.matched_words == ["曝光"] and outcome.variants == ["synonym"]


def test_negation_still_suppresses_variants():
    outcome = build_matcher().match("", "深大食堂没有曝 光问题", None)
    assert outcome.hit is False, "否定语境仍应抑制"


def test_whitelist_still_suppresses():
    outcome = build_matcher().match("", "深大食堂曝光但正常排队可接受", None)
    assert outcome.hit is False


# ---------------------------------------------------------------- 权重口径


def test_repeat_hits_do_not_inflate_unique_weight():
    outcome = build_matcher().match("", "深大食堂曝光，曝光，曝光", None)
    assert outcome.matched_weight > outcome.unique_weight
    assert outcome.unique_weight == 1.8


# ---------------------------------------------------------------- 分级结论


def _outcome(weight: float, *, hit: bool = True, category: str | None = "服务") -> MatchOutcome:
    return MatchOutcome(
        hit=hit, matched_words=["曝光"] if hit else [], matched_weight=weight,
        unique_weight=weight, category=category,
    )


def test_low_weight_is_pass():
    decision = ms.evaluate(_outcome(1.2))
    assert decision.conclusion == ms.PASS and not decision.needs_human


def test_medium_weight_needs_review():
    decision = ms.evaluate(_outcome(2.0))
    assert decision.conclusion == ms.REVIEW and decision.needs_human and not decision.frozen


def test_high_weight_is_blocked():
    decision = ms.evaluate(_outcome(3.6))
    assert decision.conclusion == ms.BLOCK and decision.frozen


def test_safety_category_blocks_at_review_threshold():
    decision = ms.evaluate(_outcome(2.0, category="安全"))
    assert decision.conclusion == ms.BLOCK


def test_llm_non_negative_downgrades_review_to_pass():
    decision = ms.evaluate(_outcome(2.0), llm_negative=False)
    assert decision.conclusion == ms.PASS
    assert "语义复核" in decision.reason


def test_llm_non_negative_against_high_weight_goes_to_review():
    """规则要冻结、语义说非负面：冲突时不自动冻结，也不静默放行，交人工复核。"""
    decision = ms.evaluate(_outcome(4.0), llm_negative=False)
    assert decision.conclusion == ms.REVIEW
    assert "语义复核" in decision.reason and not decision.frozen


def test_no_hit_is_pass():
    decision = ms.evaluate(_outcome(0.0, hit=False))
    assert decision.conclusion == ms.PASS


def test_thresholds_are_ordered():
    block, review = ms.thresholds()
    assert block > review > 0, "拦截阈值必须高于复核阈值"
