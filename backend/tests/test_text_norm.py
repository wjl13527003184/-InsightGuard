"""文本归一化与规避写法识别单测（v1.27，不依赖数据库）。

覆盖四类规避写法：插分隔符、全半角/零宽字符、繁体、插汉字。
"""

from __future__ import annotations

from app.services.text_norm import compact, find_variants, normalize, tolerant_pattern


def test_normalize_drops_inserted_separators():
    assert compact("曝 光") == "曝光"
    assert compact("曝*光") == "曝光"
    assert compact("曝　光") == "曝光"  # 全角空格
    assert compact("曝\n光") == "曝光"


def test_normalize_drops_invisible_characters():
    assert compact("曝\u200b光") == "曝光"
    assert compact("曝\ufeff光") == "曝光"


def test_normalize_to_simplified_and_nfkc():
    assert compact("難吃") == "难吃"
    assert compact("ＡＢＣ") == "ABC"
    assert compact("亂收費") == "乱收费"


def test_normalize_keeps_origin_index_map():
    norm = normalize("曝光 事件")
    assert norm.text == "曝光事件"
    # 原文第 2 位是空格（被丢弃），归一后第 2 位「事」应回到原文下标 3
    assert norm.origin(2) == 3
    assert norm.origin_span(0, 2) == (0, 2)


def test_find_variants_marks_exact_after_normalization():
    hits = find_variants("有人在群里曝 光了", "曝光")
    assert hits, "归一化后应命中"
    assert hits[0][2] == "exact"


def test_find_variants_marks_inserted_chars():
    hits = find_variants("有人曝个光", "曝光")
    assert any(variant == "inserted" for _pos, _text, variant in hits), hits


def test_find_variants_ignores_unrelated_text():
    assert find_variants("今天天气不错", "曝光") == []


def test_tolerant_pattern_skips_single_char_words():
    assert tolerant_pattern("坑") is None
    pattern = tolerant_pattern("曝光")
    assert pattern is not None and pattern.search("曝个光") is not None
