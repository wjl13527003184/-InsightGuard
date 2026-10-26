"""微信公众号采集适配器（v1.18 增量，FR-006）：文章 + 公众号账号。

范围说明：
  - 只做「公众号文章」与「公众号账号」两类；**视频号不做**——它没有公开 Web 检索
    入口，自建抓取需要客户端协议逆向，属 specs 非目标（反爬突破）。
  - 账号不写 `yuqing_post`（无正文、无负面词，会被规则全部过滤），而是落
    `wechat_account` 信源表，供后续按账号定向采集。

编排职责（本文件）：
  查询展开 → 分页 → 通道检索 → （可选）详情页补正文 → 抽取器归一 → 交给
  `collect_service.submit_adapter_fetch` 走既有匹配/打分/预警链路。

风控与降级：
  - 命中验证码 → `cookie_expired=True`，本轮立刻停，由调度层标 `last_status=failed`；
  - 单页失败只告警跳过，已抓到的部分照常返回，绝不阻塞入库链路。
"""

from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.core.logging import get_logger
from app.services.adapters.base import BaseAdapter
from app.services.adapters.wechat.account import to_account_row
from app.services.adapters.wechat.article import to_raw_post
from app.services.adapters.wechat.provider_base import (
    CONTENT_ACCOUNT,
    CONTENT_ARTICLE,
    SUPPORTED_CONTENT_TYPES,
    ProviderBlocked,
    ProviderUnavailable,
)
from app.services.adapters.wechat.throttle import Quota
from app.services.ingest_parser import RawPost

logger = get_logger(__name__)

#: 单轮默认查询的内容类型（视频号不在支持范围）
DEFAULT_CONTENT_TYPES = (CONTENT_ARTICLE, CONTENT_ACCOUNT)


def build_provider():
    """按 `WECHAT_PROVIDER` 构造通道；未实现的取值返回 None（显式告警，不静默降级）。"""
    code = (settings.WECHAT_PROVIDER or "public_page").strip().lower()
    if code == "public_page":
        from app.services.adapters.wechat.providers.public_page import PublicPageProvider

        return PublicPageProvider()
    logger.warning(
        "WECHAT_PROVIDER 取值尚未实现，微信采集跳过",
        extra={"adapter": "wechat_mp", "provider": code},
    )
    return None


class WeChatAdapter(BaseAdapter):
    code = "wechat_mp"
    name = "微信公众号（文章/账号）"

    def __init__(self) -> None:
        super().__init__()
        #: 供 collect_service 回写 last_status=failed（与 weibo 适配器同一语义）
        self.cookie_expired = False
        #: 正文详情页被拦截：只停止抓正文，不影响列表结果入库，也不标记整轮失败
        self.detail_blocked = False
        self.provider = build_provider()
        self.quota = Quota(int(settings.WECHAT_MAX_REQUESTS_PER_RUN))
        self._accounts: dict[str, dict[str, Any]] = {}

    # ---------------------------------------------------------------- 对外

    def pop_accounts(self) -> list[dict[str, Any]]:
        """取走本轮发现的公众号账号（由 collect_service 幂等落 `wechat_account`）。"""
        rows = list(self._accounts.values())
        self._accounts = {}
        return rows

    def max_pages(self, params: dict[str, Any] | None) -> int:
        """默认页数取微信专用配置（微信搜索翻页代价高，不跟随全局 2 页）。"""
        if (params or {}).get("maxPages"):
            return super().max_pages(params)
        return max(1, int(settings.WECHAT_MAX_PAGES))

    def fetch(self, params: dict[str, Any] | None = None) -> list[RawPost]:
        params = params or {}
        if not self.start_run(params):
            return []
        self.cookie_expired = False
        self.detail_blocked = False
        self._accounts = {}
        # 微信单轮请求上限单独更保守（搜索页对频率极敏感）
        self.quota = Quota(int(settings.WECHAT_MAX_REQUESTS_PER_RUN))

        if self.provider is None:
            self.warn("未实现 WECHAT_PROVIDER 通道，跳过微信采集")
            return []
        if not settings.WECHAT_COOKIE.strip():
            self.warn(
                "未配置 WECHAT_COOKIE，以游客态采集（结果更少、更易触发验证码）"
            )

        pages = self.max_pages(params)
        queries = self.limited_queries(params)
        content_types = self._content_types(params)
        if not content_types:
            self.warn("当前通道无可采集的内容类型，本轮跳过")
            return []
        fetch_detail = bool(params.get("fetchDetail", settings.WECHAT_FETCH_DETAIL))
        detail_budget = max(
            0, int(params.get("detailMaxPerRun") or settings.WECHAT_DETAIL_MAX_PER_RUN)
        )

        posts: list[RawPost] = []
        seen_articles: set[str] = set()
        stats = {
            "searches": 0, "details": 0, "skippedNoTime": 0,
            "quotaExhausted": False, "accounts": 0,
        }

        for keyword in queries:
            if self._stopped():
                break
            for content_type in content_types:
                if self._stopped():
                    break
                for page in range(1, pages + 1):
                    if self._stopped():
                        break
                    if not self.quota.consume():
                        stats["quotaExhausted"] = True
                        break
                    try:
                        result = self.provider.search(keyword, content_type, page)
                    except ProviderBlocked as exc:
                        self._mark_blocked(str(exc))
                        break
                    except ProviderUnavailable as exc:
                        self.warn(
                            "微信搜索请求失败，跳过该页",
                            keyword=keyword, page=page, error=str(exc)[:160],
                        )
                        break

                    stats["searches"] += 1
                    if not result.items:
                        break

                    for item in result.items:
                        if content_type == CONTENT_ACCOUNT:
                            row = to_account_row(item)
                            if row:
                                self._accounts.setdefault(row["biz"], row)
                            continue
                        key = item.raw_id or item.url
                        if key in seen_articles:
                            continue
                        seen_articles.add(key)

                        if fetch_detail and detail_budget > 0 and item.url and not self.detail_blocked:
                            if not self.quota.consume():
                                stats["quotaExhausted"] = True
                                break
                            detail_budget -= 1
                            try:
                                enriched = self.provider.detail(item)
                                if enriched is not None:
                                    item = enriched
                                    stats["details"] += 1
                            except ProviderBlocked as exc:
                                # 详情页被拦截不影响列表结果：停止抓正文，继续用摘要入库。
                                # 此时不置 cookie_expired，避免把「正文不可得」误报成整轮失败。
                                self.detail_blocked = True
                                self.warn(
                                    "正文详情页被拦截，已停止本轮抓正文（列表结果继续用摘要）",
                                    error=str(exc)[:120],
                                )
                            except ProviderUnavailable as exc:
                                self.warn(
                                    "微信正文抓取失败，降级用摘要",
                                    url=item.url[:120], error=str(exc)[:120],
                                )

                        # 与 v1.16 口径一致：无真实发布时间不入库（避免用采集时间冒充）
                        if item.publish_time is None:
                            stats["skippedNoTime"] += 1
                            continue
                        post = to_raw_post(item)
                        if post is not None:
                            posts.append(post)

                    if not result.has_more:
                        break

        stats["accounts"] = len(self._accounts)
        logger.info(
            "微信抓取完成",
            extra={
                "adapter": self.code,
                "queries": len(queries),
                "contentTypes": list(content_types),
                "fetched": len(posts),
                "searches": stats["searches"],
                "details": stats["details"],
                "skippedNoTime": stats["skippedNoTime"],
                "accounts": stats["accounts"],
                "requestsUsed": self.quota.used,
                "quotaExhausted": stats["quotaExhausted"],
                "detailBlocked": self.detail_blocked,
                "cookieExpired": self.cookie_expired,
            },
        )
        return posts

    # ---------------------------------------------------------------- 内部

    def _content_types(self, params: dict[str, Any]) -> list[str]:
        """内容类型 = 请求值（或默认值）∩ 当前通道 `supports`。

        通道能力必须参与过滤：公开页通道实测拿不到公众号账号，若仍发账号请求，
        只会得到空结果并把「入口不可用」伪装成「该关键词没有账号」。
        """
        requested = params.get("contentTypes")
        explicit = isinstance(requested, list) and bool(requested)
        if explicit:
            chosen = [str(item).strip() for item in requested if str(item).strip()]
            valid = [item for item in chosen if item in SUPPORTED_CONTENT_TYPES]
            if not valid:
                valid = [item for item in DEFAULT_CONTENT_TYPES if item in SUPPORTED_CONTENT_TYPES]
        else:
            valid = [item for item in DEFAULT_CONTENT_TYPES if item in SUPPORTED_CONTENT_TYPES]

        supported = set(getattr(self.provider, "supports", set()) or set())
        usable = [item for item in valid if item in supported]
        skipped = [item for item in valid if item not in supported]
        if skipped and explicit:
            self.warn("当前通道不支持以下内容类型，已跳过", contentTypes=skipped)
        return usable

    def _stopped(self) -> bool:
        return self.cookie_expired or self.quota.exhausted

    def _mark_blocked(self, reason: str) -> None:
        """命中风控：熔断本轮。不重试、不换 IP、不换 Cookie（specs 非目标）。"""
        self.cookie_expired = True
        # v1.21：同时进入适配器级冷却，避免下一轮巡检立刻再撞同一堵墙
        BaseAdapter.mark_blocked(self, reason)
        self.warn(
            f"{reason}：已熔断本轮（不重试、不绕过验证码），"
            "可在 backend/.env 更新 WECHAT_COOKIE 后重试"
        )
