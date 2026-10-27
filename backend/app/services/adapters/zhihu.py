"""知乎采集适配器（v1.23）：搜索引擎发现 + 摘要降级。

为什么不做站内直采（实测结论，2026-10-26）：
  - 知乎站内搜索需登录，搜索接口带 `x-zse-96` 签名，复现属规格禁止的「签名破解」；
  - 未登录直接访问 question 页返回 **403**，拿不到回答正文；
  - 因此只做「发现」：用搜索引擎的 `site:zhihu.com` 限定拿问题链接与摘要，
    正文降级为摘要，遇到风控/登录墙不重试、不绕过。

产出特征（写进适配器 note，避免误判为「抓不到」）：
  - 以「问题标题 + 摘要」为主，信息量低于贴吧/黑猫这类有正文的源；
  - 依赖百度移动端搜索（风控较 PC 宽松但仍敏感），故默认停用、cron 低频。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from html import unescape
from typing import Any
from urllib.parse import quote

from app.core.config import settings
from app.core.logging import get_logger
from app.core.timeutil import now
from app.services import cookie_store_service as cookie_store
from app.services.adapters.base import BaseAdapter, clean_html
from app.services.adapters.text_extract import html_to_article_text, strip_embedded_noise

logger = get_logger(__name__)

#: 发现入口（v1.30 多源）：任何单源都只覆盖部分问题，且易被单点风控。
#: m_baidu=百度移动端、pc_baidu=百度PC、sogou=搜狗；三者结果差异明显，合并后覆盖翻倍。
SOURCE_URLS: dict[str, str] = {
    "m_baidu": "https://m.baidu.com/s?word={query}",
    "pc_baidu": "https://www.baidu.com/s?wd={query}",
    "sogou": "https://www.sogou.com/web?query={query}",
}
#: 需要带 BAIDU_COOKIE 的入口（百度系共用一份登录态）
_BAIDU_SOURCES = frozenset({"m_baidu", "pc_baidu"})
#: 兼容旧引用：默认首个入口
DISCOVER_URL = SOURCE_URLS["m_baidu"]
#: 完整浏览器头：搜狗与百度 PC 端对「只有 UA」的请求返回壳页/验证页，补齐即可拿到结果
#: （常规请求头，不属于反爬绕过）
_BROWSER_HEADERS: dict[str, str] = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "sec-ch-ua": '"Chromium";v="126", "Google Chrome";v="126", "Not:A-Brand";v="24"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}
_RE_ZHIHU_LINK = re.compile(r"https://www\.zhihu\.com/question/(\d+)")
_RE_DATE_CN = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_RE_DATE_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_RE_DATE_REL = re.compile(r"(\d+)\s*(天|小时|分钟)前")

#: 结果卡片切片：链接前留 200（卡片头），后取 6000（标题/摘要/时间都在其后）
_CLIP_BACK = 200
_CLIP_FORWARD = 6000
#: 中文行判定：百度移动端是 JS 渲染页，切片里混着内联 CSS 与转义 JSON
_CJK = re.compile(r"[\u4e00-\u9fff]")
#: 明显不是正文的行首（转义 JSON / 脚本片段）
_NOISE_PREFIX = ("{", "}", "[", "]", "var ", "function", "window.", "&quot", "\\u", "\\&quot")
#: 连续中文片段：答案摘要在百度结果里是塞进 data-* 属性的转义 JSON，
#: 反解后表现为「正文 + JSON 结构」的混合行，按中文连续段把它捞回来
_CJK_FRAGMENT = re.compile(r"[\u4e00-\u9fff][\u4e00-\u9fff0-9A-Za-z，。、；：？！“”‘’（）《》…—\s]{7,}")
#: 片段里出现这些符号说明仍是样式/脚本残留，不算正文
_FRAGMENT_NOISE = ("{", "}", ";", "url(", "px", "var(--", "function")
#: 纯日期碎片（如「年09月16日」）：中文 + 数字但没有信息量，交给 publish_time 表达
_DATE_FRAGMENT = re.compile(r"^[年月日号\d\s:：]{0,16}$")
#: 搜索结果页的 UI 文案：会被当成「标题」抽出来（实测出现过「文章」「推荐您搜索」）
_UI_TEXT = frozenset({
    "文章", "回答", "视频", "用户", "话题", "首页", "知乎",
    "推荐您搜索", "相关搜索", "查看更多", "展开", "收起",
})
#: 片段开头粘着的日期（如「年09月16日 白云会计学院…」）：去掉日期，留下正文
_DATE_PREFIX = re.compile(r"^[年月日号\d\s:：]{4,14}(?=[\u4e00-\u9fff])")


def _result_text(html: str, match: re.Match[str]) -> str:
    """以知乎链接为锚点切出结果卡片，净化后返回可读文本行（无内容返回空串）。

    不能直接对「链接前后各截一段」做正文提取：百度移动端是 JS 渲染页，切片起点
    常落在 `<style>` 或转义 JSON 中间，残缺块会被当成正文抓出来——
    v1.29 之前的实测结果就是标题变成 `-height:var(--cos-leading-subtitle-sm)`。
    这里先删掉切片开头的非标签残片，再做 script/style 净化（含残缺块），
    最后只保留含中文且不像 JSON 的行。
    """
    raw = html[max(0, match.start() - _CLIP_BACK): match.end() + _CLIP_FORWARD]
    cut = raw.find("<")
    if cut > 0:
        raw = raw[cut:]
    clean = strip_embedded_noise(raw)
    #: 全量文本（含噪声行）：补捞摘要要在被过滤之前做，否则混合行已被丢掉
    full_text = unescape(html_to_article_text(clean, limit=4000, min_line=1))
    lines: list[str] = []
    for line in full_text.splitlines():
        text = line.strip()
        if not _CJK.search(text) or text.startswith(_NOISE_PREFIX):
            continue
        if text.count("\\") > 3 or "&quot" in text:
            continue
        # 「正文 + 转义 JSON 结构」的混合行不入正文，只从里面捞中文片段
        if '"' in text and ("{" in text or "}" in text or ":" in text):
            continue
        if _DATE_FRAGMENT.fullmatch(text) or text in _UI_TEXT:
            continue
        lines.append(text)

    # 摘要补捞：答案正文在百度结果里是 data-* 属性中的转义 JSON，
    # 上面的行过滤会把它当噪声丢掉，这里按「连续中文段」把它取回来。
    for fragment in _CJK_FRAGMENT.findall(full_text):
        # 片段里可能夹着换行（正则里的 \s 会跨行），先折叠空白再把前缀日期摘掉
        text = _DATE_PREFIX.sub("", re.sub(r"\s+", " ", fragment)).strip()
        # 片段常是标题本身（或其子串）：正文里已有就不用重复一遍
        if len(text) < 8 or any(text in line for line in lines):
            continue
        if any(token in text for token in _FRAGMENT_NOISE):
            continue
        if _DATE_FRAGMENT.fullmatch(text) or text in _UI_TEXT:
            continue
        lines.append(text)
    return "\n".join(lines)


def _extract_date(text: str) -> datetime | None:
    """从结果片段里取发布日期（相对时间按采集时间折算）。"""
    match = _RE_DATE_CN.search(text) or _RE_DATE_ISO.search(text)
    if match:
        try:
            return datetime(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    match = _RE_DATE_REL.search(text)
    if match:
        value = int(match.group(1))
        unit = {"天": 86400, "小时": 3600, "分钟": 60}[match.group(2)]
        return now() - timedelta(seconds=value * unit)
    return None


class ZhihuAdapter(BaseAdapter):
    code = "zhihu"
    name = "知乎"

    def __init__(self) -> None:
        super().__init__()
        # v1.29 实测：不带 Cookie 访问 m.baidu.com 只返回 1.4KB 的空壳页（0 条链接），
        # 带上 .env 的 BAIDU_COOKIE 才能拿到完整结果页（1.8MB / 12 条链接）。
        # 凭据按源附加（见 `_source_headers`），不写日志。
        self.session.headers.update(_BROWSER_HEADERS)

    @staticmethod
    def _sources() -> list[str]:
        """解析配置的发现源；未知值忽略，全为空时回落百度移动端。"""
        raw = [item.strip().lower() for item in (settings.COLLECT_ZHIHU_SOURCES or "").split(",")]
        picked = [item for item in raw if item in SOURCE_URLS]
        return picked or ["m_baidu"]

    @staticmethod
    def _source_headers(source: str) -> dict[str, str]:
        """各入口的额外请求头：百度系带登录态 Cookie，PC 端补 Referer。"""
        headers = dict(_BROWSER_HEADERS)
        if source in _BAIDU_SOURCES:
            cookie = cookie_store.cookie_header("baidu")
            if cookie:
                headers["Cookie"] = cookie
            if source == "pc_baidu":
                headers["Referer"] = "https://www.baidu.com/"
        return headers

    def _collect(self, html: str, posts: list, seen: set[str]) -> tuple[int, int]:
        """从一个结果页里抽出问题条目，返回 (新增条数, 缺发布时间条数)。"""
        found = 0
        no_time = 0
        for match in _RE_ZHIHU_LINK.finditer(html):
            question_id = match.group(1)
            url = f"https://www.zhihu.com/question/{question_id}"
            if url in seen:
                continue
            seen.add(url)
            # 不依赖固定选择器：以链接为锚点切卡片 + 通用文本提取，
            # 搜索引擎改版最多降质不会崩。
            text = _result_text(html, match)
            if not text:
                continue
            lines = text.splitlines()
            title = clean_html(lines[0])[:120] or f"知乎问题 {question_id}"
            content = " ".join(lines)[:1500]
            publish_time = _extract_date(text)
            if publish_time is None:
                # 入库前会按「无发布时间丢弃」过滤（v1.16 口径），这里先计数，
                # 让排障时能区分「没抓到」与「抓到了但没有时间」。
                no_time += 1
            posts.append(self.make_post(
                title=title,
                content=content,
                author=None,
                platform_code=self.code,
                url=url,
                publish_time=publish_time,
            ))
            found += 1
        return found, no_time

    def fetch(self, params: dict[str, Any] | None = None) -> list:
        if not settings.COLLECT_ZHIHU_ENABLED:
            self.warn("知乎适配器未启用（COLLECT_ZHIHU_ENABLED=false），本轮跳过")
            return []
        if not self.start_run(params):
            return []

        queries = self.limited_queries(params)[: max(1, min(6, int(settings.COLLECT_ZHIHU_QUERIES)))]
        sources = self._sources()
        self.metrics.queries = len(queries) * len(sources)

        posts: list = []
        seen: set[str] = set()
        no_time = 0
        #: 本轮已失效的入口（被风控/不可达）：不再为它发请求，但不影响其它入口
        dead: set[str] = set()
        per_source: dict[str, int] = dict.fromkeys(sources, 0)

        for query in queries:
            for source in sources:
                if source in dead or not self.can_continue():
                    continue
                html = self.fetch_html(
                    SOURCE_URLS[source].format(
                        query=quote(f"site:zhihu.com {query}")
                    ),
                    timeout=15,
                    attempts=1,
                    headers=self._source_headers(source),
                    # 多入口：单源被风控只跳过该源，不熔断整轮
                    trip_on_block=False,
                    block_reason=(
                        f"{source} 返回验证页（知乎发现依赖搜索引擎，"
                        "可在 .env 配置 BAIDU_COOKIE 或降低频率后重试）"
                    ),
                )
                if html is None:
                    dead.add(source)
                    continue
                self.metrics.pages += 1
                found, extra_no_time = self._collect(html, posts, seen)
                no_time += extra_no_time
                per_source[source] += found
                self.metrics.fetched = len(posts)
                if found == 0:
                    self.warn(
                        "该入口的知乎发现结果解析为空（可能改版或被风控）",
                        source=source,
                        query=query[:60],
                    )
            if not self.can_continue():
                break

        if no_time:
            self.warn(
                "知乎发现结果缺少发布时间，入库前会被丢弃（摘要降级不提供时间）",
                noTime=no_time,
                fetched=len(posts),
            )

        logger.info(
            "知乎抓取完成",
            extra={
                "adapter": self.code,
                "queries": len(queries),
                "sources": sources,
                "perSource": per_source,
                "fetched": len(posts),
                "metrics": self.metrics.as_dict(),
            },
        )
        return posts
