"""采集适配器基类（FR-006，v1.6 增量：B站/贴吧/百度资讯公开搜索真实抓取）。

合规与稳定性约束：
  - 只抓取无需登录即可见的公开搜索结果，不破解登录、签名、验证码；
  - 低频轮询：每次请求间隔 settings.COLLECT_REQUEST_INTERVAL_SECONDS（默认 3s）+ 随机抖动；
  - 单轮请求有硬上限（settings.COLLECT_MAX_REQUESTS_PER_RUN），超限即停；
  - 命中风控立即熔断本轮并进入冷却，不继续翻页撞墙；
  - Cookie 等凭据从 backend/.env 读取（BILIBILI_COOKIE / BAIDU_COOKIE），不进代码与日志；
  - 任一平台请求失败只告警并返回已抓到的部分，绝不阻塞入库链路。

v1.21 安全加固：频控 / 配额 / 风控识别 / 全局串行门 / 运行指标统一收敛在基类，
子类只需声明「怎么解析」，不再各自 sleep 固定秒数。
"""

from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import quote

import requests

from app.core.config import settings
from app.core.logging import get_logger
from app.services.adapters.metrics import RunMetrics
from app.services.adapters.rate_limit import (
    BLOCK_MARKERS,
    BLOCKED,
    OK,
    RETRY,
    Cooldown,
    GateBusy,
    Quota,
    TokenBucket,
    classify_response,
    global_gate,
    max_attempts,
    retry_delay,
)
from app.services.collect_service import RawPost

logger = get_logger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")

#: 判定为「登录态失效」的跳转特征（命中即熔断：重试无意义，需更新 Cookie）
LOGIN_TOKENS: tuple[str, ...] = ("passport", "/login", "signin")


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
      - fetch 开头必须调用 `self.start_run(params)`，返回 False 时直接返回空列表
        （风控冷却中）。
    """

    code: str = ""
    name: str = ""

    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": settings.COLLECT_USER_AGENT,
            "Accept-Language": "zh-CN,zh;q=0.9",
        })
        #: 风控冷却跨轮次生效：__init__ 只创建一次，`start_run` 不重建
        self.cooldown = Cooldown(minutes=float(settings.COLLECT_BLOCK_COOLDOWN_MINUTES))
        self._init_run_state()

    def _init_run_state(self) -> None:
        """初始化（或重置）单轮采集状态。"""
        self.bucket = TokenBucket(
            interval=self.request_interval(),
            jitter=self.request_jitter(),
        )
        self.quota = Quota(limit=int(settings.COLLECT_MAX_REQUESTS_PER_RUN))
        self.metrics = RunMetrics(adapter=self.code)
        self.blocked_reason: str | None = None

    # ---------------------------------------------------------------- 抓取

    @abstractmethod
    def fetch(self, params: dict[str, Any] | None = None) -> list[RawPost]:
        """抓取一批舆情；子类必须实现（参数含义见类文档）。"""

    def request_interval(self) -> float:
        """相邻请求的最小间隔（秒）；风控敏感的平台可覆盖放宽。"""
        return float(settings.COLLECT_REQUEST_INTERVAL_SECONDS)

    def request_jitter(self) -> float:
        """请求间隔之外的随机抖动上限（秒）。"""
        return float(settings.COLLECT_REQUEST_JITTER_SECONDS)

    def start_run(self, params: dict[str, Any] | None = None) -> bool:
        """重置本轮配额/指标并检查冷却；冷却中返回 False（本轮跳过）。"""
        self._init_run_state()
        # 冷却跨轮次生效：上一轮命中风控且未到期时，本轮直接跳过，避免持续撞墙
        if self.cooldown.active():
            self.warn(
                "风控冷却中，本轮跳过采集",
                reason=self.cooldown.reason,
                remainingSeconds=int(self.cooldown.remaining_seconds()),
            )
            return False
        return True

    def can_continue(self) -> bool:
        """是否还能继续发请求（未熔断且配额未耗尽）。"""
        return self.blocked_reason is None and not self.quota.exhausted

    def mark_blocked(self, reason: str, **extra: Any) -> None:
        """命中风控：立即熔断本轮并进入冷却，不再重试/翻页。"""
        self.blocked_reason = reason
        self.metrics.blocked += 1
        self.cooldown.trip(reason)
        self.warn(
            "命中风控，熔断本轮采集",
            reason=reason,
            cooldownMinutes=float(settings.COLLECT_BLOCK_COOLDOWN_MINUTES),
            **extra,
        )

    def _request(
        self,
        method: str,
        url: str,
        *,
        timeout: float = 15,
        **kwargs: Any,
    ) -> requests.Response | None:
        """发一次请求：配额 + 令牌桶 + 全局串行门；失败返回 None 不抛异常。"""
        if not self.can_continue():
            return None
        if not self.quota.consume():
            self.warn(
                "本轮请求配额已用尽，提前结束",
                limit=int(settings.COLLECT_MAX_REQUESTS_PER_RUN),
                requests=self.metrics.requests,
            )
            return None
        self.bucket.acquire()
        # 请求次数在发出前计数：超时/连接失败同样是「打出去的请求」，
        # 漏计会让「requests=0 但 retries=1」这类指标自相矛盾。
        self.metrics.requests += 1
        try:
            with global_gate().slot():
                resp = self.session.request(method, url, timeout=timeout, **kwargs)
        except GateBusy as exc:
            self.warn("采集通道繁忙，本轮提前结束", error=str(exc))
            return None
        except Exception as exc:  # noqa: BLE001 - 网络异常由调用方决定是否重试
            self.warn("请求失败", url=(url or "")[:120], error=f"{type(exc).__name__}: {exc}")
            return None
        return resp

    def fetch_html(
        self,
        url: str,
        *,
        timeout: float = 15,
        attempts: int = 2,
        params: dict[str, Any] | None = None,
        allow_redirects: bool = True,
        markers: tuple[str, ...] = BLOCK_MARKERS,
        encoding: str | None = "utf-8",
        validator: Callable[[str, requests.Response], str | None] | None = None,
        block_reason: str | None = None,
        block_status: frozenset[int] | None = None,
        trip_on_block: bool = True,
        headers: dict[str, str] | None = None,
    ) -> str | None:
        """通用 HTML 抓取：频控 + 配额 + 风控识别 + 有限重试。

        `validator` 供各平台处理「壳页 / 空结果」等平台特有判定，返回：
          - ``"blocked"``：按风控处理（熔断）；
          - ``"retry"``：本次结果无效，退避后重试；
          - ``None``：正常返回。

        `block_status` 声明「该站点的这些状态码等同风控」（如贴吧 403），
        命中即熔断并进入冷却，不再按普通 4xx 每轮重撞。

        `trip_on_block=False` 供「多入口发现」类适配器使用：本入口被风控只跳过
        该入口（记一次 blocked 指标），不熔断整轮——否则一个搜索引擎挂掉就会把
        同平台其它入口一起拖停。
        """
        last_error = ""
        for attempt in range(1, max(1, attempts) + 1):
            resp = self._request(
                "GET",
                url,
                timeout=timeout,
                params=params,
                allow_redirects=allow_redirects,
                headers=headers,
            )
            if resp is None:
                if self.blocked_reason is not None or self.quota.exhausted:
                    return None
                if attempt >= attempts:
                    return None
                self.metrics.retries += 1
                time.sleep(retry_delay(attempt))
                continue

            if encoding:
                # 中文页面常缺 charset 声明，requests 会误判为 ISO-8859-1 导致乱码与匹配失效
                resp.encoding = encoding
            html = resp.text or ""
            verdict = classify_response(
                resp.status_code,
                location=str(resp.headers.get("Location") or ""),
                body=html,
                markers=markers,
                login_tokens=LOGIN_TOKENS,
                block_status=block_status,
            )
            if verdict == OK:
                if validator is not None:
                    override = validator(html, resp)
                    if override == "blocked":
                        self.mark_blocked("页面特征判定为风控页", url=(url or "")[:120])
                        return None
                    if override == "retry":
                        if attempt >= attempts:
                            return None
                        self.metrics.retries += 1
                        time.sleep(retry_delay(attempt))
                        continue
                return html
            if verdict == BLOCKED:
                reason = block_reason or "命中验证码/登录跳转，需更新 Cookie 或降低频率"
                if trip_on_block:
                    self.mark_blocked(reason, status=resp.status_code)
                else:
                    # 多入口场景：只记指标并放弃该入口，不 trip 冷却
                    self.metrics.blocked += 1
                    self.warn(
                        "入口命中风控，跳过该入口（不熔断整轮）",
                        reason=reason,
                        status=resp.status_code,
                        url=(url or "")[:120],
                    )
                return None
            if verdict == RETRY:
                last_error = f"HTTP {resp.status_code}"
                if attempt > min(attempts, max_attempts(resp.status_code)):
                    return None
                self.metrics.retries += 1
                time.sleep(retry_delay(attempt))
                continue
            # FATAL：4xx 之类，重试无意义
            self.warn(
                "请求返回不可恢复状态码，跳过该页",
                status=resp.status_code,
                url=(url or "")[:120],
            )
            return None

        if last_error:
            self.warn("重试后仍失败", error=last_error, url=(url or "")[:120])
        return None

    def fetch_json(
        self,
        url: str,
        *,
        timeout: float = 10,
        attempts: int = 2,
        **kwargs: Any,
    ) -> dict[str, Any] | None:
        """通用 JSON 抓取（B站等官方接口用）：同样受配额与串行门约束。"""
        for attempt in range(1, max(1, attempts) + 1):
            resp = self._request("GET", url, timeout=timeout, **kwargs)
            if resp is None:
                if self.blocked_reason is not None or self.quota.exhausted:
                    return None
                if attempt >= attempts:
                    return None
                self.metrics.retries += 1
                time.sleep(retry_delay(attempt))
                continue
            if resp.status_code == 200:
                try:
                    payload = resp.json()
                except ValueError:
                    self.warn("接口返回非 JSON", url=(url or "")[:120])
                    return None
                return payload if isinstance(payload, dict) else None
            if resp.status_code in {429} or resp.status_code >= 500:
                if attempt >= min(attempts, max_attempts(resp.status_code)):
                    self.warn("接口重试后仍失败", status=resp.status_code)
                    return None
                self.metrics.retries += 1
                time.sleep(retry_delay(attempt))
                continue
            self.warn("接口返回不可恢复状态码", status=resp.status_code, url=(url or "")[:120])
            return None
        return None

    # ---------------------------------------------------------------- 详情补全

    def detail_budget(self, params: dict[str, Any] | None = None) -> int:
        """本轮允许补全多少篇正文；默认关闭（0 = 不补）。"""
        if not settings.COLLECT_DETAIL_ENABLED:
            return 0
        try:
            raw = (params or {}).get("detailMaxPerRun")
            value = int(raw if raw is not None else settings.COLLECT_DETAIL_MAX_PER_RUN)
        except (TypeError, ValueError):
            return 0
        return max(0, min(20, value))

    def enrich_posts(self, posts: list[RawPost], budget: int) -> int:
        """进详情页补全正文；默认不实现（返回 0）。

        子类覆盖时应遵守：
          - 只在 `self.can_continue()` 为真时继续（未熔断、配额未耗尽）；
          - 已有足够正文的条目跳过（`COLLECT_DETAIL_MIN_CHARS`），别浪费配额；
          - 失败静默跳过，绝不影响已抓取条目的入库。
        """
        return 0

    # ---------------------------------------------------------------- 参数

    def keyword(self, params: dict[str, Any] | None) -> str:
        return str((params or {}).get("keyword") or settings.COLLECT_KEYWORD).strip()

    def probe_queries(self, params: dict[str, Any] | None) -> list[str]:
        """构造搜索词列表：主体词 + 「主体词×负面探测词」组合（v1.9 / v1.21）。

        实测直接搜主体词的结果被官方内容占据，组合负面探测词才能命中真实讨论；
        v1.21 起优先用库驱动（主体词×启用中的负面词，按历史命中率排序），
        词库不可用时回落到 COLLECT_PROBE_WORDS。
        params 支持 keywords（数组）覆盖默认策略。
        """
        custom = (params or {}).get("keywords")
        if isinstance(custom, list) and custom:
            return [str(item).strip() for item in custom if str(item).strip()]
        keyword = self.keyword(params)
        try:
            from app.services.adapters.query_planner import plan_queries

            planned = plan_queries(keyword, platform_code=self.code)
            if planned:
                return planned
        except Exception as exc:  # noqa: BLE001 - 计划失败必须回落到配置，不能中断采集
            logger.warning("搜索词计划不可用，回落配置词表", extra={"error": str(exc)})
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
        """兼容旧调用：请求节流已统一在 `_request` 中完成。

        保留该方法是为了不破坏子类（微博曾覆盖它以放宽间隔）；新代码不要再调用，
        否则会在令牌桶之外产生一次额外等待。
        """
        return None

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
