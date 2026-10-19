"""倒排表构造的单元测试（不依赖数据库）。

对应入库管线优化：`index_terms` 拆出纯计算部分 `build_term_rows`，使批量入库可以
合并成一次 `bulk_insert_mappings`，同时把过滤规则（去单字 / 去纯数字 / 同字段去重 /
term 截断 64）固化为可回归的用例。
"""

from __future__ import annotations

from app.services.collect_service import RawPost, build_term_rows

POST_ID = 4242


def test_build_term_rows_filters_and_positions():
    post = RawPost(title="食堂卫生", content="食堂卫生差，12345 号窗口", author="匿名")
    rows = build_term_rows(POST_ID, post)

    assert rows, "标题/正文/作者非空时应产出倒排行"
    assert {row["post_id"] for row in rows} == {POST_ID}
    assert {row["field"] for row in rows} == {"title", "content", "author"}

    texts = {"title": post.title, "content": post.content, "author": post.author or ""}
    for row in rows:
        term, field, pos = row["term"], row["field"], row["pos"]
        assert len(term) >= 2, f"单字不应入倒排表：{term!r}"
        assert len(term) <= 64, f"term 需截断到 64：{term!r}"
        assert not term.isdigit(), f"纯数字不应入倒排表：{term!r}"
        assert texts[field][pos:pos + len(term)] == term, "pos 必须指向原文中的真实位置"

    # 同一字段内不得出现重复 term（避免倒排表膨胀）
    pairs = [(row["field"], row["term"]) for row in rows]
    assert len(pairs) == len(set(pairs))


def test_build_term_rows_skips_empty_fields():
    rows = build_term_rows(POST_ID, RawPost(title="", content="食堂太贵", author=None))
    assert {row["field"] for row in rows} == {"content"}

    assert build_term_rows(POST_ID, RawPost()) == []


def test_build_term_rows_truncates_long_term():
    long_token = "a" * 80
    rows = build_term_rows(POST_ID, RawPost(content=long_token))
    assert rows
    assert all(len(row["term"]) <= 64 for row in rows)
