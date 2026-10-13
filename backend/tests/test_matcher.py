"""关键词匹配引擎单元测试（FR-008 / R-16 / R-09 / AC-001）。"""

from __future__ import annotations

from app.services.matcher import CompiledRule, KeywordMatcher


def build_matcher(sense_level: int = 2, whitelist: list[str] | None = None) -> KeywordMatcher:
    rules = [
        CompiledRule(
            rule_id=1, subject_id=1, subject_word="深大食堂",
            subject_tokens=["深大食堂", "深圳大学食堂"],
            negative_word_id=1, negative_word="难吃", weight=1.2,
            match_window=30, enable_negation=True, whitelist=[], min_weight=0.0,
            owner_dept="后勤部", sense_level=None, category="服务",
        ),
        CompiledRule(
            rule_id=2, subject_id=1, subject_word="深大食堂",
            subject_tokens=["深大食堂", "深圳大学食堂"],
            negative_word_id=2, negative_word="太贵", weight=1.3,
            match_window=30, enable_negation=True, whitelist=[], min_weight=0.0,
            owner_dept="后勤部", sense_level=None, category="价格",
        ),
        CompiledRule(
            rule_id=3, subject_id=2, subject_word="深圳大学热水",
            subject_tokens=["深圳大学热水", "宿舍热水"],
            negative_word_id=3, negative_word="不热", weight=1.1,
            match_window=30, enable_negation=False, whitelist=[], min_weight=0.0,
            owner_dept="后勤部", sense_level=None, category="服务",
        ),
    ]
    return KeywordMatcher(rules, whitelist or [], sense_level)


def test_hit_subject_with_negative_word():
    matcher = build_matcher()
    outcome = matcher.match("", "深大食堂难吃，希望改善")
    assert outcome.hit is True
    assert outcome.subject_id == 1
    assert "难吃" in outcome.matched_words
    assert outcome.owner_dept == "后勤部"


def test_miss_when_positive_only():
    matcher = build_matcher()
    outcome = matcher.match("", "深大食堂很好吃，性价比高")
    assert outcome.hit is False


def test_negation_suppressed():
    """「不难吃」属于否定表达，不应触发入库（AC-001）。"""
    matcher = build_matcher()
    outcome = matcher.match("", "深大食堂不难吃")
    assert outcome.hit is False
    assert any("否定" in item for item in outcome.suppressed)


def test_whitelist_suppressed():
    matcher = build_matcher(whitelist=["难吃"])
    outcome = matcher.match("", "深大食堂难吃这个说法是谣言")
    assert outcome.hit is False


def test_substring_not_matched():
    """「坑」不应命中「坑位」等无关词（R-16 按词匹配）。"""
    rules = [
        CompiledRule(
            rule_id=9, subject_id=3, subject_word="深大校车", subject_tokens=["深大校车"],
            negative_word_id=9, negative_word="坑", weight=1.0, match_window=30,
            enable_negation=True, whitelist=[], min_weight=0.0, owner_dept="后勤部",
        )
    ]
    matcher = KeywordMatcher(rules)
    assert matcher.match("", "深大校车停靠在三号坑位").hit is False
    assert matcher.match("", "深大校车太坑了").hit is True


def test_sensitivity_controls_threshold():
    """低灵敏需更高权重，高灵敏命中一组即入库（R-09）。"""
    rule = CompiledRule(
        rule_id=5, subject_id=5, subject_word="深大选课系统", subject_tokens=["深大选课系统"],
        negative_word_id=5, negative_word="崩溃", weight=1.0, match_window=30,
        enable_negation=True, whitelist=[], min_weight=1.0, owner_dept="教务处",
    )
    low = KeywordMatcher([rule], [], sense_level=1)
    high = KeywordMatcher([rule], [], sense_level=3)
    text = "深大选课系统崩溃"
    assert high.match("", text).hit is True
    assert low.match("", text).hit is False


def test_window_limit():
    """主体词与负面词距离超出窗口时不应命中。"""
    rule = CompiledRule(
        rule_id=6, subject_id=6, subject_word="深大食堂", subject_tokens=["深大食堂"],
        negative_word_id=6, negative_word="难吃", weight=1.0, match_window=5,
        enable_negation=True, whitelist=[], min_weight=0.0, owner_dept="后勤部",
    )
    matcher = KeywordMatcher([rule], [], sense_level=2)
    outcome = matcher.match("", "深大食堂。" + "菜品很丰富也很新鲜而且价格便宜" * 3 + "难吃")
    assert outcome.hit is False


def test_multi_subject_picks_highest_weight():
    matcher = build_matcher()
    outcome = matcher.match("", "深大食堂难吃而且太贵")
    assert outcome.hit is True
    assert outcome.matched_weight >= 2.4
    assert {"难吃", "太贵"}.issubset(set(outcome.matched_words))


def test_alias_hit():
    matcher = build_matcher()
    outcome = matcher.match("", "深圳大学食堂太贵了")
    assert outcome.hit is True
    assert outcome.subject_id == 1
