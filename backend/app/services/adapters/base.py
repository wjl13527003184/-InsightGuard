"""采集适配器基类（FR-006，v1.6 增量：B站/贴吧/百度资讯公开搜索真实抓取）。

合规与稳定性约束：
  - 只抓取无需登录即可见的公开搜索结果，不破解登录、签名、验证码；
  - 低频轮询：每次请求间隔 settings.COLLECT_REQUEST_INTERVAL_SECONDS（默认 3s）；
  - Cookie 等凭据从 backend/.env 读取（BILIBILI_COOKIE / BAIDU_COOKIE），不进代码与日志；
  - 任一平台请求失败只告警并返回已抓到的部分，绝不阻塞入库链路。
"""

from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any
from urllib.parse import quote

import requests

from app.core.config import settings
from app.core.logging import get_logger
from app.services.collect_service import RawPost

logger = get_logger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")


def clean_html(text: str | None) -> str:
    """去掉搜索结果里的 <em>/</em> 等高亮标签并压缩空白。"""
    text = _TAG_RE.sub("", text or "")
    return re.sub(r"\s+", " ", text).strip()


class BaseAdapter(ABC):
    """适配器协议实现基类。

    子类约定：
      - `code`：适配器注册码（与 collect_adapter.code、yuqing_source.code 一致）；
      - `name`：中文名；
      - `fetch(params)`：返回 RawPost 列表；params 支持
        keyword（搜索词，默认 COLLECT_KEYWORD）、maxPages（翻页上限）、since（增量起始）。
    """

    code: str = ""
    name: str = ""

    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": settings.COLLECT_USER_AGENT,
            "Accept-Language": "zh-CN,zh;q=0.9",
        })

    # ---------------------------------------------------------------- 抓取

    @abstractmethod
    def fetch(self, params: dict[str, Any] | None = None) -> list[RawPost]:
        """抓取一批舆情；子类必须实现（参数含义见类文档）。"""

    # ---------------------------------------------------------------- 参数

    def keyword(self, params: dict[str, Any] | None) -> str:
        return str((params or {}).get("keyword") or settings.COLLECT_KEYWORD).strip()

    def probe_queries(self, params: dict[str, Any] | None) -> list[str]:
        """构造搜索词列表：主体词 + 「主体词×负面探测词」组合（v1.9）。

        实测直接搜主体词的结果被官方内容占据，组合负面探测词才能命中真实讨论；
        params 支持 keywords（数组）覆盖默认策略。
        """
        custom = (params or {}).get("keywords")
        if isinstance(custom, list) and custom:
            return [str(item).strip() for item in custom if str(item).strip()]
        keyword = self.keyword(params)
        probes = [w.strip() for w in settings.COLLECT_PROBE_WORDS.split(",") if w.strip()]
        return [keyword] + [f"{keyword} {w}" for w in probes]

    def max_pages(self, params: dict[str, Any] | None) -> int:
        try:
            return max(1, int((params or {}).get("maxPages") or settings.COLLECT_MAX_PAGES))
        except (TypeError, ValueError):
            return settings.COLLECT_MAX_PAGES

    def max_queries(self, params: dict[str, Any] | None) -> int:
        """单轮最多展开多少个查询组合（v1.12）。

        `probe_queries` 默认展开 1 + 探测词数量个组合，再乘以页数会放大成几十次请求；
        对需要登录态或风控严格的站点（微博）极易触发限流，故统一封顶。
        """
        try:
            return max(1, min(20, int((params or {}).get("maxQueries") or settings.COLLECT_MAX_QUERIES)))
        except (TypeError, ValueError):
            return settings.COLLECT_MAX_QUERIES

    def limited_queries(self, params: dict[str, Any] | None) -> list[str]:
        """按 `max_queries` 截断后的查询词列表。"""
        return self.probe_queries(params)[: self.max_queries(params)]

    def polite_sleep(self) -> None:
        time.sleep(max(0.5, float(settings.COLLECT_REQUEST_INTERVAL_SECONDS)))

    # ---------------------------------------------------------------- 工具

    @staticmethod
    def make_post(
        *,
        title: str,
        content: str,
        author: str | None,
        platform_code: str,
        url: str | None,
        publish_time: datetime | None,
        likes: int = 0,
        comments: int = 0,
        shares: int = 0,
    ) -> RawPost:
        return RawPost(
            title=clean_html(title)[:512],
            content=clean_html(content)[:5000],
            author=clean_html(author)[:128] or None,
            platform_code=platform_code,
            url=url,
            publish_time=publish_time,
            likes=max(0, int(likes or 0)),
            comments=max(0, int(comments or 0)),
            shares=max(0, int(shares or 0)),
        )

    @staticmethod
    def encode_keyword(keyword: str) -> str:
        return quote(keyword)

    def warn(self, message: str, **extra: Any) -> None:
        logger.warning(message, extra={"adapter": self.code, **extra})
