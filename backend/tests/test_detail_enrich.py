"""详情页补全单测（v1.22）：正文提取、开关与配额、三家适配器的补全逻辑。

全部为纯逻辑 / 假会话测试：不联网、不依赖数据库、不产生真实等待。
"""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import settings
from app.services.adapters.baidu_news import BaiduNewsAdapter
from app.services.adapters.base import BaseAdapter
from app.services.adapters.bilibili import BilibiliAdapter
from app.services.adapters.rate_limit import Quota, TokenBucket
from app.services.adapters.text_extract import html_to_article_text
from app.services.adapters.tieba import TiebaAdapter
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
        self.calls: list[str] = []
        self.headers: dict[str, str] = {}
        self.cookies = _FakeCookies()

    def request(self, _method: str, url: str, **_kwargs: Any) -> FakeResponse:
        self.calls.append(url)
        if not self.responses:
            raise AssertionError("发出了预期之外的请求（应被开关/配额/正文长度拦截）")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _FakeCookies:
    def get(self, _name: str) -> None:
        return None


def _wire(adapter: BaseAdapter, responses: list[Any]) -> FakeSession:
    session = FakeSession(responses)
    adapter.session = session  # type: ignore[assignment]
    adapter.bucket = TokenBucket(interval=0.0, jitter=0.0, clock=lambda: 0.0, sleep=lambda _s: None)
    adapter.quota = Quota(limit=10)
    return session


def _short_post(url: str, title: str = "广东白云学院 吐槽") -> RawPost:
    return RawPost(title=title, content=title, url=url, platform_code="test")


# ---------------------------------------------------------------- 正文提取


def test_html_to_article_text_strips_scripts_and_tags() -> None:
    html = """
    <html><head><style>.a{color:red}</style></head>
    <body>
      <script>var x = 1;</script>
      <div class="content"><p>学校强制实习还不给住宿，学生在群里集体吐槽。</p></div>
      <div>首页</div>
    </body></html>
    """
    text = html_to_article_text(html)
    assert "学校强制实习" in text
    assert "var x" not in text
    assert "color:red" not in text
    # 过短的行（导航）被丢弃
    assert "首页" not in text


def test_html_to_article_text_strips_partial_script_block() -> None:
    """切片后的残缺 script/style（只有开标签）也要清掉（v1.29）。

    从整页中间截一段 HTML 做正文提取时，`</script>` 往往不在片段里，
    成对匹配失效，内联 JS 会整段漏进正文。
    """
    html = (
        '<div class="c-result">食堂涨价且分量变少，学生多次投诉无果。</div>'
        "<style>.cos-android .ai-item{background-image:url(/x.png)}"
        "<script>var y=1;</script>"
    )
    text = html_to_article_text(html)
    assert "食堂涨价" in text
    assert "background-image" not in text
    assert "var y" not in text


def test_html_to_article_text_unescapes_entities_and_limits() -> None:
    html = "<p>A&amp;B 是我们宿舍的真实情况，已经反映三次没有任何回应。</p>"
    text = html_to_article_text(html, limit=10)
    assert text.startswith("A&B")
    assert len(text) <= 10


def test_html_to_article_text_empty_input() -> None:
    assert html_to_article_text("") == ""
    assert html_to_article_text(None) == ""


# ---------------------------------------------------------------- 开关与配额


def test_detail_budget_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_DETAIL_ENABLED", False, raising=False)
    adapter = BilibiliAdapter()
    assert adapter.detail_budget({}) == 0


def test_detail_budget_respects_params_and_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COLLECT_DETAIL_ENABLED", True, raising=False)
    monkeypatch.setattr(settings, "COLLECT_DETAIL_MAX_PER_RUN", 5, raising=False)
    adapter = BilibiliAdapter()
    assert adapter.detail_budget({}) == 5
    assert adapter.detail_budget({"detailMaxPerRun": 2}) == 2
    # 上限 20，避免单轮把配额打满
    assert adapter.detail_budget({"detailMaxPerRun": 999}) == 20


def test_base_enrich_is_noop() -> None:
    class _Noop(BaseAdapter):
        code = "noop"
        name = "无补全"

        def fetch(self, params: dict[str, Any] | None = None) -> list:  # pragma: no cover
            return []

    adapter = _Noop()
    posts = [_short_post("https://example.org/a")]
    assert adapter.enrich_posts(posts, 5) == 0
    assert posts[0].content == "广东白云学院 吐槽"


# ---------------------------------------------------------------- B站补全


def test_bilibili_enrich_fills_desc_and_stat(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = BilibiliAdapter()
    _wire(
        adapter,
        [FakeResponse(payload={
            "code": 0,
            "data": {
                "title": "白云学院宿舍问题",
                "desc": "宿舍停电三天没人处理，评论区很多同学在吐槽学校后勤。",
                "stat": {"reply": 42, "like": 7},
            },
        })],
    )
    posts = [_short_post("https://www.bilibili.com/video/BV1xx411c7mD")]

    assert adapter.enrich_posts(posts, 1) == 1
    assert "宿舍停电三天" in posts[0].content
    assert posts[0].comments == 42
    assert posts[0].likes == 7
    assert adapter.metrics.enriched == 1


def test_bilibili_enrich_supports_av_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """实测搜索结果 arcurl 为 av 号，必须用 aid 查询，否则补全永远为空。"""
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = BilibiliAdapter()
    _wire(
        adapter,
        [FakeResponse(payload={
            "code": 0,
            "data": {"title": "食堂问题", "desc": "食堂饭菜有异物，学生投诉无门。", "stat": {}},
        })],
    )
    posts = [_short_post("http://www.bilibili.com/video/av117372681717385")]

    assert adapter.enrich_posts(posts, 1) == 1
    assert "食堂饭菜有异物" in posts[0].content


def test_bilibili_enrich_skips_when_content_is_long(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = BilibiliAdapter()
    session = _wire(adapter, [])  # 任何请求都会让用例失败
    post = RawPost(
        title="t", content="x" * 600, url="https://www.bilibili.com/video/BV1xx411c7mD"
    )

    assert adapter.enrich_posts([post], 1) == 0
    assert session.calls == []


# ---------------------------------------------------------------- 贴吧补全


def test_tieba_enrich_extracts_first_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = TiebaAdapter()
    _wire(
        adapter,
        [FakeResponse(text=(
            '<div class="d_post_content j_d_post_content">'
            "学校食堂涨价还不说，学生投诉了也没人管，希望曝光一下。"
            "</div>"
        ))],
    )
    posts = [_short_post("https://tieba.baidu.com/p/123456")]

    assert adapter.enrich_posts(posts, 1) == 1
    assert "食堂涨价" in posts[0].content
    assert adapter.metrics.enriched == 1


def test_tieba_enrich_stops_when_quota_exhausted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = TiebaAdapter()
    session = _wire(adapter, [])
    adapter.quota = Quota(limit=0)

    assert adapter.enrich_posts([_short_post("https://tieba.baidu.com/p/1")], 3) == 0
    assert session.calls == []


# ---------------------------------------------------------------- 百度补全


def test_baidu_enrich_extracts_article_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = BaiduNewsAdapter()
    body = "".join(["学校强制学生参加收费培训，家长多次投诉没有结果。" * 3])
    _wire(adapter, [FakeResponse(text=f'<div id="content"><p>{body}</p></div>')])
    posts = [_short_post("https://news.example.org/a/1")]

    assert adapter.enrich_posts(posts, 1) == 1
    assert "强制学生参加收费培训" in posts[0].content
    assert adapter.metrics.enriched == 1


def test_baidu_enrich_ignores_too_short_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.adapters.base.time.sleep", lambda _s: None)
    adapter = BaiduNewsAdapter()
    _wire(adapter, [FakeResponse(text="<html><body>页面不存在</body></html>")])
    posts = [_short_post("https://news.example.org/a/2")]

    assert adapter.enrich_posts(posts, 1) == 0
    assert posts[0].content == "广东白云学院 吐槽"
