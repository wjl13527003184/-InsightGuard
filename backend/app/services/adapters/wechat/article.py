"""文章抽取器：`SearchItem` → `RawPost`（不关心数据来自哪个通道）。

字段口径：
  - 正文优先取详情页 `js_content`，取不到降级为搜索结果摘要；
  - 阅读量 / 在看数进 `extra`（`yuqing_post.ext_json`），**不占用** likes/comments/shares，
    避免改变现有热度与传播力的统计口径；
  - 自由文本统一走 `mask_text`（防手机号/邮箱明文落库），与微博适配器一致。
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from app.core.security import mask_text
from app.services.adapters.base import clean_html
from app.services.adapters.wechat.parsers import html_to_text, normalize_article_url
from app.services.adapters.wechat.provider_base import SearchItem
from app.services.ingest_parser import RawPost

#: 与 yuqing_source 字典中已登记的「微信公众号」来源编码一致（v1.8 起）
PLATFORM_CODE = "weixin"
MAX_TITLE = 512
MAX_AUTHOR = 128
MAX_CONTENT = 5000
MAX_SUMMARY = 300
#: 与 yuqing_post.url 列宽一致；超长会在严格模式下触发 DataError 并回滚整批
MAX_URL = 512


def apply_detail(item: SearchItem, detail: dict[str, Any] | None) -> SearchItem:
    """把详情页解析结果合并回条目：详情页字段更可信，逐项覆盖。

    正文放 `extra["detailContent"]`，由 `to_raw_post` 取出后从扩展字段中剥离，
    避免同一条正文在 `content` 与 `ext_json` 里各存一份。
    """
    if not detail:
        return item

    extra = dict(item.extra or {})
    content = str(detail.get("content") or "")
    if content:
        extra["detailContent"] = content
    for key in ("biz", "mid", "idx", "cover"):
        value = detail.get(key)
        if value:
            extra[key] = value

    metrics = dict(item.metrics or {})
    metrics.update({k: v for k, v in (detail.get("metrics") or {}).items() if v is not None})

    return replace(
        item,
        title=detail.get("title") or item.title,
        summary=item.summary or detail.get("summary") or "",
        author=detail.get("author") or item.author,
        author_id=detail.get("biz") or item.author_id,
        url=normalize_article_url(item.url),
        publish_time=detail.get("publish_time") or item.publish_time,
        metrics=metrics,
        extra=extra,
    )


def to_raw_post(item: SearchItem) -> RawPost | None:
    """归一为 `RawPost`；无正文且无标题时返回 None（该条不入库）。"""
    extra = dict(item.extra or {})
    detail_content = str(extra.pop("detailContent", "") or "")
    body = detail_content or item.summary or item.title
    body = html_to_text(body)
    if not body:
        return None

    metrics = item.metrics or {}
    extra["detailFetched"] = bool(detail_content)
    extra["summary"] = clean_html(item.summary)[:MAX_SUMMARY]
    if "readCount" in metrics:
        extra["readCount"] = int(metrics["readCount"])
    if "watchCount" in metrics:
        extra["watchCount"] = int(metrics["watchCount"])
    extra = {key: value for key, value in extra.items() if value not in (None, "", [], {})}

    url = (item.url or "").strip()
    if url and len(url) > MAX_URL:
        # 兜底：URL 超列宽会让整批入库报 DataError，完整链接留在 ext_json 便于追溯
        extra["fullUrl"] = url
        url = url[:MAX_URL]

    return RawPost(
        title=mask_text(clean_html(item.title))[:MAX_TITLE],
        content=mask_text(body)[:MAX_CONTENT],
        author=(mask_text(clean_html(item.author))[:MAX_AUTHOR] or None),
        author_id=item.author_id or None,
        platform_code=PLATFORM_CODE,
        url=url or None,
        publish_time=item.publish_time,
        likes=max(0, int(metrics.get("likeCount", 0))),
        comments=max(0, int(metrics.get("commentCount", 0))),
        shares=max(0, int(metrics.get("shareCount", 0))),
        content_type="article",
        extra=extra,
    )
