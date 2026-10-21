"""公众号账号抽取器：`SearchItem` → `wechat_account` 行（dict）。

账号不是舆情条目（无负面词、无正文），单独落 `wechat_account` 作为定向采集信源。
`biz` 为公众号唯一标识；搜索结果页通常拿不到 `__biz`，此时用 `name:<账号名>`
占位以保证幂等（同一账号名稳定命中同一行），待详情页解析到真实 biz 后由 upsert 合并。
"""

from __future__ import annotations

from typing import Any

from app.services.adapters.base import clean_html
from app.services.adapters.wechat.provider_base import SearchItem

MAX_FIELD = 128


def to_account_row(item: SearchItem) -> dict[str, Any] | None:
    """归一为账号行；无账号名时返回 None。"""
    name = clean_html(item.title or item.author or "")
    if not name:
        return None

    extra = item.extra or {}
    biz = str(extra.get("biz") or "").strip() or f"name:{name}"

    return {
        "biz": biz[:MAX_FIELD],
        "name": name[:MAX_FIELD],
        "alias": clean_html(extra.get("alias")) or None,
        "description": clean_html(extra.get("description")) or None,
        "principal": clean_html(extra.get("principal")) or None,
        "source_keyword": (str(extra.get("keyword") or "").strip() or None),
        "last_article_at": item.publish_time,
    }
