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
from app.services.adapters.base import BaseAdapter, clean_html
from app.services.adapters.text_extract import html_to_article_text, strip_embedded_noise

logger = get_logger(__name__)

#: 发现入口：移动端百度（PC 端 site: 搜索实测直接返回「百度安全验证」）
DISCOVER_URL = "https://m.baidu.com/s?word={query}"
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
        if _DATE_FRAGMENT.fullmatch(text):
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
        if _DATE_FRAGMENT.fullmatch(text):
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
        # 凭据只从环境读取，不写日志。
        if settings.BAIDU_COOKIE:
            self.session.headers["Cookie"] = settings.BAIDU_COOKIE

    def fetch(self, params: dict[str, Any] | None = None) -> list:
        if not settings.COLLECT_ZHIHU_ENABLED:
            self.warn("知乎适配器未启用（COLLECT_ZHIHU_ENABLED=false），本轮跳过")
            return []
        if not self.start_run(params):
            return []

        queries = [f"site:zhihu.com {query}" for query in self.limited_queries(params)]
        queries = queries[: max(1, min(6, int(settings.COLLECT_ZHIHU_QUERIES)))]
        self.metrics.queries = len(queries)

        posts: list = []
        seen: set[str] = set()
        no_time = 0
        for query in queries:
            if not self.can_continue():
                break
            html = self.fetch_html(
                DISCOVER_URL.format(query=quote(query)),
                timeout=15,
                attempts=2,
                block_reason=(
                    "百度移动端返回验证页（知乎发现依赖搜索引擎，"
                    "可在 .env 配置 BAIDU_COOKIE 或降低频率后重试）"
                ),
            )
            if html is None:
                break
            self.metrics.pages += 1

            found = 0
            for match in _RE_ZHIHU_LINK.finditer(html):
                question_id = match.group(1)
                url = f"https://www.zhihu.com/question/{question_id}"
                if url in seen:
                    continue
                seen.add(url)
                # 不依赖固定选择器：以链接为锚点切卡片 + 通用文本提取，
                # 百度改版最多降质不会崩。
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
            self.metrics.fetched = len(posts)
            if found == 0:
                self.warn(
                    "知乎发现结果解析为空（搜索引擎可能改版、缺少 BAIDU_COOKIE 或已被风控）",
                    query=query[:60],
                )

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
                "fetched": len(posts),
                "metrics": self.metrics.as_dict(),
            },
        )
        return posts
