"""发布时间口径单测（v1.15）：百度时间解析与采集结果新鲜度过滤。

背景：百度结果对旧内容只给「2026年10月15日」（无时分），此前正则漏解析导致
发布时间回落到采集时间，详情页出现「发布时间 = 入库时间」，且 2022 年旧帖被当成
近期舆情入库并触发预警。这里覆盖两个修复点的纯函数层。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.core.config import settings
from app.core.timeutil import now
from app.services.adapters.baidu_news import _RE_TIME, _parse_relative
from app.services.collect_service import _filter_stale_posts
from app.services.ingest_parser import RawPost


def test_parse_date_without_time() -> None:
    # 百度旧结果最常见形态：只有日期，没有时分
    assert _parse_relative("2026年10月15日") == datetime(2026, 10, 15)
    assert _parse_relative("2026-10-15") == datetime(2026, 10, 15)


def test_parse_date_with_time() -> None:
    assert _parse_relative("2026年10月15日 12:30") == datetime(2026, 10, 15, 12, 30)
    assert _parse_relative("2026-10-15 12:30") == datetime(2026, 10, 15, 12, 30)


def test_parse_relative_hours() -> None:
    parsed = _parse_relative("3小时前")
    assert parsed is not None
    assert abs((now() - parsed) - timedelta(hours=3)) < timedelta(minutes=1)


def test_parse_month_day_only() -> None:
    current = now()
    parsed = _parse_relative("01月05日")
    assert parsed is not None
    assert (parsed.month, parsed.day) == (1, 5)
    assert parsed <= current


def test_parse_unknown() -> None:
    assert _parse_relative("来源：某某新闻网") is None
    assert _parse_relative("") is None


def test_regex_matches_date_without_time() -> None:
    assert _RE_TIME.search("某某新闻网 2026年10月15日").group(1) == "2026年10月15日"
    assert _RE_TIME.search("2026-10-15 12:30").group(1) == "2026-10-15 12:30"
    assert _RE_TIME.search("2小时前").group(1) == "2小时前"


def test_filter_stale_posts_drops_old(monkeypatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_MAX_AGE_DAYS", 180, raising=False)
    old = RawPost(title="2022 年的旧帖", content="旧帖内容", url="https://example.com/old",
                  publish_time=now() - timedelta(days=1000))
    fresh = RawPost(title="昨天的帖子", content="新帖内容", url="https://example.com/new",
                    publish_time=now() - timedelta(days=1))
    kept, skipped = _filter_stale_posts([old, fresh])
    assert skipped == 1
    assert [post.title for post in kept] == ["昨天的帖子"]


def test_filter_stale_posts_keeps_unknown_time(monkeypatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_MAX_AGE_DAYS", 180, raising=False)
    unknown = RawPost(title="无时间", content="内容", url="https://example.com/none",
                      publish_time=None)
    kept, skipped = _filter_stale_posts([unknown])
    assert skipped == 0
    assert len(kept) == 1


def test_filter_stale_posts_disabled(monkeypatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_MAX_AGE_DAYS", 0, raising=False)
    old = RawPost(title="旧帖", content="内容", url="https://example.com/old",
                  publish_time=now() - timedelta(days=5000))
    kept, skipped = _filter_stale_posts([old])
    assert skipped == 0
    assert len(kept) == 1
