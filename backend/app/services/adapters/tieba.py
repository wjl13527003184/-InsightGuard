"""贴吧公开搜索适配器：全站搜索结果页解析（FR-006 v1.6）。

接口：GET https://tieba.baidu.com/f/search/res?ie=utf-8&qw={keyword}
解析搜索结果 HTML（主题标题、摘要、作者、时间、帖子链接）。无需登录。
页码参数 pn 按每页 20 条递增。贴吧页面改版可能导致解析为空，此时告警返回。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import quote, unquote

from app.core.config import settings
from app.core.logging import get_logger
from app.services import cookie_store_service as cookie_store
from app.services.adapters.base import BaseAdapter, clean_html
from app.services.adapters.text_extract import html_to_article_text

logger = get_logger(__name__)

SEARCH_URL = "https://tieba.baidu.com/f/search/res?ie=utf-8&qw={kw}&pn={pn}"
#: 吧内主题列表（v1.23 第二入口）：搜索入口是「全站按关键词搜」，会漏掉吧内日常讨论
BAR_URL = "https://tieba.baidu.com/f?kw={kw}&ie=utf-8&pn=0"
_TIEBA_TIME_FMT = "%Y-%m-%d %H:%M"

#: 贴吧对未登录/风控 IP 全站返回 403「百度安全验证」（v1.29 实测：搜索页与吧内
#: 列表一致，带不带 BDUSS 都一样）。403 在此站等同风控，命中即熔断，不按普通 4xx
#: 每轮继续重撞。
_BLOCK_STATUS = frozenset({403})
#: 连续多少个查询词「完全拿不到页面」就判定站点不可达并提前结束本轮。
#: 未熔断超时也需要短路：每词 2 次 × 10s，4 个词就是 80s 白等。
_DEAD_AFTER_QUERIES = 2

# 结果块：thread 主题链接 + 标题
_RE_BLOCK = re.compile(
    r'<a[^>]+href="(/p/\d+[^"]*)"[^>]*class="bluelink"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+href="/p/|\Z)',
    re.S,
)
# 块内摘要
_RE_CONTENT = re.compile(r'<div class="p_content">(.*?)</div>', re.S)
# 块内作者
_RE_AUTHOR = re.compile(r'/home/page/\?uname=([^"&]+)')
# 块内时间（相对/绝对）
_RE_DATE = re.compile(r'class="p_green_pDate"[^>]*>([^<]+)<')
# 帖子页首楼正文（详情补全用）
_RE_FLOOR = re.compile(r'<div class="d_post_content[^"]*"[^>]*>(.*?)</div>', re.S)
# 吧内列表：每个 <li class="j_thread_list"> 内取链接、标题与最后回复时间
_RE_BAR_BLOCK = re.compile(r'<li[^>]+class="[^"]*j_thread_list[^"]*"[^>]*>(.*?)</li>', re.S)
_RE_BAR_LINK = re.compile(r'href="/p/(\d+)"')
_RE_BAR_TITLE = re.compile(r'title="([^"]+)"')
_RE_BAR_DATE = re.compile(r'class="threadlist_reply_date[^"]*"[^>]*>([^<]+)<')


def _parse_date(text: str) -> datetime | None:
    text = clean_html(text)
    for fmt in (_TIEBA_TIME_FMT, "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    # 吧内列表只给「MM-DD [HH:MM]」（当年，若晚于今天则视为去年）
    match = re.match(r"^(\d{1,2})-(\d{1,2})(?:\s+\d{1,2}:\d{2})?$", text)
    if match:
        from app.core.timeutil import now

        base = now()
        try:
            parsed = datetime(base.year, int(match.group(1)), int(match.group(2)))
        except ValueError:
            return None
        if parsed > base:
            parsed = parsed.replace(year=base.year - 1)
        return parsed
    # 相对时间（x 秒/分钟/小时/天前）以采集时间为基准近似
    match = re.match(r"(\d+)\s*(秒|分钟|小时|天)前", text)
    if match:
        from app.core.timeutil import now

        value = int(match.group(1))
        unit = {"秒": 1, "分钟": 60, "小时": 3600, "天": 86400}[match.group(2)]
        return now() - __import__("datetime").timedelta(seconds=value * unit)
    return None


class TiebaAdapter(BaseAdapter):
    code = "tieba"
    name = "贴吧"

    def __init__(self) -> None:
        super().__init__()
        # 复用 .env 的 BAIDU_COOKIE（与百度资讯同源账号）：未登录态下贴吧更容易被
        # 判为爬虫直接 403；带上 BDUSS 后成功率与页面完整度都更稳。
        self.session.headers.update({
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Referer": "https://tieba.baidu.com/",
        })
        baidu_cookie = cookie_store.cookie_header("baidu")
        if baidu_cookie:
            self.session.headers["Cookie"] = baidu_cookie

    def fetch(self, params: dict[str, Any] | None = None) -> list:
        if not self.start_run(params):
            return []
        pages = self.max_pages(params)
        posts: list = []
        seen: set[str] = set()
        queries = self.limited_queries(params)
        self.metrics.queries = len(queries)
        dead_queries = 0

        for keyword in queries:
            for page in range(pages):
                if not self.can_continue():
                    break
                url = SEARCH_URL.format(kw=quote(keyword), pn=page * 20)
                html = self.fetch_html(url, timeout=10, attempts=2, block_status=_BLOCK_STATUS)
                if html is None:
                    # 一整页都拿不到（超时/风控）：这个词没有任何产出，记一次「无响应」
                    dead_queries += 1
                    break
                self.metrics.pages += 1

                found = 0
                for link, title, rest in _RE_BLOCK.findall(html):
                    post_url = f"https://tieba.baidu.com{link.split('?')[0]}"
                    if post_url in seen:
                        continue
                    seen.add(post_url)
                    content_match = _RE_CONTENT.search(rest)
                    content = content_match.group(1) if content_match else title
                    author_match = _RE_AUTHOR.search(rest)
                    date_match = _RE_DATE.search(rest)
                    posts.append(self.make_post(
                        title=title,
                        content=content or title,
                        author=unquote(author_match.group(1)) if author_match else None,
                        platform_code=self.code,
                        url=post_url,
                        publish_time=_parse_date(date_match.group(1)) if date_match else None,
                    ))
                    found += 1

                if found == 0:
                    self.warn("贴吧结果解析为空（页面可能改版）", keyword=keyword, page=page + 1)
                    break
                self.metrics.fetched = len(posts)
                logger.info(
                    "贴吧翻页完成",
                    extra={"adapter": self.code, "keyword": keyword, "page": page + 1, "fetched": found},
                )
            if not self.can_continue():
                break
            if dead_queries >= _DEAD_AFTER_QUERIES:
                self.warn(
                    "贴吧连续多个查询词完全无响应，判定站点不可达/被风控，提前结束本轮",
                    deadQueries=dead_queries,
                    blocked=self.blocked_reason or "",
                )
                break

        # v1.23 吧内列表入口（platform_code 仍是 tieba）
        # 搜索入口已判定不可达/被熔断时不再浪费一次请求去撞同一站点
        bar_added = 0
        if self.can_continue() and dead_queries < _DEAD_AFTER_QUERIES:
            bar_added = self._fetch_bar_list(params, posts, seen)
        if bar_added:
            self.metrics.fetched = len(posts)

        logger.info(
            "贴吧抓取完成",
            extra={
                "adapter": self.code,
                "queries": len(queries),
                "fetched": len(posts),
                "metrics": self.metrics.as_dict(),
            },
        )
        return posts

    # ---------------------------------------------------------------- 吧内列表

    def _fetch_bar_list(
        self, params: dict[str, Any] | None, posts: list, seen: set[str]
    ) -> int:
        """吧内主题列表入口（v1.23，与搜索入口共用 platform_code=tieba）。

        搜索入口是「全站按关键词搜」，吧内日常吐槽往往不命中搜索排序；
        这里直接打开「主体词同名吧」的主题列表，把新主题并进同一批结果。

        时间口径：列表页只给「最后回复时间」，用它近似发帖时间（解析失败则留空，
        入库前会按「缺时间丢弃」处理，不会污染趋势），开启详情补全时再由首楼校正。
        """
        if not settings.COLLECT_TIEBA_BAR_ENABLED:
            return 0
        budget = max(0, min(30, int(settings.COLLECT_TIEBA_BAR_ITEMS)))
        if budget <= 0:
            return 0
        bar = self.keyword(params)
        html = self.fetch_html(
            BAR_URL.format(kw=quote(bar)),
            timeout=12,
            attempts=1,
            block_status=_BLOCK_STATUS,
        )
        if html is None:
            return 0
        self.metrics.pages += 1

        added = 0
        for block in _RE_BAR_BLOCK.findall(html):
            if added >= budget:
                break
            link = _RE_BAR_LINK.search(block)
            title = _RE_BAR_TITLE.search(block)
            if link is None or title is None:
                continue
            post_url = f"https://tieba.baidu.com/p/{link.group(1)}"
            if post_url in seen:
                continue
            seen.add(post_url)
            date_match = _RE_BAR_DATE.search(block)
            posts.append(self.make_post(
                title=title.group(1),
                content=title.group(1),
                author=None,
                platform_code=self.code,
                url=post_url,
                publish_time=_parse_date(date_match.group(1)) if date_match else None,
            ))
            added += 1

        if added == 0:
            self.warn("贴吧吧内列表解析为空（吧名不匹配或页面改版）", bar=bar)
        else:
            logger.info(
                "贴吧吧内列表采集完成",
                extra={"adapter": self.code, "bar": bar, "added": added},
            )
        return added

    # ---------------------------------------------------------------- 详情补全

    def enrich_posts(self, posts: list, budget: int) -> int:
        """进帖子页补首楼正文（v1.22，需手动开启）。

        搜索结果的摘要往往只有一句话，主体词在标题、负面词在楼层正文时会被窗口过滤；
        只抓前 budget 条，失败静默跳过。
        """
        filled = 0
        for post in posts:
            if filled >= budget or not self.can_continue():
                break
            if not post.url or len(post.content or "") >= settings.COLLECT_DETAIL_MIN_CHARS:
                continue
            html = self.fetch_html(
                post.url,
                timeout=float(settings.COLLECT_DETAIL_TIMEOUT_SECONDS),
                attempts=1,
            )
            if not html:
                continue
            match = _RE_FLOOR.search(html)
            text = clean_html(match.group(1)) if match else html_to_article_text(html, limit=1000)
            # 首楼短帖也可能是有效爆料，只要不是空/表情占位就收
            if len(text) < 20:
                continue
            post.content = f"{post.title} {text}".strip()[:5000]
            filled += 1
        self.metrics.enriched = filled
        return filled
