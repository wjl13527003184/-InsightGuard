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
from typing import Any
from urllib.parse import quote

from app.core.config import settings
from app.core.logging import get_logger
from app.core.timeutil import now
from app.services.adapters.base import BaseAdapter, clean_html
from app.services.adapters.text_extract import html_to_article_text

logger = get_logger(__name__)

#: 发现入口：移动端百度（PC 端 site: 搜索实测直接返回「百度安全验证」）
DISCOVER_URL = "https://m.baidu.com/s?word={query}"
_RE_ZHIHU_LINK = re.compile(r"https://www\.zhihu\.com/question/(\d+)")
_RE_DATE_CN = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_RE_DATE_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_RE_DATE_REL = re.compile(r"(\d+)\s*(天|小时|分钟)前")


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
                # 结果块结构随百度改版频繁变化：不依赖固定选择器，
                # 只取链接前后的一段 HTML 做通用文本提取，改版最多降质不会崩。
                snippet = html[max(0, match.start() - 1500): match.end() + 500]
                lines = [
                    line for line in html_to_article_text(
                        snippet, limit=1500, min_line=8
                    ).splitlines() if line
                ]
                if not lines:
                    continue
                title = clean_html(lines[0])[:120] or f"知乎问题 {question_id}"
                content = " ".join(lines)[:1500]
                posts.append(self.make_post(
                    title=title,
                    content=content,
                    author=None,
                    platform_code=self.code,
                    url=url,
                    publish_time=_extract_date(snippet),
                ))
                found += 1
            self.metrics.fetched = len(posts)
            if found == 0:
                self.warn("知乎发现结果解析为空（搜索引擎可能改版或被风控）", query=query[:60])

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
