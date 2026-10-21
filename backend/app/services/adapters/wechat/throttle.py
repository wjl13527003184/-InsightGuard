"""微信采集的频控、配额与重试判定（纯逻辑，时钟/睡眠可注入，便于离线单测）。

三件事分开做，避免互相纠缠：
  - `TokenBucket`：保证两次请求之间有稳定间隔 + 随机抖动；
  - `Quota`：单轮请求硬上限，超限即停（熔断保护，防止采集把配额打满）；
  - `classify_response` / `max_attempts`：把「可重试」与「必须熔断」区分开。
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field

#: 可重试的 HTTP 状态码（429 单独限一次，见 `max_attempts`）
RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})

#: 风控页特征。命中任意一条都视为「被拦截」，只能熔断
BLOCK_MARKERS = (
    "请输入验证码",
    "请输入下方验证码",
    "访问过于频繁",
    "频繁访问",
    "antispider",
    "seccode",
    "为了您的正常访问",
    "环境异常",
)

#: 响应分类取值
OK = "ok"
BLOCKED = "blocked"
RETRY = "retry"
FATAL = "fatal"


@dataclass
class TokenBucket:
    """固定间隔令牌桶。

    `clock` / `sleep` 可注入：单测用假时钟即可断言「两次 acquire 间隔 ≥ interval」，
    不必真的等待。
    """

    interval: float
    jitter: float = 0.0
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    _next_at: float = field(default=0.0, init=False)

    def acquire(self) -> float:
        """阻塞到允许发下一次请求，返回实际等待秒数。

        `_next_at` 在抖动**之前**推进：保证「相邻两次请求间隔 ≥ interval + 抖动」，
        抖动只增加不抵消间隔（固定节奏同样容易被风控识别）。
        """
        wait = max(0.0, self._next_at - self.clock())
        if wait > 0:
            self.sleep(wait)
        self._next_at = self.clock() + self.interval
        extra = random.uniform(0.0, self.jitter) if self.jitter > 0 else 0.0
        if extra > 0:
            self.sleep(extra)
        return wait + extra


@dataclass
class Quota:
    """单轮请求配额（limit < 0 表示不限制）。"""

    limit: int
    used: int = 0

    def consume(self, n: int = 1) -> bool:
        if self.limit >= 0 and self.used + n > self.limit:
            return False
        self.used += n
        return True

    @property
    def remaining(self) -> int:
        if self.limit < 0:
            return 1_000_000
        return max(0, self.limit - self.used)

    @property
    def exhausted(self) -> bool:
        return self.limit >= 0 and self.used >= self.limit


def looks_blocked(body: str | None) -> bool:
    """页面正文是否呈现风控/验证码特征。"""
    text = body or ""
    return any(marker in text for marker in BLOCK_MARKERS)


def classify_response(status: int, *, location: str = "", body: str = "") -> str:
    """把一次响应归为 ok / blocked / retry / fatal。

    优先级：登录跳转与验证码页 > 可重试状态码 > 其他非 200。
    重定向到登录页即使状态是 302 也算 blocked——那说明凭证已失效，重试无意义。
    """
    redirect = (location or "").lower()
    if "antispider" in redirect or "seccode" in redirect:
        return BLOCKED
    if any(token in redirect for token in ("passport", "/login", "signin")):
        return BLOCKED
    if status in {301, 302, 303, 307, 308}:
        return BLOCKED if "mp.weixin.qq.com" not in redirect else OK
    if status in RETRYABLE_STATUS:
        return RETRY
    if status != 200:
        return FATAL
    if looks_blocked(body):
        return BLOCKED
    return OK


def max_attempts(status: int) -> int:
    """该状态码最多再试几次：429 只给一次机会，其他可重试状态给两次。"""
    return 1 if status == 429 else 2


def retry_delay(attempt: int, *, base: float = 2.0, cap: float = 5.0) -> float:
    """指数退避（1 → base，2 → 2*base），上限 cap 秒。"""
    return min(cap, base * max(1, attempt))
