"""微博公开搜索适配器（FR-006 v1.12 增量）。

入口：GET https://s.weibo.com/weibo?q={keyword}&Refer=g&page=N （登录态网页版搜索结果）

为什么不用 m.weibo.cn 容器接口：实测带登录 Cookie 请求
`/api/container/getIndex?containerid=100103type=1&q=...` 返回 `{"ok":-100}` 空 cards，
而同 Cookie 下网页版搜索结果页正常（首页 25 个 feed_list_item 卡片），故以网页版为准。

合规与稳定性约束：
  - 只抓「登录后公开可见的搜索结果」，不破解签名、不识别验证码、不使用代理池；
  - 登录态 Cookie 从 backend/.env 的 WEIBO_COOKIE 读取，只进请求头，不进日志与接口响应；
  - 单轮查询数受 COLLECT_MAX_QUERIES 封顶（默认 4），间隔 WEIBO_REQUEST_INTERVAL_SECONDS（默认 5s）；
  - 任一请求失败只告警并返回已抓到的部分；Cookie 失效时置 cookie_expired，由调度层标记 failed。
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from html import unescape
from typing import Any

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import mask_text
from app.services import cookie_store_service as cookie_store
from app.services.adapters.base import BaseAdapter, clean_html

logger = get_logger(__name__)

SEARCH_URL = "https://s.weibo.com/weibo"
DETAIL_URL = "https://m.weibo.cn/detail/{mid}"
PC_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

#: 单条微博卡片（action-type=feed_list_item），mid 为微博数字主键
CARD_RE = re.compile(
    r'<div class="card-wrap"[^>]*action-type="feed_list_item"[^>]*>(.*?)'
    r'(?=<div class="card-wrap"|<div class="m-page">|\Z)',
    re.S,
)
MID_RE = re.compile(r'\bmid="(\d+)"')
AUTHOR_RE = re.compile(r'<a[^>]*class="name"[^>]*>(.*?)</a>', re.S)
AUTHOR_ATTR_RE = re.compile(r'<a[^>]*class="name"[^>]*nick-name="([^"]+)"')
CONTENT_FULL_RE = re.compile(r'<p[^>]*node-type="feed_list_content_full"[^>]*>(.*?)</p>', re.S)
CONTENT_RE = re.compile(r'<p[^>]*node-type="feed_list_content"[^>]*>(.*?)</p>', re.S)
TIME_RE = re.compile(r'click:wb_time"[^>]*>\s*([^<]+?)\s*</a>')
# 互动数在 <a> 的文本节点里（内层 span/i 是图标），必须只取标签内文本，
# 否则会把 suda-data 中的 seqid/mid 等长数字误当计数。
FORWARD_RE = re.compile(r'action-type="feed_list_forward"[^>]*>(.*?)</a>', re.S)
COMMENT_RE = re.compile(r'action-type="feed_list_comment"[^>]*>(.*?)</a>', re.S)
LIKE_RE = re.compile(r'class="woo-like-count"[^>]*>\s*([^<]+?)\s*</span>')
# 正文尾部残留的站内标记（clean_html 去掉 <a> 后留下的纯文本）
# 微博把「展开/收起」做成 <a>展开<i>c</i></a>，去标签后会残留尾字母（展开c / 收起d）
_TAIL_NOISE_RE = re.compile(r"(O网页链接|网页链接|展开|收起)[a-z]?\s*$")
_RELATIVE_UNITS = {"秒": 1, "分钟": 60, "小时": 3600, "天": 86400}
_COUNT_RE = re.compile(r"([\d.]+)\s*(万)?")
# 微博自定义 emoji 用私有区码点承载，解码后是不可读字符，直接剔除
_PUA_RE = re.compile(r"[\ue000-\uf8ff]")


def clean_weibo_text(text: str | None) -> str:
    """清洗微博正文：解码 HTML 实体、去标签与私有区 emoji，再清尾部残留标记。"""
    value = clean_html(unescape(text or ""))
    value = _PUA_RE.sub("", value)
    previous = None
    while value and value != previous:
        previous = value
        value = _TAIL_NOISE_RE.sub("", value).strip()
    return value


def parse_weibo_time(text: str | None, *, base: datetime | None = None) -> datetime | None:
    """解析微博发布时间（纯函数，便于离线单测）。

    覆盖：刚刚 / x秒前 / x分钟前 / x小时前 / x天前 / 今天 HH:MM / 昨天 HH:MM /
    MM月DD日[ HH:MM] / MM-DD / YYYY-MM-DD[ HH:MM[:SS]] / 英文绝对格式；
    无法识别返回 None，入库侧由 `post.publish_time or now()` 兜底。
    """
    from app.core.timeutil import now as _now

    raw = clean_html(text)
    if not raw:
        return None
    base = base or _now()

    if raw in {"刚刚", "现在"}:
        return base

    match = re.fullmatch(r"(\d+)\s*(秒|分钟|小时|天)前", raw)
    if match:
        return base - timedelta(seconds=int(match.group(1)) * _RELATIVE_UNITS[match.group(2)])

    match = re.fullmatch(r"(今天|昨天)\s*(\d{1,2}):(\d{2})", raw)
    if match:
        day = base.date() if match.group(1) == "今天" else base.date() - timedelta(days=1)
        return datetime(day.year, day.month, day.day, int(match.group(2)), int(match.group(3)))

    # 搜索结果页最常见：09月06日 15:14（当年，跨年自动回退一年）
    match = re.fullmatch(r"(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}):(\d{2}))?", raw)
    if match:
        candidate = datetime(
            base.year, int(match.group(1)), int(match.group(2)),
            int(match.group(3) or 0), int(match.group(4) or 0),
        )
        return candidate - timedelta(days=365) if candidate > base + timedelta(days=1) else candidate

    match = re.fullmatch(r"(\d{1,2})-(\d{1,2})", raw)
    if match:
        candidate = datetime(base.year, int(match.group(1)), int(match.group(2)))
        return candidate - timedelta(days=365) if candidate > base + timedelta(days=1) else candidate

    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?", raw)
    if match:
        return datetime(
            int(match.group(1)), int(match.group(2)), int(match.group(3)),
            int(match.group(4) or 0), int(match.group(5) or 0), int(match.group(6) or 0),
        )

    # 一年以上的旧帖会显示完整中文日期：2022年09月23日 00:25
    match = re.fullmatch(
        r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?", raw
    )
    if match:
        return datetime(
            int(match.group(1)), int(match.group(2)), int(match.group(3)),
            int(match.group(4) or 0), int(match.group(5) or 0), int(match.group(6) or 0),
        )

    try:
        parsed = datetime.strptime(raw, "%a %b %d %H:%M:%S %z %Y")
    except ValueError:
        return None
    return parsed.replace(tzinfo=None)


def to_count(text: str | None) -> int:
    """把「3」「1.2万」等互动数文本转为整数（无法识别返回 0）。"""
    match = _COUNT_RE.search(clean_html(text))
    if not match:
        return 0
    value = float(match.group(1))
    if match.group(2) == "万":
        value *= 10000
    return max(0, int(value))


def parse_card(body: str) -> dict[str, Any] | None:
    """把单张卡片 HTML 归一为字段字典（纯函数，便于离线单测）。"""
    mid_match = MID_RE.search(body)
    if not mid_match:
        return None

    content_html = None
    for pattern in (CONTENT_FULL_RE, CONTENT_RE):
        match = pattern.search(body)
        if match:
            content_html = match.group(1)
            break
    if not content_html:
        return None
    content = mask_text(clean_weibo_text(content_html))
    if not content:
        return None

    author_match = AUTHOR_RE.search(body)
    author = clean_html(author_match.group(1)) if author_match else ""
    if not author:
        attr_match = AUTHOR_ATTR_RE.search(body)
        author = clean_html(attr_match.group(1)) if attr_match else ""

    time_match = TIME_RE.search(body)
    forward_match = FORWARD_RE.search(body)
    comment_match = COMMENT_RE.search(body)
    like_match = LIKE_RE.search(body)

    return {
        "mid": mid_match.group(1),
        "title": content[:60],
        "content": content,
        "author": author or None,
        "url": DETAIL_URL.format(mid=mid_match.group(1)),
        "publish_time": parse_weibo_time(time_match.group(1)) if time_match else None,
        "likes": to_count(like_match.group(1)) if like_match else 0,
        "comments": to_count(comment_match.group(1)) if comment_match else 0,
        "shares": to_count(forward_match.group(1)) if forward_match else 0,
    }


def parse_search_page(html: str) -> list[dict[str, Any]]:
    """解析搜索结果页，返回卡片字段字典列表（纯函数）。"""
    cards: list[dict[str, Any]] = []
    for match in CARD_RE.finditer(html or ""):
        card = parse_card(match.group(0))
        if card:
            cards.append(card)
    return cards


class WeiboAdapter(BaseAdapter):
    code = "weibo"
    name = "微博"

    def __init__(self) -> None:
        super().__init__()
        #: 本次采集是否因 Cookie 失效而中断（供 collect_service 回写 last_status=failed）
        self.cookie_expired = False
        self.session.headers.update({
            "User-Agent": PC_UA,
            "Referer": "https://weibo.com/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })
        # v1.32：Cookie 以可视化 Cookie 库为准，库里没有才回落 .env
        cookie = cookie_store.cookie_header("weibo")
        if cookie:
            self.session.headers["Cookie"] = cookie

    # ---------------------------------------------------------------- 抓取

    def fetch(self, params: dict[str, Any] | None = None) -> list:
        if not self.start_run(params):
            return []
        self.cookie_expired = False
        if not cookie_store.cookie_header("weibo"):
            self.warn(
                "未配置微博 Cookie，跳过采集"
                "（在「采集管理 → Cookie 管理」或 backend/.env 配置登录后的完整 Cookie 后重试）"
            )
            return []

        pages = self.max_pages(params)
        queries = self._queries(params)
        self.metrics.queries = len(queries)
        posts: list = []
        seen: set[str] = set()
        skipped_old = 0
        skipped_no_time = 0

        for keyword in queries:
            if self.cookie_expired or not self.can_continue():
                break
            for page in range(1, pages + 1):
                if not self.can_continue():
                    break
                html = self._get_html(keyword, page)
                if html is None:
                    break
                cards = parse_search_page(html)
                if not cards:
                    self.warn(
                        "微博搜索结果为空（关键词无匹配或页面结构变化）",
                        keyword=keyword, page=page,
                    )
                    break
                added = 0
                for card in cards:
                    if card["url"] in seen:
                        continue
                    seen.add(card["url"])
                    # 发布时间解析失败时直接跳过：入库层会用采集时间兜底，
                    # 会让详情页「发布时间」等于「入库时间」，趋势与预警口径也被污染。
                    if card["publish_time"] is None:
                        skipped_no_time += 1
                        continue
                    if self._is_stale(card["publish_time"]):
                        skipped_old += 1
                        continue
                    posts.append(self._to_post(card))
                    added += 1
                self.metrics.pages += 1
                self.metrics.fetched = len(posts)
                logger.info(
                    "微博翻页完成",
                    extra={
                        "adapter": self.code, "keyword": keyword,
                        "page": page, "fetched": added,
                    },
                )

        if skipped_no_time:
            self.warn(
                "部分微博卡片的发布时间无法解析，已跳过（不入库）；"
                "若数量持续增长说明页面结构变化，需要补充时间格式",
                skipped=skipped_no_time,
            )
        logger.info(
            "微博抓取完成",
            extra={
                "adapter": self.code,
                "queries": len(queries),
                "fetched": len(posts),
                "skippedOld": skipped_old,
                "skippedNoTime": skipped_no_time,
                "cookieExpired": self.cookie_expired,
            },
        )
        return posts

    def _queries(self, params: dict[str, Any] | None) -> list[str]:
        """搜索词列表：v1.23 起把「#主体词#」话题搜索排在最前。

        话题入口与搜索入口同源（同一个 s.weibo.com 页面结构、同一份 Cookie），
        因此 platform_code 不变，只在查询语法上多一种「话题」形态。
        """
        queries = self.limited_queries(params)
        if not settings.COLLECT_WEIBO_TOPIC_ENABLED:
            return queries
        topic = f"#{self.keyword(params)}#"
        if topic not in queries:
            queries = [topic] + queries
        return queries[: self.max_queries(params)]

    def request_interval(self) -> float:
        """微博登录态搜索对频率更敏感，间隔单独放宽。"""
        return max(
            float(settings.COLLECT_REQUEST_INTERVAL_SECONDS),
            float(settings.WEIBO_REQUEST_INTERVAL_SECONDS),
        )

    # ---------------------------------------------------------------- 内部

    def _get_html(self, keyword: str, page: int) -> str | None:
        """请求一页搜索结果；失败返回 None（不抛异常，避免拖垮采集链路）。"""
        request_params = {"q": keyword, "Refer": "g", "page": page}
        resp = self._request(
            "GET",
            SEARCH_URL,
            params=request_params,
            timeout=20,
            allow_redirects=False,
        )
        if resp is None:
            return None

        if resp.status_code in {301, 302, 303, 307, 308}:
            location = str(resp.headers.get("Location") or "")
            if "passport" in location or "login" in location:
                self._mark_expired("微博 Cookie 已失效（请求被重定向到登录页）")
                self.mark_blocked("微博登录态失效，需更新 WEIBO_COOKIE", page=page)
            else:
                self.warn(
                    "微博搜索被重定向", keyword=keyword, page=page, location=location[:120]
                )
            return None
        if resp.status_code == 432:
            self._mark_expired("微博返回 432（未登录或 Cookie 失效）")
            self.mark_blocked("微博返回 432（登录态失效）", page=page)
            return None
        if resp.status_code != 200:
            self.warn(
                "微博搜索返回异常状态码", keyword=keyword, page=page, status=resp.status_code
            )
            return None

        # 页面常缺 charset 声明，requests 会误判为 ISO-8859-1 导致中文乱码与匹配失效
        resp.encoding = "utf-8"
        html = resp.text or ""
        if "card-wrap" in html:
            return html
        # 无结果卡片：区分「未登录跳转」与「关键词真的没结果」
        if "passport.weibo.com" in html or "登录/注册" in html or "请先登录" in html:
            self._mark_expired("微博搜索结果页回落为登录页（Cookie 失效）")
            self.mark_blocked("微博登录态失效（页面回落为登录页）", page=page)
            return None
        if "验证码" in html or "访问过于频繁" in html:
            self.mark_blocked("微博触发风控（验证码 / 访问过于频繁）", page=page)
            return None
        return html

    def _mark_expired(self, reason: str) -> None:
        self.cookie_expired = True
        self.warn(reason + "，请在 backend/.env 更新 WEIBO_COOKIE")

    @staticmethod
    def _is_stale(publish_time: datetime | None) -> bool:
        """按 WEIBO_MAX_AGE_DAYS 过滤旧帖（时间未知时保留，交由入库侧兜底）。"""
        from app.core.timeutil import now as _now

        limit = int(settings.WEIBO_MAX_AGE_DAYS)
        if publish_time is None or limit <= 0:
            return False
        return (_now() - publish_time).days > limit

    def _to_post(self, card: dict[str, Any]):
        return self.make_post(
            title=card["title"],
            content=card["content"],
            author=card["author"],
            platform_code=self.code,
            url=card["url"],
            publish_time=card["publish_time"],
            likes=card["likes"],
            comments=card["comments"],
            shares=card["shares"],
        )
