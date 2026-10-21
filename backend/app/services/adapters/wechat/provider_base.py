"""微信采集通道协议（v1.18）。

分层口径：
  - **通道（Provider）**只负责「发请求 + 判风控」，不解析字段、不写库；
  - **内容类型（Extractor）**只负责「字段归一」，不关心数据从哪来；
  - 两者正交：换数据源不用改解析，加内容类型不用改请求。

风控口径（与 `base.py` 一致，不接受「为了稳定而绕过」）：
  - 命中验证码 / 登录跳转 / 频率封禁 → 抛 `ProviderBlocked`，由适配器熔断本轮
    并回写 `last_status=failed`，**不重试、不换 IP、不换 Cookie**；
  - 网络抖动 / 5xx → 抛 `ProviderUnavailable`，上层重试有限次后返回已抓部分。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol, runtime_checkable

#: 支持的内容类型（v1.18 只做文章与公众号账号，视频号不在范围内）
CONTENT_ARTICLE = "article"
CONTENT_ACCOUNT = "account"
SUPPORTED_CONTENT_TYPES = frozenset({CONTENT_ARTICLE, CONTENT_ACCOUNT})


class ProviderError(Exception):
    """通道异常基类。"""


class ProviderBlocked(ProviderError):
    """命中风控（验证码 / 登录跳转 / 频率封禁）：只能熔断，不能重试或绕过。"""


class ProviderUnavailable(ProviderError):
    """网络或服务端异常：可有限重试，仍失败则由上层返回已抓到的部分。"""


@dataclass
class SearchItem:
    """一条归一后的搜索结果（文章或公众号账号）。"""

    content_type: str
    raw_id: str
    title: str = ""
    summary: str = ""
    author: str | None = None
    author_id: str | None = None
    url: str = ""
    publish_time: datetime | None = None
    #: 互动数据。**缺失时保持空 dict，不填 0**——0 会被下游当成「真实零互动」
    #: 参与热度与传播力排序，从而污染统计。
    metrics: dict[str, int] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchPage:
    """一页搜索结果。"""

    items: list[SearchItem] = field(default_factory=list)
    page: int = 1
    has_more: bool = False


@runtime_checkable
class SearchProvider(Protocol):
    """通道协议：按关键词 + 内容类型分页检索，可选进详情页补正文。"""

    code: str
    supports: set[str]

    def search(self, keyword: str, content_type: str, page: int) -> SearchPage: ...

    def detail(self, item: SearchItem) -> SearchItem | None: ...
