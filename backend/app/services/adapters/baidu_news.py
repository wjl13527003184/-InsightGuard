"""百度资讯搜索适配器：搜索结果页解析（FR-006 v1.6）。

主入口：GET https://www.baidu.com/s?tn=news&word={keyword}&rn=20
PC 端被风控时自动回落移动端：GET https://m.baidu.com/s?word={keyword}（实测风控更宽松）。
搜索策略：主体词 + 「主体词×负面探测词」组合（COLLECT_PROBE_WORDS）——实测直接搜
「广东白云学院」的结果页被官网/百科占据，抓不到真实讨论；组合探测词才能命中舆情内容。
可在 .env 配置 BAIDU_COOKIE（浏览器登录后的普通 Cookie）提升成功率。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import quote

from app.core.config import settings
from app.core.logging import get_logger
from app.services import cookie_store_service as cookie_store
from app.services.adapters.base import BaseAdapter, clean_html
from app.services.adapters.rate_limit import BLOCK_MARKERS
from app.services.adapters.text_extract import html_to_article_text

logger = get_logger(__name__)

SEARCH_URL = "https://www.baidu.com/s?tn=news&word={kw}&rn={rn}&pn={pn}"
MOBILE_SEARCH_URL = "https://m.baidu.com/s?word={kw}&pn={pn}"
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)

# 结果标题链接（h3 内 a 标签；PC 与移动端结构通用）
_RE_LINK = re.compile(r'<h3[^>]*>.*?<a[^>]+href="(http[^"]+)"[^>]*>(.*?)</a>.*?</h3>', re.S)
# PC 端结果块 c-author 里的「来源 + 时间」文本
_RE_AUTHOR = re.compile(r'<p class="c-author[^"]*">(.*?)</p>', re.S)
# 相对时间或绝对日期；百度对旧结果常只给「2026年10月15日」（无时分），
# 此前要求必须带 HH:MM 会漏解析，导致发布时间回落到采集时间（v1.15 修复）
_RE_TIME = re.compile(
    r"(\d+\s*(?:分钟|小时|天)前"
    r"|\d{4}[-年]\d{1,2}[-月]\d{1,2}日?(?:\s*\d{1,2}:\d{2})?"
    r"|\d{1,2}月\d{1,2}日(?:\s*\d{1,2}:\d{2})?)"
)

# 结果真实来源归一（v1.8）：百度只是搜索入口，结果实际来自各平台，
# 按链接域名把 platform_code 归一到 yuqing_source 字典，避免「都显示百度」。
# 顺序敏感：先匹配长域名；未命中的保留 baidu_news（百度域资讯/无法识别）。
URL_PLATFORM_MAP: list[tuple[str, str]] = [
    ("tieba.baidu.com", "tieba"),
    ("zhidao.baidu.com", "zhidao"),
    ("baike.baidu.com", "baike"),
    ("baijiahao.baidu.com", "baijiahao"),
    ("mbd.baidu.com", "baijiahao"),
    ("mp.weixin.qq.com", "weixin"),
    ("weibo.com", "weibo"),
    ("weibo.cn", "weibo"),
    ("zhihu.com", "zhihu"),
    ("bilibili.com", "bilibili"),
    ("xiaohongshu.com", "xiaohongshu"),
    ("douyin.com", "douyin"),
    (".gov.cn", "news_media"),
    (".edu.cn", "news_media"),
    ("thepaper.cn", "news_media"),
    ("cnr.cn", "news_media"),
    ("sina.com", "news_media"),
    ("cfsn.cn", "news_media"),
]


def platform_of(url: str | None) -> str:
    """按结果链接域名归一真实来源平台。"""
    if not url:
        return "baidu_news"
    lower = url.lower()
    for domain, code in URL_PLATFORM_MAP:
        if domain in lower:
            return code
    return "baidu_news"


def _parse_relative(text: str) -> datetime | None:
    """解析「x小时前」等相对时间与「2026年10月15日[ 12:30]」绝对时间。"""
    text = text.strip()
    match = re.match(r"(\d+)\s*(分钟|小时|天)前", text)
    if match:
        from datetime import timedelta

        from app.core.timeutil import now

        value = int(match.group(1))
        unit = {"分钟": 60, "小时": 3600, "天": 86400}[match.group(2)]
        return now() - timedelta(seconds=value * unit)
    for fmt in (
        "%Y年%m月%d日 %H:%M",
        "%Y-%m-%d %H:%M",
        "%Y年%m月%d日",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    # 只给「10月15日」时按当年补全，晚于当前日期则回退一年（与微博口径一致）
    match = re.fullmatch(r"(\d{1,2})月(\d{1,2})日(?:\s*(\d{1,2}):(\d{2}))?", text)
    if match:
        from datetime import timedelta

        from app.core.timeutil import now

        current = now()
        candidate = datetime(
            current.year, int(match.group(1)), int(match.group(2)),
            int(match.group(3) or 0), int(match.group(4) or 0),
        )
        return candidate - timedelta(days=365) if candidate > current else candidate
    return None


class BaiduNewsAdapter(BaseAdapter):
    code = "baidu_news"
    name = "百度资讯"

    def __init__(self) -> None:
        super().__init__()
        self.session.headers.update({
            "Referer": "https://www.baidu.com/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })
        # v1.32：Cookie 以可视化 Cookie 库为准，库里没有才回落 .env
        baidu_cookie = cookie_store.cookie_header("baidu")
        if baidu_cookie:
            self.session.headers["Cookie"] = baidu_cookie

    def _get_html(
        self, url: str, page: int, attempts: int = 3, *, detect_block: bool = True
    ) -> str | None:
        """带重试的抓取：百度会对新会话先返回跳转壳页，随 Cookie 沉积后放行。

        风控页与壳页的判定交给 `BaseAdapter.fetch_html`：前者熔断本轮并进入冷却，
        后者退避重试——不再由各适配器各自 sleep，节奏统一由令牌桶控制。

        `detect_block=False` 用于 PC 入口：PC 被拦时仍要留一次移动端回落机会，
        因此不在这一层熔断（移动端命中风控才真正熔断）。
        """

        def _validate(html: str, resp: Any) -> str | None:
            # 注意：移动端正常页面会包含 wappass（百度 JS SDK 名），不能作为风控特征；
            # 风控页特征：标题「百度安全验证」，或极短页面中出现「安全验证」
            if detect_block and (
                "百度安全验证" in html or (len(html) < 4000 and "安全验证" in html)
            ):
                self.warn(
                    "百度触发风控（安全验证），建议更新 .env 中的 BAIDU_COOKIE",
                    page=page + 1,
                )
                return "blocked"
            # 壳页特征：无结果标题结构，退避后重试
            if "<h3" not in html:
                return "retry"
            return None

        return self.fetch_html(
            url,
            timeout=15,
            attempts=attempts,
            markers=BLOCK_MARKERS if detect_block else (),
            validator=_validate,
        )

    def _fetch_html(self, url: str, page: int, mobile: bool = False) -> str | None:
        """按入口类型设置 UA 后抓取，结束后还原。"""
        original_ua = self.session.headers.get("User-Agent")
        if mobile:
            self.session.headers["User-Agent"] = MOBILE_UA
        try:
            return self._get_html(url, page, detect_block=mobile)
        finally:
            if original_ua:
                self.session.headers["User-Agent"] = original_ua

    def _queries(self, params: dict[str, Any] | None) -> list[str]:
        """构造搜索词列表：主体词 + 「主体词×负面探测词」组合。

        实测直接搜「广东白云学院」的结果页被官网/百科占据，抓不到真实讨论；
        组合探测词（如「广东白云学院 投诉」）才能命中舆情内容。
        v1.21 起优先用库驱动词表（`query_planner`），并按本轮配额截断。
        """
        custom = (params or {}).get("keywords")
        if isinstance(custom, list) and custom:
            return [str(k).strip() for k in custom if str(k).strip()]
        return self.limited_queries(params)

    def fetch(self, params: dict[str, Any] | None = None) -> list:
        if not self.start_run(params):
            return []
        pages = self.max_pages(params)
        posts: list = []
        mobile_fallback = False
        seen_urls: set[str] = set()
        queries = self._queries(params)
        self.metrics.queries = len(queries)

        for query in queries:
            for page in range(pages):
                if not self.can_continue():
                    break
                if mobile_fallback:
                    url = MOBILE_SEARCH_URL.format(kw=quote(query), pn=page * 10)
                    html = self._fetch_html(url, page, mobile=True)
                else:
                    url = SEARCH_URL.format(kw=quote(query), rn=20, pn=page * 20)
                    html = self._get_html(url, page)
                    if html is None and page == 0:
                        # PC 端被风控：回落移动端（实测风控更宽松）
                        self.warn("PC 端不可用，回落移动端 m.baidu.com", page=page + 1)
                        mobile_fallback = True
                        url = MOBILE_SEARCH_URL.format(kw=quote(query), pn=0)
                        html = self._fetch_html(url, page, mobile=True)
                if html is None:
                    break

                found = 0
                for match in _RE_LINK.finditer(html):
                    link, title_html = match.group(1), match.group(2)
                    title = clean_html(title_html)
                    if not title or link in seen_urls:
                        continue
                    # 结果块后的 c-author 摘要：来源名 + 相对/绝对时间
                    tail = html[match.end(): match.end() + 900]
                    author = None
                    publish_time = None
                    author_match = _RE_AUTHOR.search(tail)
                    if author_match:
                        text = clean_html(author_match.group(1))
                        text = re.sub(r"\d{4}[-年]\d{1,2}[-月]\d{1,2}日?[\s]*[\d:]*", "", text).strip()
                        author = text or None
                    time_match = _RE_TIME.search(tail)
                    if time_match:
                        publish_time = _parse_relative(time_match.group(1))
                    posts.append(self.make_post(
                        title=title,
                        content=title,  # 只存标题原文；严禁把搜索词注入正文参与匹配（会造成关键词误命中）
                        author=author,
                        platform_code=platform_of(link),  # v1.8：按链接域名归一真实来源
                        url=link,
                        publish_time=publish_time,
                    ))
                    seen_urls.add(link)
                    found += 1

                if found == 0:
                    self.warn("百度资讯结果解析为空（页面可能改版或被风控）", page=page + 1)
                    break
                self.metrics.pages += 1
                self.metrics.fetched = len(posts)
                logger.info(
                    "百度资讯翻页完成",
                    extra={"adapter": self.code, "keyword": query, "page": page + 1, "fetched": found},
                )
            if not self.can_continue():
                break

        logger.info(
            "百度资讯抓取完成",
            extra={
                "adapter": self.code,
                "queries": len(queries),
                "fetched": len(posts),
                "metrics": self.metrics.as_dict(),
            },
        )
        return posts

    # ---------------------------------------------------------------- 详情补全

    def enrich_posts(self, posts: list, budget: int) -> int:
        """进结果链接补正文（v1.22，需手动开启）。

        百度资讯列表只给标题，正文缺失会让「主体词 + 负面词」跨句漏判；
        这里只抓前 budget 条、只做通用文本提取，失败静默跳过（不熔断）。
        """
        filled = 0
        for post in posts:
            if filled >= budget or not self.can_continue():
                break
            if not post.url or not post.url.startswith("http"):
                continue
            if len(post.content or "") >= settings.COLLECT_DETAIL_MIN_CHARS:
                continue
            html = self.fetch_html(
                post.url,
                timeout=float(settings.COLLECT_DETAIL_TIMEOUT_SECONDS),
                attempts=1,
                encoding=None,
            )
            if not html:
                continue
            text = html_to_article_text(html, limit=1200)
            # 短于 60 字基本是跳转页/版权页，补进来只会稀释匹配
            if len(text) < 60:
                continue
            post.content = f"{post.title} {text}".strip()[:5000]
            filled += 1
        self.metrics.enriched = filled
        return filled
