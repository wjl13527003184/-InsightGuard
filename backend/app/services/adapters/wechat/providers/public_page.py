"""公开页通道（v1.18 P0）：搜狗微信搜索 + 公众号文章详情页。

为什么是搜狗微信搜索：微信「搜一搜」没有对外公开检索接口，桌面浏览器能访问的
公开结果页由搜狗微信搜索承接。该入口对频率极敏感、会弹验证码，因此：

  - 游客态即可请求；配置 `WECHAT_COOKIE` 可提高成功率（**单凭证，不轮换**）；
  - 命中验证码 / 频率页 / 登录跳转 → `ProviderBlocked`，上层熔断本轮，不重试；
  - 不做签名逆向、不识别验证码、不使用代理池（specs 非目标）。

字段解析全部委托 `parsers`，本模块只负责「发请求 + 判风控 + 重试」。
"""

from __future__ import annotations

import time
from typing import Any

import requests

from app.core.config import settings
from app.core.logging import get_logger
from app.services.adapters.wechat.article import apply_detail
from app.services.adapters.wechat.parsers import parse_article_detail, parse_search_page
from app.services.adapters.wechat.provider_base import (
    CONTENT_ACCOUNT,
    CONTENT_ARTICLE,
    ProviderBlocked,
    ProviderUnavailable,
    SearchItem,
    SearchPage,
)
from app.services.adapters.wechat.throttle import (
    BLOCKED,
    RETRY,
    TokenBucket,
    classify_response,
    max_attempts,
    retry_delay,
)

logger = get_logger(__name__)

#: 搜狗微信搜索入口（文章 type=2 / 公众号 type=1）
SEARCH_URL = "https://weixin.sogou.com/weixin"
#: 详情页来源站，用于 Referer（公众号文章页会校验来源）
REFERER = "https://weixin.sogou.com/"
#: 最大重试次数（不含首次请求）；429 由 max_attempts 单独收紧
MAX_RETRY = 2


class PublicPageProvider:
    """公开搜索结果页通道。"""

    code = "public_page"
    #: 实测（2026-10-21）：公众号搜索入口 `type=1` 对任意关键词都返回
    #: 「暂无相关的官方认证订阅号」空结果页（央视新闻 / 人民日报 同样为空），
    #: 因此本通道只声明支持文章；账号采集需等 official / thirdparty 通道。
    supports = {CONTENT_ARTICLE}

    def __init__(
        self,
        *,
        session: requests.Session | None = None,
        bucket: TokenBucket | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": settings.COLLECT_USER_AGENT,
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })
        cookie = settings.WECHAT_COOKIE.strip()
        if cookie:
            # 只进请求头：不进日志、不进接口响应、不落库
            self.session.headers["Cookie"] = cookie
        self.bucket = bucket or TokenBucket(
            interval=float(settings.WECHAT_REQUEST_INTERVAL_SECONDS),
            jitter=float(settings.WECHAT_REQUEST_JITTER_SECONDS),
        )
        self.timeout = timeout

    # ---------------------------------------------------------------- 协议

    def search(self, keyword: str, content_type: str, page: int) -> SearchPage:
        if content_type not in self.supports:
            # 防御：上层已按 supports 过滤，这里再兜一层，避免把空结果误当「无内容」
            return SearchPage(items=[], page=page, has_more=False)
        params = {
            "type": "1" if content_type == CONTENT_ACCOUNT else "2",
            "query": keyword,
            "page": page,
            "ie": "utf8",
            "s_from": "input",
        }
        html = self._get(SEARCH_URL, params=params, referer=REFERER)
        items = parse_search_page(html, content_type, keyword=keyword)
        has_more = bool(items) and page < int(settings.WECHAT_MAX_PAGES)
        return SearchPage(items=items, page=page, has_more=has_more)

    def detail(self, item: SearchItem) -> SearchItem | None:
        """进文章详情页取正文与互动数据；失败返回 None 由上层降级用摘要。"""
        if not item.url:
            return None
        html = self._get(item.url, referer=REFERER)
        parsed = parse_article_detail(html, url=item.url)
        if not parsed.get("content") and not parsed.get("title"):
            logger.info(
                "微信详情页无可解析内容（可能为跳转壳页或结构改版）",
                extra={"adapter": "wechat_mp", "url": item.url[:120]},
            )
            return None
        return apply_detail(item, parsed)

    # ---------------------------------------------------------------- 请求

    def _get(self, url: str, *, params: dict[str, Any] | None = None, referer: str | None = None) -> str:
        """带频控与有限重试的 GET；风控抛 `ProviderBlocked`，其余失败抛 `ProviderUnavailable`。"""
        attempt = 0
        last_error = ""
        while attempt <= MAX_RETRY:
            self.bucket.acquire()
            headers = {"Referer": referer} if referer else None
            try:
                resp = self.session.get(
                    url, params=params, timeout=self.timeout, headers=headers,
                )
            except requests.RequestException as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                attempt += 1
                if attempt > MAX_RETRY:
                    break
                time.sleep(retry_delay(attempt))
                continue

            # 中文页面常缺 charset 声明，requests 会误判为 ISO-8859-1 导致乱码与匹配失效
            resp.encoding = "utf-8"
            html = resp.text or ""
            verdict = classify_response(
                resp.status_code,
                location=str(resp.headers.get("Location") or ""),
                body=html,
            )
            if verdict == "ok":
                return html
            if verdict == BLOCKED:
                logger.warning(
                    "微信公开页命中风控，熔断本轮",
                    extra={"adapter": "wechat_mp", "status": resp.status_code, "url": (url or "")[:120]},
                )
                raise ProviderBlocked(
                    f"命中验证码/频率限制（HTTP {resp.status_code}）"
                    if resp.status_code == 200 else f"被重定向到验证/登录页（HTTP {resp.status_code}）"
                )
            if verdict == RETRY:
                attempt += 1
                if attempt > min(MAX_RETRY, max_attempts(resp.status_code)):
                    last_error = f"HTTP {resp.status_code}"
                    break
                time.sleep(retry_delay(attempt))
                continue
            # FATAL：4xx 之类，重试无意义
            raise ProviderUnavailable(f"HTTP {resp.status_code}")

        raise ProviderUnavailable(last_error or "请求失败")
