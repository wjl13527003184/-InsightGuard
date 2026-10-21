"""微信搜索结果页 / 文章详情页解析（纯函数，可离线单测）。

页面结构会随平台改版变化，因此：
  - 每个字段保留多条匹配路径，且**解析失败返回空值而非抛异常**，
    由上层决定降级（摘要兜底 / 丢弃该条），不打断整批采集；
  - 所有函数无网络、无数据库依赖，单测直接用 HTML 片段；
  - 时间统一转成 naive 北京时间（与 `timeutil.now()` 同源，避免时区偏移）。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from html import unescape
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from app.services.adapters.base import clean_html
from app.services.adapters.wechat.provider_base import (
    CONTENT_ACCOUNT,
    CONTENT_ARTICLE,
    SearchItem,
)

#: 北京时间（项目统一口径，见 specs「时区：Asia/Shanghai」）
_BJT = timezone(timedelta(hours=8))

_TAG_RE = re.compile(r"<[^>]+>")
_BLOCK_TAG_RE = re.compile(r"<(?:br|/p|/div|/section|/li|/h[1-6])\b[^>]*>", re.I)

# ---------------------------------------------------------------- 搜索页
#: 搜狗微信搜索结果条目：<li id="sogou_vr_11002601_box_0">
_ITEM_RE = re.compile(r'<li[^>]*id="sogou_vr_\d+_box_\d+"[^>]*>(.*?)</li>', re.S)
#: 结构改版兜底（class 命中的条目容器）
_ITEM_FALLBACK_RE = re.compile(
    r'<li[^>]*class="[^"]*(?:news-box|wx-rb)[^"]*"[^>]*>(.*?)</li>', re.S
)
_TITLE_BLOCK_RE = re.compile(r"<h3[^>]*>(.*?)</h3>", re.S)
_LINK_RE = re.compile(r'<a[^>]*href="([^"]*)"[^>]*>(.*?)</a>', re.S)
_SUMMARY_RE = re.compile(
    r'<p[^>]*class="[^"]*(?:txt-info|summary)[^"]*"[^>]*>(.*?)</p>', re.S
)
_ACCOUNT_LINK_RE = re.compile(r'<a[^>]*class="[^"]*account[^"]*"[^>]*>(.*?)</a>', re.S)
#: 实测条目结构：来源公众号名在 `<span class="all-time-y2">`（不是 <a class="account">）
_SOURCE_RE = re.compile(
    r'<span[^>]*class="[^"]*(?:all-time-y2|account)[^"]*"[^>]*>(.*?)</span>', re.S
)
_ALIAS_RE = re.compile(r'<p[^>]*class="[^"]*tit[^"]*"[^>]*>(.*?)</p>', re.S)
_DESC_RE = re.compile(r"<dd[^>]*>(.*?)</dd>", re.S)
_EPOCH_CALL_RE = re.compile(r"timeConvert\(\s*['\"]?(\d{9,13})['\"]?\s*\)")
_S2_RE = re.compile(r'<span[^>]*class="[^"]*\bs2\b[^"]*"[^>]*>(.*?)</span>', re.S)

# ---------------------------------------------------------------- 详情页
_DETAIL_TITLE_RE = re.compile(r'<h1[^>]*id="activity-name"[^>]*>(.*?)</h1>', re.S)
_DETAIL_TITLE_ALT_RE = re.compile(
    r'<h1[^>]*class="[^"]*rich_media_title[^"]*"[^>]*>(.*?)</h1>', re.S
)
_DETAIL_AUTHOR_RE = re.compile(r'<a[^>]*id="js_name"[^>]*>(.*?)</a>', re.S)
_DETAIL_AUTHOR_ALT_RE = re.compile(
    r'<strong[^>]*class="[^"]*profile_nickname[^"]*"[^>]*>(.*?)</strong>', re.S
)
_DIV_OPEN_RE = re.compile(r"<div\b[^>]*>", re.I)
_DIV_TAG_RE = re.compile(r"<(/?)div\b[^>]*>", re.I)
_METRIC_VARS = {
    "readCount": ("read_num",),
    "likeCount": ("like_num",),
    "watchCount": ("old_like_num", "watch_num"),
}

#: mp.weixin.qq.com 文章链接只保留身份参数，其余是渠道追踪参数
_KEEP_QUERY = ("__biz", "mid", "idx", "sn")
_SHORT_PATH_RE = re.compile(r"/s/([A-Za-z0-9_\-]{5,})")


# ---------------------------------------------------------------- URL 归一


def normalize_article_url(url: str | None) -> str:
    """归一文章链接：去追踪参数、补协议、统一域名。

    同一篇文章会被分享出带 `chksm / scene / srcid / key / pass_ticket` 等多种链接，
    不归一会导致「同文多次入库」（`dedup_hash` 不含 URL，正文截断差异会绕过幂等）。
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    if raw.startswith("//"):
        raw = "https:" + raw
    elif raw.startswith("/"):
        # 搜索结果里的站内相对链接（搜狗跳转链）
        raw = "https://weixin.sogou.com" + raw

    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    if host.endswith("weixin.sogou.com") and parsed.path.startswith("/link"):
        # 搜狗跳转链只保留文章 token（url 参数），丢掉 type/query/token 等冗余参数：
        # 这些参数会把链接撑到 500+ 字符，逼近 yuqing_post.url 的 512 上限
        token = (parse_qs(parsed.query).get("url") or [""])[0]
        if token:
            return f"https://weixin.sogou.com/link?url={token}"
    if host.endswith("mp.weixin.qq.com"):
        params = parse_qs(parsed.query)
        kept = [(key, params[key][0]) for key in _KEEP_QUERY if params.get(key)]
        query = urlencode(kept)
        path = parsed.path or "/"
        base = f"https://mp.weixin.qq.com{path}"
        return f"{base}?{query}" if query else base
    return urlunparse(((parsed.scheme or "https"), parsed.netloc, parsed.path, "", parsed.query, ""))


def article_key(url: str | None) -> str:
    """文章稳定标识：`biz:mid:idx` 优先，短链用 `s:<id>` 兜底。"""
    parsed = urlparse(url or "")
    params = parse_qs(parsed.query)
    biz = (params.get("__biz") or [""])[0]
    mid = (params.get("mid") or [""])[0]
    idx = (params.get("idx") or ["1"])[0]
    if biz and mid:
        return f"{biz}:{mid}:{idx}"
    match = _SHORT_PATH_RE.search(parsed.path or "")
    if match:
        return f"s:{match.group(1)}"
    return (url or "").strip()


def biz_from_url(url: str | None) -> str:
    return (parse_qs(urlparse(url or "").query).get("__biz") or [""])[0]


# ---------------------------------------------------------------- 时间与计数


def _from_epoch(value: int) -> datetime:
    seconds = value / 1000 if value > 10**12 else value
    return datetime.fromtimestamp(seconds, tz=_BJT).replace(tzinfo=None)


def parse_publish_time(value: str | None, *, base: datetime | None = None) -> datetime | None:
    """解析微信/搜狗页面上的发布时间。

    覆盖：秒/毫秒时间戳、`timeConvert('169...')` 包装、`YYYY-MM-DD [HH:MM[:SS]]`、
    `YYYY年MM月DD日`、`MM月DD日`、`MM-DD`、`今天/昨天 HH:MM`、`x秒|分钟|小时|天前`、
    `刚刚`。无法识别返回 None——入库侧会丢弃无发布时间的结果（宁缺勿错）。
    """
    from app.core.timeutil import now as _now

    raw = clean_html(value)
    if not raw:
        return None

    wrapped = _EPOCH_CALL_RE.search(raw)
    if wrapped:
        return _from_epoch(int(wrapped.group(1)))
    if raw.isdigit() and 9 <= len(raw) <= 13:
        try:
            return _from_epoch(int(raw))
        except (ValueError, OSError, OverflowError):
            return None

    base = base or _now()
    if raw in {"刚刚", "现在"}:
        return base

    match = re.fullmatch(r"(\d+)\s*(秒|分钟|小时|天)前", raw)
    if match:
        units = {"秒": 1, "分钟": 60, "小时": 3600, "天": 86400}
        return base - timedelta(seconds=int(match.group(1)) * units[match.group(2)])

    match = re.fullmatch(r"(今天|昨天)\s*(\d{1,2}):(\d{2})", raw)
    if match:
        day = base.date() if match.group(1) == "今天" else base.date() - timedelta(days=1)
        return datetime(day.year, day.month, day.day, int(match.group(2)), int(match.group(3)))

    match = re.fullmatch(
        r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?",
        raw,
    )
    if match:
        try:
            return datetime(
                int(match.group(1)), int(match.group(2)), int(match.group(3)),
                int(match.group(4) or 0), int(match.group(5) or 0), int(match.group(6) or 0),
            )
        except ValueError:
            return None

    match = re.fullmatch(r"(\d{1,2})月(\d{1,2})日(?:\s*(\d{1,2}):(\d{2}))?", raw)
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

    return None


def parse_count(value: Any) -> int:
    """把「1.2万」「10万+」「3,024」转为整数，无法识别返回 0。"""
    text = clean_html(str(value or ""))
    match = re.search(r"([\d.,]+)\s*(万|w|W)?", text)
    if not match:
        return 0
    try:
        number = float(match.group(1).replace(",", ""))
    except ValueError:
        return 0
    if match.group(2):
        number *= 10000
    return max(0, int(number))


def html_to_text(fragment: str | None) -> str:
    """正文 HTML → 纯文本：保留段落换行，解码实体，压缩行内空白。"""
    value = _BLOCK_TAG_RE.sub("\n", fragment or "")
    value = _TAG_RE.sub("", value)
    value = unescape(value)
    lines = [re.sub(r"[ \t\u3000]+", " ", line).strip() for line in value.splitlines()]
    return "\n".join(line for line in lines if line)


# ---------------------------------------------------------------- 搜索页解析


def _first_text(pattern: re.Pattern[str], fragment: str) -> str:
    match = pattern.search(fragment or "")
    # 页面里的 &amp; / &#39; 等实体先解码，否则标题会带着实体落库
    return clean_html(unescape(match.group(1))) if match else ""


def _first_link(fragment: str) -> tuple[str, str]:
    match = _LINK_RE.search(fragment or "")
    if not match:
        return "", ""
    return unescape(match.group(1)).strip(), clean_html(unescape(match.group(2)))


def _block_time_text(block: str) -> str:
    """结果条目里的时间文本：优先 `timeConvert('169...')`，其次 `<span class="s2">`。"""
    wrapped = _EPOCH_CALL_RE.search(block or "")
    if wrapped:
        return wrapped.group(1)
    return _first_text(_S2_RE, block) or _first_text(_EPOCH_CALL_RE, block)


def _parse_article_block(block: str, *, base: datetime | None) -> SearchItem | None:
    title_block = _TITLE_BLOCK_RE.search(block or "")
    if not title_block:
        return None
    href, title = _first_link(title_block.group(1))
    url = normalize_article_url(href)
    if not title or not url:
        return None

    summary = _first_text(_SUMMARY_RE, block)
    # 实测（2026-10-21）：公众号名在 `span.all-time-y2`；旧结构才是 `a.account`
    account = _first_text(_SOURCE_RE, block) or _first_text(_ACCOUNT_LINK_RE, block)
    biz = biz_from_url(url)
    extra: dict[str, Any] = {}
    if summary:
        extra["summary"] = summary

    return SearchItem(
        content_type=CONTENT_ARTICLE,
        raw_id=article_key(url),
        title=title,
        summary=summary,
        author=account or None,
        author_id=biz or None,
        url=url,
        publish_time=parse_publish_time(_block_time_text(block), base=base),
        metrics={},
        extra=extra,
    )


def _parse_account_block(block: str, *_: Any, base: datetime | None = None) -> SearchItem | None:
    title_block = _TITLE_BLOCK_RE.search(block or "")
    if not title_block:
        return None
    href, name = _first_link(title_block.group(1))
    if not name:
        return None

    alias_text = _first_text(_ALIAS_RE, block)
    alias = re.sub(r"^(?:微信号|微信ID)\s*[:：]\s*", "", alias_text).strip()
    description = _first_text(_DESC_RE, block)
    url = normalize_article_url(href)
    biz = biz_from_url(url)

    return SearchItem(
        content_type=CONTENT_ACCOUNT,
        raw_id=biz or f"name:{name}",
        title=name,
        summary=description,
        author=name,
        author_id=biz or None,
        url=url,
        publish_time=parse_publish_time(_block_time_text(block), base=base),
        metrics={},
        extra={
            "biz": biz,
            "alias": alias,
            "description": description,
        },
    )


def parse_search_page(
    html: str | None,
    content_type: str = CONTENT_ARTICLE,
    *,
    keyword: str | None = None,
    base: datetime | None = None,
) -> list[SearchItem]:
    """解析搜索结果页，返回去重后的条目列表（同一 URL 只保留第一条）。"""
    text = html or ""
    blocks = [m.group(1) for m in _ITEM_RE.finditer(text)]
    if not blocks:
        blocks = [m.group(1) for m in _ITEM_FALLBACK_RE.finditer(text)]

    items: list[SearchItem] = []
    seen: set[str] = set()
    for block in blocks:
        if content_type == CONTENT_ACCOUNT:
            item = _parse_account_block(block, base=base)
        else:
            item = _parse_article_block(block, base=base)
        if item is None:
            continue
        key = item.raw_id or item.url
        if not key or key in seen:
            continue
        seen.add(key)
        if keyword:
            item.extra.setdefault("keyword", keyword)
        items.append(item)
    return items


# ---------------------------------------------------------------- 详情页解析


def _meta_content(html: str, key: str) -> str:
    escaped = re.escape(key)
    patterns = (
        rf'<meta[^>]*property="{escaped}"[^>]*content="([^"]*)"',
        rf'<meta[^>]*content="([^"]*)"[^>]*property="{escaped}"',
        rf'<meta[^>]*name="{escaped}"[^>]*content="([^"]*)"',
    )
    for pattern in patterns:
        match = re.search(pattern, html or "", re.I | re.S)
        if match:
            return clean_html(match.group(1))
    return ""


def _extract_div(html: str, element_id: str) -> str:
    """按 div 层级提取指定 id 的完整元素内部 HTML（正文里嵌套 div 很常见）。"""
    opener = re.search(rf'<div[^>]*id="{re.escape(element_id)}"[^>]*>', html or "", re.I)
    if not opener:
        return ""
    depth = 0
    for tag in _DIV_TAG_RE.finditer(html, opener.start()):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            return html[opener.end():tag.start()]
    return html[opener.end():]


def _var_value(html: str, name: str) -> str:
    match = re.search(rf'var\s+{name}\s*=\s*["\']([^"\']*)["\']', html or "")
    return match.group(1).strip() if match else ""


def _detail_publish_text(html: str) -> str:
    for pattern in (
        r'var\s+ct\s*=\s*["\'](\d{9,13})["\']',
        r'var\s+createTime\s*=\s*["\']([^"\']+)["\']',
        r'<em[^>]*id="publish_time"[^>]*>(.*?)</em>',
    ):
        match = re.search(pattern, html or "", re.S)
        if match:
            return match.group(1)
    return ""


def parse_article_detail(
    html: str | None,
    *,
    url: str = "",
    base: datetime | None = None,
) -> dict[str, Any]:
    """解析公众号文章详情页，返回字段字典（缺失项为空串 / 空 dict）。

    注意：阅读量、在看数只在部分页面可见，**缺失时不写 0**，保持 `metrics` 为空，
    避免下游把「数据不可见」当成「真实零互动」。
    """
    text = html or ""
    content_html = _extract_div(text, "js_content")
    content = html_to_text(content_html)

    metrics: dict[str, int] = {}
    for name, variables in _METRIC_VARS.items():
        for variable in variables:
            raw = _var_value(text, variable)
            if raw:
                metrics[name] = parse_count(raw)
                break

    biz = _var_value(text, "biz") or _var_value(text, "__biz") or biz_from_url(url)
    cover = _meta_content(text, "og:image") or _meta_content(text, "twitter:image")
    description = _meta_content(text, "og:description") or _meta_content(text, "description")

    return {
        "title": (
            _first_text(_DETAIL_TITLE_RE, text)
            or _first_text(_DETAIL_TITLE_ALT_RE, text)
            or _meta_content(text, "og:title")
        ),
        "author": (
            _first_text(_DETAIL_AUTHOR_RE, text)
            or _first_text(_DETAIL_AUTHOR_ALT_RE, text)
            or _meta_content(text, "og:article:author")
        ),
        "content": content,
        "summary": description,
        "cover": cover,
        "biz": biz,
        "mid": _var_value(text, "mid"),
        "idx": _var_value(text, "idx"),
        "publish_time": parse_publish_time(_detail_publish_text(text), base=base),
        "metrics": metrics,
    }
