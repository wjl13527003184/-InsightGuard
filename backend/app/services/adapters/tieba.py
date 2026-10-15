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

from app.core.logging import get_logger
from app.services.adapters.base import BaseAdapter, clean_html

logger = get_logger(__name__)

SEARCH_URL = "https://tieba.baidu.com/f/search/res?ie=utf-8&qw={kw}&pn={pn}"
_TIEBA_TIME_FMT = "%Y-%m-%d %H:%M"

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


def _parse_date(text: str) -> datetime | None:
    text = clean_html(text)
    for fmt in (_TIEBA_TIME_FMT, "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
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

    def fetch(self, params: dict[str, Any] | None = None) -> list:
        pages = self.max_pages(params)
        posts: list = []
        seen: set[str] = set()

        for keyword in self.probe_queries(params):
            for page in range(pages):
                url = SEARCH_URL.format(kw=quote(keyword), pn=page * 20)
                try:
                    resp = self.session.get(url, timeout=10)
                    resp.raise_for_status()
                except Exception as exc:  # noqa: BLE001
                    self.warn("贴吧搜索请求失败", keyword=keyword, page=page + 1, error=str(exc))
                    break

                html = resp.text
                if "百度安全验证" in html:
                    self.warn("贴吧触发风控（百度安全验证），请降低频率或稍后重试", page=page + 1)
                    break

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
                logger.info(
                    "贴吧翻页完成",
                    extra={"adapter": self.code, "keyword": keyword, "page": page + 1, "fetched": found},
                )
                if page < pages - 1:
                    self.polite_sleep()
            self.polite_sleep()

        logger.info(
            "贴吧抓取完成",
            extra={"adapter": self.code, "queries": len(self.probe_queries(params)), "fetched": len(posts)},
        )
        return posts
