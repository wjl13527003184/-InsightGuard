"""微博适配器解析单测（纯函数，不联网、不依赖数据库）。

覆盖 v1.12 新增的 weibo 适配器：时间解析、正文清洗、互动数解析、
卡片解析与旧帖过滤。真实抓取链路另见 `scripts/probe_weibo_cookie.py`。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.core.config import settings
from app.core.timeutil import now
from app.services.adapters.weibo import (
    WeiboAdapter,
    clean_weibo_text,
    parse_card,
    parse_search_page,
    parse_weibo_time,
    to_count,
)

SAMPLE_CARD = """
<div class="card-wrap" action-type="feed_list_item" mid="5340168501855119" >
  <div class="card">
    <div class="card-feed">
      <div class="avator"><a href="//weibo.com/1887790981"><img src="x.jpg" /></a></div>
      <div class="content" node-type="like">
        <div class="info">
          <div class="menu s-fr"></div>
          <div>
            <a href="//weibo.com/1887790981" class="name" nick-name="广州日报">广州日报</a>
          </div>
        </div>
        <p class="txt" node-type="feed_list_content" nick-name="广州日报">
          一学期两万八，宿舍还停电 &amp; 没人管
          <a href="//weibo.com/1887790981/RgQXU7MBh" action-type="fl_unfold">展开</a>
        </p>
        <div class="from" >
          <a href="//weibo.com/1887790981/RgQXU7MBh?refer_flag=1001030103_"
             suda-data="key=tblog_search_weibo&value=seqid:179246692078002038148|ext:cate:26,click:wb_time">
            09月06日 15:14
          </a>
          &nbsp;来自 <a href="//app.weibo.com/t/feed/6M4KfL" rel="nofollow">iPhone客户端</a>
        </div>
        <div class="card-act">
          <ul>
            <li><a action-type="feed_list_forward" href="javascript:void(0);">
              <span class="woo-box-flex"><i class="woo-font woo-font--retweet"></i></span> 3</a></li>
            <li><a action-type="feed_list_comment" href="javascript:void(0);">
              <span><i class="woo-font woo-font--comment"></i></span> 2</a></li>
            <li><a title="赞"><button><span class="woo-like-count">35</span></button></a></li>
          </ul>
        </div>
      </div>
    </div>
  </div>
</div>
"""


# ---------------------------------------------------------------- 时间解析


def test_parse_relative_time() -> None:
    base = datetime(2026, 10, 20, 12, 0, 0)
    assert parse_weibo_time("刚刚", base=base) == base
    assert parse_weibo_time("5分钟前", base=base) == base - timedelta(minutes=5)
    assert parse_weibo_time("2小时前", base=base) == base - timedelta(hours=2)
    assert parse_weibo_time("3天前", base=base) == base - timedelta(days=3)


def test_parse_today_yesterday() -> None:
    base = datetime(2026, 10, 20, 12, 0, 0)
    assert parse_weibo_time("今天 08:30", base=base) == datetime(2026, 10, 20, 8, 30)
    assert parse_weibo_time("昨天 23:05", base=base) == datetime(2026, 10, 19, 23, 5)


def test_parse_month_day_rolls_back_year() -> None:
    base = datetime(2026, 10, 20, 12, 0, 0)
    # 已过去的月份：当年
    assert parse_weibo_time("09月06日 15:14", base=base) == datetime(2026, 9, 6, 15, 14)
    # 晚于当前日期：回退一年，避免出现未来时间
    assert parse_weibo_time("12月25日 10:00", base=base) == datetime(2025, 12, 25, 10, 0)


def test_parse_absolute_formats() -> None:
    assert parse_weibo_time("2022年09月23日 00:25") == datetime(2022, 9, 23, 0, 25)
    assert parse_weibo_time("2026-10-19 12:30") == datetime(2026, 10, 19, 12, 30)
    assert parse_weibo_time("2026-10-19") == datetime(2026, 10, 19)


def test_parse_unknown_returns_none() -> None:
    assert parse_weibo_time("") is None
    assert parse_weibo_time(None) is None
    assert parse_weibo_time("昨天下午") is None


# ---------------------------------------------------------------- 文本与计数


def test_clean_weibo_text_decodes_entities_and_strips_noise() -> None:
    raw = '宿舍停电 &amp; 没人管 &#xe627; <a href="/x">展开</a>'
    cleaned = clean_weibo_text(raw)
    assert "&amp;" not in cleaned
    assert "&" in cleaned
    assert "&#xe627;" not in cleaned
    assert not cleaned.endswith("展开")


def test_clean_weibo_text_strips_unfold_icon_suffix() -> None:
    # 微博把「收起」做成 收起<i>d</i>，去标签后会残留字母
    assert clean_weibo_text("正文内容 收起d") == "正文内容"
    assert clean_weibo_text("正文内容 展开c") == "正文内容"


def test_to_count_handles_wan_and_empty() -> None:
    assert to_count("3") == 3
    assert to_count(" 12 ") == 12
    assert to_count("1.2万") == 12000
    assert to_count("") == 0
    assert to_count(None) == 0


# ---------------------------------------------------------------- 卡片解析


def test_parse_card_maps_all_fields() -> None:
    card = parse_card(SAMPLE_CARD)
    assert card is not None
    assert card["mid"] == "5340168501855119"
    assert card["author"] == "广州日报"
    assert card["url"] == "https://m.weibo.cn/detail/5340168501855119"
    assert "一学期两万八" in card["content"]
    assert card["likes"] == 35
    assert card["comments"] == 2
    assert card["shares"] == 3
    assert card["publish_time"] == datetime(now().year, 9, 6, 15, 14)


def test_parse_card_requires_mid_and_content() -> None:
    assert parse_card('<div class="card-wrap" action-type="feed_list_item">无 mid</div>') is None
    assert parse_card(
        '<div class="card-wrap" action-type="feed_list_item" mid="123"></div>'
    ) is None


def test_parse_search_page_skips_invalid_cards() -> None:
    html = SAMPLE_CARD + '<div class="card-wrap" action-type="feed_list_item" mid="1"></div>'
    cards = parse_search_page(html)
    assert len(cards) == 1
    assert cards[0]["mid"] == "5340168501855119"


def test_parse_search_page_empty_html() -> None:
    assert parse_search_page("") == []


# ---------------------------------------------------------------- 旧帖过滤


def test_is_stale_filters_old_posts(monkeypatch) -> None:
    # 显式设定阈值，避免受 .env（本项目演示环境设为 0 = 不限制）影响
    monkeypatch.setattr(settings, "WEIBO_MAX_AGE_DAYS", 180, raising=False)
    assert WeiboAdapter._is_stale(now() - timedelta(days=3650)) is True
    assert WeiboAdapter._is_stale(now() - timedelta(days=1)) is False
    # 时间未知时保留，交由入库侧兜底
    assert WeiboAdapter._is_stale(None) is False


def test_is_stale_disabled(monkeypatch) -> None:
    monkeypatch.setattr(settings, "WEIBO_MAX_AGE_DAYS", 0, raising=False)
    assert WeiboAdapter._is_stale(now() - timedelta(days=3650)) is False
