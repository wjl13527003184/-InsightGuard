"""发布时间口径单测（v1.15 / v1.16）：百度时间解析与采集结果入库前过滤。

背景：百度结果对旧内容只给「2026年10月15日」（无时分），此前正则漏解析导致
发布时间回落到采集时间，详情页出现「发布时间 = 入库时间」，且 2022 年旧帖被当成
近期舆情入库并触发预警。这里覆盖两个修复点的纯函数层。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.core.config import settings
from app.core.timeutil import now
from app.services.adapters.baidu_news import _RE_TIME, _parse_relative
from app.services.collect_service import _filter_adapter_posts
from app.services.ingest_parser import RawPost


def _post(title: str, publish_time: datetime | None) -> RawPost:
    return RawPost(title=title, content=f"{title} 正文", url=f"https://example.com/{title}",
                   publish_time=publish_time)


# ---------------------------------------------------------------- 百度时间解析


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


# ---------------------------------------------------------------- 采集结果入库前过滤


def test_filter_drops_post_without_publish_time(monkeypatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_MAX_AGE_DAYS", 180, raising=False)
    kept, no_time, stale = _filter_adapter_posts([
        _post("无时间", None),
        _post("昨天", now() - timedelta(days=1)),
    ])
    assert (no_time, stale) == (1, 0)
    assert [post.title for post in kept] == ["昨天"]


def test_filter_drops_stale_post(monkeypatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_MAX_AGE_DAYS", 180, raising=False)
    kept, no_time, stale = _filter_adapter_posts([
        _post("2022 年的旧帖", datetime(2022, 9, 8, 13, 31)),
        _post("昨天的帖子", now() - timedelta(days=1)),
    ])
    assert (no_time, stale) == (0, 1)
    assert [post.title for post in kept] == ["昨天的帖子"]


def test_filter_keeps_recent_post(monkeypatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_MAX_AGE_DAYS", 180, raising=False)
    kept, no_time, stale = _filter_adapter_posts([_post("本周", now() - timedelta(days=3))])
    assert (no_time, stale) == (0, 0)
    assert len(kept) == 1


def test_filter_without_age_limit(monkeypatch) -> None:
    # 关闭新鲜度限制后，旧帖仍保留；但无发布时间依旧不入库（这道约束不可关闭）
    monkeypatch.setattr(settings, "COLLECT_MAX_AGE_DAYS", 0, raising=False)
    kept, no_time, stale = _filter_adapter_posts([
        _post("旧帖", datetime(2022, 9, 8, 13, 31)),
        _post("无时间", None),
    ])
    assert (no_time, stale) == (1, 0)
    assert [post.title for post in kept] == ["旧帖"]
