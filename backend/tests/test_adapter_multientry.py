"""多入口采集单测（v1.23）：B站评论区、贴吧吧内列表、微博话题、知乎发现。

全部为纯逻辑 / 假会话测试：不联网、不依赖数据库、不产生真实等待。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
import requests

from app.core.config import settings
from app.services import cookie_store_service
from app.services.adapters.bilibili import BilibiliAdapter
from app.services.adapters.rate_limit import Quota, TokenBucket
from app.services.adapters.tieba import TiebaAdapter, _parse_date
from app.services.adapters.weibo import WeiboAdapter
from app.services.adapters.zhihu import ZhihuAdapter, _extract_date
from app.services.ingest_parser import RawPost


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        text: str = "",
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}
        self.encoding: str | None = None
        self._payload = payload

    def json(self) -> dict[str, Any]:
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class FakeSession:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.headers: dict[str, str] = {}
        self.cookies = _FakeCookies()

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        if not self.responses:
            raise AssertionError("发出了预期之外的请求")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _FakeCookies:
    def get(self, _name: str) -> None:
        return None


def _wire(adapter: Any, responses: list[Any]) -> FakeSession:
    session = FakeSession(responses)
    adapter.session = session
    adapter.bucket = TokenBucket(interval=0.0, jitter=0.0, clock=lambda: 0.0, sleep=lambda _s: None)
    adapter.quota = Quota(limit=20)
    return session


# ---------------------------------------------------------------- B站评论区

#: wbi 签名需要 32 位 key（MIXIN_TAB 索引最大 63），测试用固定假值
_IMG_KEY = "7cd084941338484aae1ad9425b84077c"
_SUB_KEY = "4932caff0ff746eab6f01bf08b70ac45"


def _bili_post(url: str = "http://www.bilibili.com/video/av117372681717385", comments: int = 9) -> RawPost:
    return RawPost(
        title="白云学院宿舍", content="视频简介", url=url,
        platform_code="bilibili", comments=comments,
    )


def test_bilibili_attach_comments_merges_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = BilibiliAdapter()
    _wire(adapter, [FakeResponse(payload={
        "code": 0,
        "data": {"replies": [
            {"content": {"message": "宿舍停电三天没人管，后勤太差了"}},
            {"content": {"message": "同感"}},
        ]},
    })])
    posts = [_bili_post()]

    assert adapter._attach_comments(posts, _IMG_KEY, _SUB_KEY) == 1
    # v1.27：评论独立成 comments_text，不再拼进正文（审核需分字段定位）
    assert "后勤太差了" in (posts[0].comments_text or "")
    assert "后勤太差了" not in posts[0].content
    assert adapter.metrics.comments == 1


def test_bilibili_attach_comments_skips_zero_comment_video(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = BilibiliAdapter()
    session = _wire(adapter, [])  # 任何请求都会失败
    posts = [_bili_post(comments=0)]

    assert adapter._attach_comments(posts, _IMG_KEY, _SUB_KEY) == 0
    assert session.calls == []


def test_bilibili_attach_comments_blocks_on_412(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = BilibiliAdapter()
    _wire(adapter, [FakeResponse(payload={"code": -412, "message": "请求被拦截"})])
    posts = [_bili_post()]

    assert adapter._attach_comments(posts, _IMG_KEY, _SUB_KEY) == 0
    assert adapter.metrics.blocked == 1
    assert adapter.cooldown.active() is True


def test_bilibili_attach_comments_respects_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    monkeypatch.setattr(settings, "COLLECT_BILIBILI_COMMENT_VIDEOS", 1, raising=False)
    adapter = BilibiliAdapter()
    _wire(adapter, [FakeResponse(payload={
        "code": 0, "data": {"replies": [{"content": {"message": "第一条吐槽评论内容"}}]},
    })])
    posts = [
        _bili_post("http://www.bilibili.com/video/av1"),
        _bili_post("http://www.bilibili.com/video/av2"),
    ]

    assert adapter._attach_comments(posts, _IMG_KEY, _SUB_KEY) == 1
    assert "第一条吐槽评论内容" in (posts[0].comments_text or "")
    assert not posts[1].comments_text


# ---------------------------------------------------------------- 贴吧吧内列表

_BAR_HTML = """
<ul class="threadlist_bright">
<li class="j_thread_list clearfix">
  <a rel="noreferrer" href="/p/900001" title="食堂又涨价了，学生投诉无门" class="j_th_tit ">食堂又涨价</a>
  <span class="threadlist_reply_date">10-25 12:30</span>
</li>
<li class="j_thread_list clearfix">
  <a rel="noreferrer" href="/p/900002" title="宿舍热水一直不热，后勤不作为" class="j_th_tit ">宿舍热水</a>
  <span class="threadlist_reply_date">3小时前</span>
</li>
</ul>
"""


def test_tieba_bar_list_parses_items(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    monkeypatch.setattr(settings, "COLLECT_TIEBA_BAR_ENABLED", True, raising=False)
    adapter = TiebaAdapter()
    _wire(adapter, [FakeResponse(text=_BAR_HTML)])
    posts: list[RawPost] = []

    added = adapter._fetch_bar_list({"keyword": "广东白云学院"}, posts, set())
    assert added == 2
    assert posts[0].url == "https://tieba.baidu.com/p/900001"
    assert "食堂又涨价" in posts[0].title
    assert posts[0].platform_code == "tieba"
    assert posts[0].publish_time is not None


def test_tieba_bar_list_disabled_makes_no_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_TIEBA_BAR_ENABLED", False, raising=False)
    adapter = TiebaAdapter()
    session = _wire(adapter, [])
    posts: list[RawPost] = []

    assert adapter._fetch_bar_list({"keyword": "广东白云学院"}, posts, set()) == 0
    assert session.calls == []


def test_tieba_bar_list_dedupes_existing_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    monkeypatch.setattr(settings, "COLLECT_TIEBA_BAR_ENABLED", True, raising=False)
    adapter = TiebaAdapter()
    _wire(adapter, [FakeResponse(text=_BAR_HTML)])
    posts: list[RawPost] = []
    seen = {"https://tieba.baidu.com/p/900001"}

    assert adapter._fetch_bar_list({"keyword": "广东白云学院"}, posts, seen) == 1
    assert posts[0].url.endswith("/900002")


@pytest.mark.parametrize(
    ("text", "expected_year_known"),
    [("2024-05-01 12:30", True), ("2024-05-01", True), ("10-25", False), ("10-25 12:30", False)],
)
def test_tieba_parse_date_variants(text: str, expected_year_known: bool) -> None:
    parsed = _parse_date(text)
    assert isinstance(parsed, datetime)
    if expected_year_known:
        assert parsed.year == 2024


# ---------------------------------------------------------------- 微博话题


def test_weibo_queries_prepends_topic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_WEIBO_TOPIC_ENABLED", True, raising=False)
    monkeypatch.setattr(settings, "COLLECT_MAX_QUERIES", 3, raising=False)
    monkeypatch.setattr(settings, "COLLECT_PROBE_WORDS", "投诉,乱收费", raising=False)
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", False, raising=False)
    adapter = WeiboAdapter()

    queries = adapter._queries({"keyword": "广东白云学院"})
    assert queries[0] == "#广东白云学院#"
    assert len(queries) <= 3


def test_weibo_queries_without_topic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_WEIBO_TOPIC_ENABLED", False, raising=False)
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", False, raising=False)
    adapter = WeiboAdapter()

    queries = adapter._queries({"keyword": "广东白云学院"})
    assert all(not item.startswith("#") for item in queries)


# ---------------------------------------------------------------- 知乎发现

_ZHIHU_HTML = """
<html><body>
<div class="result">
  <a href="https://www.zhihu.com/question/49170637">广东白云学院怎么样？</a>
  <span>2024年5月20日</span>
  <p>学校宿舍条件一般，食堂价格偏贵，很多同学在吐槽后勤管理。</p>
</div>
<div class="result">
  <a href="https://www.zhihu.com/question/61752229">白云学院的师资如何</a>
  <span>3天前</span>
  <p>部分课程安排混乱，选课系统经常崩溃。</p>
</div>
</body></html>
"""


def test_zhihu_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_ZHIHU_ENABLED", False, raising=False)
    adapter = ZhihuAdapter()
    assert adapter.fetch({"keyword": "广东白云学院"}) == []


def test_zhihu_fetch_parses_links_and_dates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    monkeypatch.setattr(settings, "COLLECT_ZHIHU_ENABLED", True, raising=False)
    monkeypatch.setattr(settings, "COLLECT_ZHIHU_QUERIES", 1, raising=False)
    monkeypatch.setattr(settings, "COLLECT_ZHIHU_SOURCES", "m_baidu", raising=False)
    monkeypatch.setattr(settings, "COLLECT_PROBE_WORDS", "投诉", raising=False)
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", False, raising=False)
    adapter = ZhihuAdapter()
    _wire(adapter, [FakeResponse(text=_ZHIHU_HTML)])

    posts = adapter.fetch({"keyword": "广东白云学院", "maxQueries": 1})
    assert len(posts) == 2
    assert all(post.platform_code == "zhihu" for post in posts)
    assert posts[0].url.startswith("https://www.zhihu.com/question/")
    assert posts[0].publish_time is not None and posts[0].publish_time.year == 2024
    assert "食堂价格偏贵" in posts[0].content


def test_zhihu_extract_date_formats() -> None:
    assert _extract_date("2024年5月20日 发布").year == 2024
    assert _extract_date("2023-11-02").month == 11
    relative = _extract_date("3天前")
    assert relative is not None


# ---------------------------------------------------------------- 风控与噪声（v1.29）

#: 百度移动端真实结构：卡片前是内联样式，摘要落在转义 JSON 残留里
_ZHIHU_NOISY_HTML = """
<html><head><style>.ai-item_2XTyB{background-image:url(/night.png)}</style></head>
<body>
<div class="c-result">
  <a href="https://www.zhihu.com/question/49170637/answer/3627305023">广东白云学院很差吗? - 知乎</a>
  <span>回答时间: 2024年09月16日</span>
</div>
<div class="content-left">白云会计学院的学生，我希望大家可以回答的实事求是一些，学校是真的在进步"}]}],"isSingleLine":false}</div>
</html>
"""


def _tieba_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    monkeypatch.setattr(settings, "COLLECT_TIEBA_BAR_ENABLED", False, raising=False)
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", False, raising=False)
    monkeypatch.setattr(settings, "COLLECT_PROBE_WORDS", "投诉,乱收费", raising=False)


def test_tieba_403_is_blocked_and_melts_down(monkeypatch: pytest.MonkeyPatch) -> None:
    """贴吧 403 恒是「百度安全验证」页：应熔断进冷却，而不是按普通 4xx 每轮重撞。"""
    _tieba_ready(monkeypatch)
    monkeypatch.setattr(settings, "COLLECT_MAX_QUERIES", 2, raising=False)
    adapter = TiebaAdapter()
    session = _wire(adapter, [FakeResponse(status_code=403, text="百度安全验证")])

    assert adapter.fetch({"keyword": "广东白云学院"}) == []
    assert adapter.metrics.blocked == 1
    assert adapter.cooldown.active() is True
    assert len(session.calls) == 1


def test_tieba_stops_after_consecutive_unreachable_queries(monkeypatch: pytest.MonkeyPatch) -> None:
    """整站超时（当前网络实测）时不该跑满 4 词 × 2 次尝试，连续 2 词无响应即短路。"""
    _tieba_ready(monkeypatch)
    monkeypatch.setattr(settings, "COLLECT_MAX_QUERIES", 4, raising=False)
    adapter = TiebaAdapter()
    session = _wire(adapter, [requests.ReadTimeout("read timed out")] * 8)

    assert adapter.fetch({"keyword": "广东白云学院"}) == []
    assert adapter.metrics.pages == 0
    assert len(session.calls) == 4


def test_tieba_reuses_baidu_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cookie_store_service, "cookie_header", lambda platform: "BDUSS=test-tieba"
    )
    adapter = TiebaAdapter()
    assert "BDUSS=test-tieba" in adapter.session.headers.get("Cookie", "")


def test_zhihu_reuses_baidu_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    """不带 Cookie 访问 m.baidu.com 只回 1.4KB 空壳页（0 条链接），必须复用 BDUSS。"""
    monkeypatch.setattr(
        cookie_store_service,
        "cookie_header",
        lambda platform: "BDUSS=test-zhihu" if platform == "baidu" else "",
    )
    adapter = ZhihuAdapter()
    assert "BDUSS=test-zhihu" in adapter._source_headers("m_baidu").get("Cookie", "")
    # 搜狗不归属百度账号，不该带百度凭据
    assert "Cookie" not in adapter._source_headers("sogou")


def test_zhihu_result_text_filters_css_and_recovers_abstract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    monkeypatch.setattr(settings, "COLLECT_ZHIHU_ENABLED", True, raising=False)
    monkeypatch.setattr(settings, "COLLECT_ZHIHU_QUERIES", 1, raising=False)
    monkeypatch.setattr(settings, "COLLECT_MAX_QUERIES", 1, raising=False)
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", False, raising=False)
    adapter = ZhihuAdapter()
    _wire(adapter, [FakeResponse(text=_ZHIHU_NOISY_HTML)])

    posts = adapter.fetch({"keyword": "广东白云学院", "maxQueries": 1})
    assert len(posts) == 1
    post = posts[0]
    assert post.title.startswith("广东白云学院很差吗")
    assert "background-image" not in post.title
    assert post.publish_time is not None and post.publish_time.year == 2024
    # 摘要从转义 JSON 残留里捞回，且把 JSON 结构字符挡在正文外
    assert "白云会计学院" in post.content
    assert "isSingleLine" not in post.content


# ---------------------------------------------------------------- 多发现源（v1.30）

_ZHIHU_HTML_B = """
<html><body>
<div class="c-result">
  <a href="https://www.zhihu.com/question/49170637">广东白云学院很差吗? - 知乎</a>
  <span>2024年5月20日</span>
</div>
<div class="c-result">
  <a href="https://www.zhihu.com/question/777888999">白云学院后勤处态度恶劣 - 知乎</a>
  <span>2025年3月1日</span>
</div>
</body></html>
"""


def _zhihu_ready(monkeypatch: pytest.MonkeyPatch, sources: str) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    monkeypatch.setattr(settings, "COLLECT_ZHIHU_ENABLED", True, raising=False)
    monkeypatch.setattr(settings, "COLLECT_ZHIHU_QUERIES", 1, raising=False)
    monkeypatch.setattr(settings, "COLLECT_ZHIHU_SOURCES", sources, raising=False)
    monkeypatch.setattr(settings, "COLLECT_PROBE_WORDS", "投诉", raising=False)
    monkeypatch.setattr(settings, "COLLECT_QUERY_PLANNER_ENABLED", False, raising=False)


def test_zhihu_merges_sources_and_dedupes(monkeypatch: pytest.MonkeyPatch) -> None:
    """多源结果合并：同一问题只入库一次，不同源的问题都要收。"""
    _zhihu_ready(monkeypatch, "m_baidu,pc_baidu")
    adapter = ZhihuAdapter()
    _wire(adapter, [FakeResponse(text=_ZHIHU_HTML), FakeResponse(text=_ZHIHU_HTML_B)])

    posts = adapter.fetch({"keyword": "广东白云学院", "maxQueries": 1})
    urls = [post.url for post in posts]
    assert len(urls) == 3  # 49170637 两个源各命中一次，只保留一条
    assert len(set(urls)) == len(urls)
    assert any(url.endswith("/777888999") for url in urls)
    assert adapter.metrics.pages == 2


def test_zhihu_blocked_source_skips_only_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    """单源被风控只跳过该源：不熔断整轮、不影响后续源出数据。"""
    _zhihu_ready(monkeypatch, "m_baidu,pc_baidu")
    adapter = ZhihuAdapter()
    _wire(adapter, [FakeResponse(status_code=200, text="百度安全验证"), FakeResponse(text=_ZHIHU_HTML_B)])

    posts = adapter.fetch({"keyword": "广东白云学院", "maxQueries": 1})
    assert len(posts) == 2
    assert adapter.metrics.blocked == 1
    assert adapter.cooldown.active() is False


def test_zhihu_unknown_source_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    _zhihu_ready(monkeypatch, "not_exist")
    adapter = ZhihuAdapter()
    _wire(adapter, [FakeResponse(text=_ZHIHU_HTML_B)])

    assert len(adapter.fetch({"keyword": "广东白云学院", "maxQueries": 1})) == 2
