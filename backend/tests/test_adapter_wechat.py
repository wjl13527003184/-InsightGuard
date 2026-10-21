"""微信适配器单测（纯函数 + 假通道，不联网、不依赖数据库）。

覆盖 v1.18 新增的 wechat 适配器：
  1. 链接归一与文章稳定标识（防同文多链接重复入库）；
  2. 时间 / 计数 / 正文清洗；
  3. 文章搜索结果页、公众号搜索结果页、文章详情页解析；
  4. 频控（令牌桶）、配额、重试与熔断分类；
  5. 适配器编排：无发布时间丢弃、账号采集、命中风控熔断。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.core.config import settings
from app.services.adapters.wechat import WeChatAdapter
from app.services.adapters.wechat.account import to_account_row
from app.services.adapters.wechat.article import apply_detail, to_raw_post
from app.services.adapters.wechat.parsers import (
    article_key,
    normalize_article_url,
    parse_article_detail,
    parse_count,
    parse_publish_time,
    parse_search_page,
)
from app.services.adapters.wechat.provider_base import (
    CONTENT_ACCOUNT,
    CONTENT_ARTICLE,
    ProviderBlocked,
    SearchItem,
    SearchPage,
)
from app.services.adapters.wechat.throttle import (
    Quota,
    TokenBucket,
    classify_response,
    max_attempts,
    retry_delay,
)
from app.services.ingest_parser import RawPost

# ---------------------------------------------------------------- 样例页面

ARTICLE_LIST_HTML = """
<ul class="news-list">
  <li id="sogou_vr_11002601_box_0">
    <div class="txt-box">
      <h3><a target="_blank" href="/link?url=dn9a_abc123&amp;type=2" uigs="article_title_0">
        白云学院<em><!--red_beg-->强制<!--red_end--></em>实习引吐槽</a></h3>
      <p class="txt-info" id="sogou_vr_11002601_summary_0">
        有学生反映学校<em>强制</em>实习且不留宿，希望学校回应。</p>
      <div class="s-p">
        <span class="all-time-y2">校园观察</span>
        <span class="s2"><script>document.write(timeConvert('1697000000'))</script></span>
      </div>
    </div>
  </li>
  <li id="sogou_vr_11002601_box_1">
    <div class="txt-box">
      <h3><a href="https://mp.weixin.qq.com/s?__biz=MzA5MTIz&amp;mid=2650000001&amp;idx=1&amp;sn=abc&amp;chksm=deadbeef&amp;scene=21#rd">
        宿舍停电三天没人管</a></h3>
      <p class="txt-info">学生吐槽宿舍连续停电。</p>
      <div class="s-p">
        <a class="account" href="javascript:void(0);">白云校园墙</a>
        <span class="s2">2026-10-19</span>
      </div>
    </div>
  </li>
</ul>
"""

ACCOUNT_LIST_HTML = """
<ul class="news-list">
  <li id="sogou_vr_11002301_box_0">
    <div class="txt-box">
      <h3><a target="_blank" href="/link?url=acc123">白云学院学生会</a></h3>
      <p class="tit">微信号：byxyxsh</p>
      <dl><dt>功能介绍：</dt><dd>发布校园活动与通知</dd></dl>
      <div class="s-p">
        <span class="s2"><script>document.write(timeConvert('1697000000'))</script></span>
      </div>
    </div>
  </li>
</ul>
"""

ARTICLE_DETAIL_HTML = """
<html><head>
  <meta property="og:title" content="白云学院强制实习引吐槽" />
  <meta property="og:description" content="学生反映强制实习" />
  <meta property="og:image" content="https://mmbiz.qpic.cn/x.jpg" />
</head><body>
  <h1 class="rich_media_title" id="activity-name">白云学院强制实习引吐槽</h1>
  <a id="js_name">校园观察</a>
  <em id="publish_time">2026-10-19 09:30</em>
  <div class="rich_media_content" id="js_content">
    <p>有学生反映，学校强制实习且不提供住宿。</p>
    <section><div>已向辅导员投诉，仍无回应。</div></section>
  </div>
  <script>
    var biz = "MzA5MTIz";
    var mid = "2650000001";
    var idx = "1";
    var ct = "1697000000";
    var read_num = "1.2万";
    var like_num = "35";
    var old_like_num = "12";
  </script>
</body></html>
"""

CAPTCHA_HTML = """
<html><body><div class="tip">用户您好，您的访问过于频繁，请输入验证码</div></body></html>
"""


# ---------------------------------------------------------------- 链接归一


def test_normalize_article_url_drops_tracking_params() -> None:
    raw = (
        "https://mp.weixin.qq.com/s?__biz=MzA5MTIz&mid=2650000001&idx=1&sn=abc"
        "&chksm=deadbeef&scene=21&srcid=1001&key=secret&pass_ticket=ticket#rd"
    )
    url = normalize_article_url(raw)
    assert url == "https://mp.weixin.qq.com/s?__biz=MzA5MTIz&mid=2650000001&idx=1&sn=abc"
    assert "chksm" not in url and "scene" not in url and "key=" not in url


def test_normalize_article_url_handles_short_and_relative_links() -> None:
    assert normalize_article_url("https://mp.weixin.qq.com/s/AbCdEf123?scene=1") == (
        "https://mp.weixin.qq.com/s/AbCdEf123"
    )
    assert normalize_article_url("/link?url=dn9a_abc").startswith(
        "https://weixin.sogou.com/link?url="
    )
    assert normalize_article_url("//mp.weixin.qq.com/s/AbCdEf123").startswith("https://")


def test_article_key_prefers_biz_triplet() -> None:
    url = "https://mp.weixin.qq.com/s?__biz=MzA5MTIz&mid=2650000001&idx=2&sn=abc"
    assert article_key(url) == "MzA5MTIz:2650000001:2"
    assert article_key("https://mp.weixin.qq.com/s/AbCdEf123") == "s:AbCdEf123"


def test_same_article_with_different_tracking_has_same_key() -> None:
    base = "https://mp.weixin.qq.com/s?__biz=MzA5&mid=1&idx=1&sn=x"
    shared = base + "&chksm=aaa&scene=21"
    assert article_key(normalize_article_url(base)) == article_key(normalize_article_url(shared))


def test_sogou_link_keeps_only_token() -> None:
    raw = (
        "https://weixin.sogou.com/link?url=dn9a_TOKEN&type=2"
        "&query=%E5%B9%BF%E4%B8%9C&token=AAAA"
    )
    assert normalize_article_url(raw) == "https://weixin.sogou.com/link?url=dn9a_TOKEN"


# ---------------------------------------------------------------- 时间与计数


def test_parse_publish_time_variants() -> None:
    epoch = parse_publish_time("1697000000")
    assert epoch is not None and (epoch.year, epoch.month, epoch.day) == (2023, 10, 11)
    wrapped = parse_publish_time("<script>timeConvert('1697000000')</script>")
    assert wrapped == epoch
    assert parse_publish_time("2026-10-19 09:30") == datetime(2026, 10, 19, 9, 30)
    assert parse_publish_time("2026年10月19日") == datetime(2026, 10, 19)
    assert parse_publish_time("2026/10/19 09:30:05") == datetime(2026, 10, 19, 9, 30, 5)


def test_parse_publish_time_relative() -> None:
    base = datetime(2026, 10, 21, 12, 0, 0)
    assert parse_publish_time("刚刚", base=base) == base
    assert parse_publish_time("3小时前", base=base) == base - timedelta(hours=3)
    assert parse_publish_time("昨天 08:05", base=base) == datetime(2026, 10, 20, 8, 5)


def test_parse_publish_time_unknown_returns_none() -> None:
    assert parse_publish_time("") is None
    assert parse_publish_time(None) is None
    assert parse_publish_time("昨天下午") is None


def test_parse_count_handles_wan_and_suffix() -> None:
    assert parse_count("1.2万") == 12000
    assert parse_count("10万+") == 100000
    assert parse_count("3,024") == 3024
    assert parse_count("") == 0


# ---------------------------------------------------------------- 搜索页解析


def test_parse_article_search_page() -> None:
    items = parse_search_page(ARTICLE_LIST_HTML, CONTENT_ARTICLE, keyword="白云学院")
    assert len(items) == 2

    first = items[0]
    assert first.content_type == CONTENT_ARTICLE
    assert first.title == "白云学院强制实习引吐槽"  # <em> 高亮标签已清洗
    assert "强制实习" in first.summary
    assert first.author == "校园观察"
    assert first.url.startswith("https://weixin.sogou.com/link?url=")
    assert first.publish_time is not None and first.publish_time.year == 2023
    assert first.extra["keyword"] == "白云学院"

    second = items[1]
    assert second.url == "https://mp.weixin.qq.com/s?__biz=MzA5MTIz&mid=2650000001&idx=1&sn=abc"
    assert second.raw_id == "MzA5MTIz:2650000001:1"
    assert second.author_id == "MzA5MTIz"
    assert second.publish_time == datetime(2026, 10, 19)


def test_parse_account_search_page() -> None:
    items = parse_search_page(ACCOUNT_LIST_HTML, CONTENT_ACCOUNT)
    assert len(items) == 1
    item = items[0]
    assert item.content_type == CONTENT_ACCOUNT
    assert item.title == "白云学院学生会"
    assert item.raw_id == "name:白云学院学生会"  # 搜索页拿不到 __biz 时用名字占位
    assert item.extra["alias"] == "byxyxsh"
    assert item.extra["description"] == "发布校园活动与通知"

    row = to_account_row(item)
    assert row is not None
    assert row["biz"] == "name:白云学院学生会"
    assert row["alias"] == "byxyxsh"


def test_parse_search_page_empty_and_captcha() -> None:
    assert parse_search_page("", CONTENT_ARTICLE) == []
    assert parse_search_page(CAPTCHA_HTML, CONTENT_ARTICLE) == []


# ---------------------------------------------------------------- 详情页解析


def test_parse_article_detail_extracts_all_fields() -> None:
    detail = parse_article_detail(
        ARTICLE_DETAIL_HTML,
        url="https://mp.weixin.qq.com/s?__biz=MzA5MTIz&mid=2650000001&idx=1&sn=abc",
    )
    assert detail["title"] == "白云学院强制实习引吐槽"
    assert detail["author"] == "校园观察"
    assert detail["biz"] == "MzA5MTIz"
    assert "强制实习且不提供住宿" in detail["content"]
    assert "已向辅导员投诉" in detail["content"]
    assert detail["metrics"] == {"readCount": 12000, "likeCount": 35, "watchCount": 12}
    # ct 时间戳优先于页面上的 em 文本
    assert detail["publish_time"] is not None and detail["publish_time"].year == 2023


def test_parse_article_detail_missing_metrics_stay_empty() -> None:
    detail = parse_article_detail("<html><h1 id='activity-name'>标题</h1></html>")
    assert detail["metrics"] == {}  # 不写 0：缺失 ≠ 真实零互动


# ---------------------------------------------------------------- 抽取器


def test_article_to_raw_post_maps_fields_and_keeps_counts_out_of_metrics() -> None:
    item = parse_search_page(ARTICLE_LIST_HTML, CONTENT_ARTICLE)[1]
    detail = parse_article_detail(ARTICLE_DETAIL_HTML, url=item.url)
    post = to_raw_post(apply_detail(item, detail))

    assert isinstance(post, RawPost)
    assert post.platform_code == "weixin"
    assert post.content_type == "article"
    assert "强制实习且不提供住宿" in post.content
    assert post.likes == 35
    assert post.extra["readCount"] == 12000
    assert post.extra["watchCount"] == 12
    assert post.extra["detailFetched"] is True
    assert "detailContent" not in post.extra  # 正文不重复存一份到 ext_json


def test_article_to_raw_post_requires_body() -> None:
    assert to_raw_post(SearchItem(content_type=CONTENT_ARTICLE, raw_id="x")) is None


def test_raw_post_default_content_type_is_post() -> None:
    assert RawPost(title="t", content="c").content_type == "post"


# ---------------------------------------------------------------- 频控与重试


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def clock(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


def test_token_bucket_enforces_interval() -> None:
    fake = FakeClock()
    bucket = TokenBucket(interval=6.0, jitter=0.0, clock=fake.clock, sleep=fake.sleep)
    bucket.acquire()
    assert fake.t == 0.0
    bucket.acquire()
    assert fake.t >= 6.0
    bucket.acquire()
    assert fake.t >= 12.0


def test_token_bucket_jitter_adds_delay_within_range() -> None:
    fake = FakeClock()
    bucket = TokenBucket(interval=6.0, jitter=1.0, clock=fake.clock, sleep=fake.sleep)
    bucket.acquire()
    bucket.acquire()
    assert 6.0 <= fake.t <= 7.0


def test_quota_blocks_after_limit() -> None:
    quota = Quota(limit=2)
    assert quota.consume() is True
    assert quota.consume() is True
    assert quota.consume() is False
    assert quota.exhausted is True
    assert quota.remaining == 0


def test_classify_response_separates_block_from_retry() -> None:
    assert classify_response(200, body="<html>正常结果</html>") == "ok"
    assert classify_response(200, body=CAPTCHA_HTML) == "blocked"
    assert classify_response(302, location="https://weixin.sogou.com/antispider/?x=1") == "blocked"
    assert classify_response(302, location="https://passport.weixin.qq.com/login") == "blocked"
    assert classify_response(429) == "retry"
    assert classify_response(503) == "retry"
    assert classify_response(404) == "fatal"
    # 429 只给一次重试，其他可重试状态给两次
    assert max_attempts(429) == 1
    assert max_attempts(500) == 2
    assert retry_delay(1) == 2.0
    assert retry_delay(9) == 5.0


# ---------------------------------------------------------------- 适配器编排


class FakeProvider:
    """假通道：记录调用次数，可指定第 N 次调用命中风控。"""

    code = "fake"
    supports = {CONTENT_ARTICLE, CONTENT_ACCOUNT}

    def __init__(self, articles, accounts=None, block_at=None) -> None:
        self.articles = articles
        self.accounts = accounts or []
        self.block_at = block_at
        self.calls = 0

    def search(self, keyword, content_type, page):
        self.calls += 1
        if self.block_at is not None and self.calls >= self.block_at:
            raise ProviderBlocked("命中验证码")
        if content_type == CONTENT_ACCOUNT:
            return SearchPage(items=self.accounts, page=page, has_more=False)
        return SearchPage(items=self.articles if page == 1 else [], page=page, has_more=False)

    def detail(self, item):
        return item


def _adapter_with(provider) -> WeChatAdapter:
    adapter = WeChatAdapter()
    adapter.provider = provider
    return adapter


def test_adapter_collects_articles_and_accounts(monkeypatch) -> None:
    monkeypatch.setattr(settings, "WECHAT_FETCH_DETAIL", False, raising=False)
    articles = parse_search_page(ARTICLE_LIST_HTML, CONTENT_ARTICLE)
    # 追加一条无发布时间的文章：应被丢弃（v1.16「无发布时间不入库」口径）
    articles.append(
        SearchItem(
            content_type=CONTENT_ARTICLE,
            raw_id="no-time",
            title="没有发布时间的文章",
            summary="摘要",
            url="https://mp.weixin.qq.com/s/NoTime123",
        )
    )
    accounts = parse_search_page(ACCOUNT_LIST_HTML, CONTENT_ACCOUNT)
    adapter = _adapter_with(FakeProvider(articles, accounts))

    posts = adapter.fetch({
        "keywords": ["白云学院"],
        "contentTypes": ["article", "account"],
        "fetchDetail": False,
    })

    assert len(posts) == 2
    assert all(post.publish_time is not None for post in posts)
    assert all("没有发布时间" not in post.title for post in posts)
    rows = adapter.pop_accounts()
    assert len(rows) == 1
    assert rows[0]["name"] == "白云学院学生会"
    assert adapter.cookie_expired is False


def test_adapter_dedupes_same_article_across_pages(monkeypatch) -> None:
    monkeypatch.setattr(settings, "WECHAT_FETCH_DETAIL", False, raising=False)
    item = parse_search_page(ARTICLE_LIST_HTML, CONTENT_ARTICLE)[1]
    adapter = _adapter_with(FakeProvider([item, item]))

    posts = adapter.fetch({
        "keywords": ["白云学院"],
        "contentTypes": ["article"],
        "fetchDetail": False,
    })
    assert len(posts) == 1


def test_adapter_fuses_on_captcha(monkeypatch) -> None:
    monkeypatch.setattr(settings, "WECHAT_FETCH_DETAIL", False, raising=False)
    articles = parse_search_page(ARTICLE_LIST_HTML, CONTENT_ARTICLE)
    adapter = _adapter_with(FakeProvider(articles, block_at=1))

    posts = adapter.fetch({"keywords": ["白云学院"], "contentTypes": ["article"]})

    assert posts == []
    assert adapter.cookie_expired is True  # 供 collect_service 回写 last_status=failed
    assert adapter.provider.calls == 1     # 熔断后不再请求


class ArticleOnlyProvider(FakeProvider):
    """只支持文章的通道（对应公开页通道实测拿不到公众号账号）。"""

    supports = {CONTENT_ARTICLE}


def test_adapter_skips_content_types_unsupported_by_provider(monkeypatch) -> None:
    monkeypatch.setattr(settings, "WECHAT_FETCH_DETAIL", False, raising=False)
    articles = parse_search_page(ARTICLE_LIST_HTML, CONTENT_ARTICLE)
    adapter = _adapter_with(ArticleOnlyProvider(articles))

    posts = adapter.fetch({
        "keywords": ["白云学院"],
        "contentTypes": ["article", "account"],
        "fetchDetail": False,
    })

    assert len(posts) == 2
    # 账号请求未被发出（否则会把「入口不可用」伪装成「没有账号」）
    assert adapter.provider.calls == 1
    assert adapter.pop_accounts() == []


def test_adapter_detail_blocked_keeps_list_results(monkeypatch) -> None:
    """详情页被拦截时只停止抓正文，列表结果仍用摘要入库，且不标记整轮失败。"""
    monkeypatch.setattr(settings, "WECHAT_FETCH_DETAIL", True, raising=False)
    articles = parse_search_page(ARTICLE_LIST_HTML, CONTENT_ARTICLE)

    class BlockingDetailProvider(FakeProvider):
        def detail(self, item):
            raise ProviderBlocked("正文页跳反爬验证页")

    adapter = _adapter_with(BlockingDetailProvider(articles))

    posts = adapter.fetch({"keywords": ["白云学院"], "contentTypes": ["article"]})

    assert len(posts) == 2
    assert all(post.content for post in posts)   # 摘要兜底为正文
    assert adapter.detail_blocked is True
    assert adapter.cookie_expired is False       # 不误报整轮失败
    assert adapter.provider.calls == 1           # 详情被拦后不再尝试
