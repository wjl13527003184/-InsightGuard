"""采集侧统一频控、配额与风控识别（v1.21 安全加固）。

原先只有微信通道具备「间隔 + 抖动 + 配额 + 风控熔断」，B站/百度/贴吧/微博
各自 ``sleep`` 固定秒数、只看 HTTP 状态码，带来三个问题：
  1. 固定节奏易被识别为脚本（机器特征明显）；
  2. 撞到验证页仍继续翻页，越撞越死；
  3. 单轮请求量没有上限，风控与配额都可能被一次打满。

本模块把这几件事收敛为可单测的纯逻辑，供全部适配器复用：
  - ``TokenBucket``：相邻请求间隔 ≥ interval，另加 0~jitter 随机等待；
  - ``Quota``：单轮请求硬上限；
  - ``Cooldown``：命中风控后的静默期，期间不再发请求；
  - ``GlobalGate``：跨适配器全局串行门（同一出口 IP 同时只有一个请求在飞）；
  - ``classify_response`` / ``max_attempts`` / ``retry_delay``：响应分类与指数退避。

设计约束（与项目硬性约束一致）：
  - 不实现任何绕过验证码 / 破解签名 / 伪造登录态的逻辑，命中风控一律熔断；
  - 所有函数都可注入时钟与睡眠，单测不产生真实等待、不联网、不依赖数据库。
"""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

# ---------------------------------------------------------------- 响应分类

#: 可重试的 HTTP 状态码（429 单独限一次，见 `max_attempts`）
RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})

#: 风控页强特征。只收录「明确表示被拦截」的文案，避免误伤正常页面
#: （例如微博页脚也有「登录/注册」，这类弱特征由各适配器按需传入 markers）。
BLOCK_MARKERS: tuple[str, ...] = (
    "请输入验证码",
    "请输入下方验证码",
    "百度安全验证",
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


class GateBusy(RuntimeError):
    """全局采集门等待超时：说明有其它采集任务长时间占用出口。"""


def looks_blocked(body: str | None, markers: tuple[str, ...] = BLOCK_MARKERS) -> bool:
    """页面正文是否呈现风控/验证码特征。"""
    text = body or ""
    return any(marker in text for marker in markers)


def classify_response(
    status: int,
    *,
    location: str = "",
    body: str = "",
    markers: tuple[str, ...] = BLOCK_MARKERS,
    login_tokens: tuple[str, ...] = ("passport", "/login", "signin"),
    block_status: frozenset[int] | None = None,
) -> str:
    """把一次响应归为 ok / blocked / retry / fatal。

    优先级：登录跳转与验证页 > 站点级拒绝状态码 > 可重试状态码 > 其他非 200。
    重定向到登录页即使状态是 302 也算 blocked——那说明凭证已失效，重试无意义。

    `block_status` 供适配器声明「该站点的这个状态码等同风控」（如贴吧 403 恒返回
    「百度安全验证」页）：命中即熔断进冷却，而不是按普通 4xx 每轮重撞。
    """
    redirect = (location or "").lower()
    if "antispider" in redirect or "seccode" in redirect:
        return BLOCKED
    if any(token in redirect for token in login_tokens):
        return BLOCKED
    if status in {301, 302, 303, 307, 308}:
        return BLOCKED if "mp.weixin.qq.com" not in redirect else OK
    if block_status and status in block_status:
        return BLOCKED
    if status in RETRYABLE_STATUS:
        return RETRY
    if status != 200:
        return FATAL
    if looks_blocked(body, markers):
        return BLOCKED
    return OK


def max_attempts(status: int) -> int:
    """该状态码最多再试几次：429 只给一次机会，其他可重试状态给两次。"""
    return 1 if status == 429 else 2


def retry_delay(attempt: int, *, base: float = 2.0, cap: float = 5.0) -> float:
    """指数退避（1 → base，2 → 2*base），上限 cap 秒。"""
    return min(cap, base * max(1, attempt))


# ---------------------------------------------------------------- 频控与配额


@dataclass
class TokenBucket:
    """固定间隔令牌桶。

    ``clock`` / ``sleep`` 可注入：单测用假时钟即可断言「两次 acquire 间隔 ≥ interval」，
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


@dataclass
class Cooldown:
    """命中风控后的静默期。

    冷却只作用于**当前进程内**（适配器实例级）：进程重启后由
    `collect_adapter.last_status=failed` 与调度侧继续兜底，不需要持久化。
    """

    minutes: float = 30.0
    clock: Callable[[], float] = time.monotonic
    reason: str = ""
    _until: float = field(default=0.0, init=False)

    def trip(self, reason: str = "") -> None:
        self.reason = reason or self.reason
        self._until = self.clock() + max(0.0, self.minutes) * 60

    def reset(self) -> None:
        self.reason = ""
        self._until = 0.0

    def active(self) -> bool:
        return self.clock() < self._until

    def remaining_seconds(self) -> float:
        return max(0.0, self._until - self.clock())


class GlobalGate:
    """跨适配器串行门：同一时刻只允许一个采集请求在飞。

    适配器实例由 `register_all()` 全局共享，而采集任务在线程池中执行；若多个平台
    同时发请求，出口 IP 的瞬时 QPS 会被叠加，风险显著高于单平台低频。
    这里用一把可超时的锁把外网请求串起来：宁可慢，不要一起被风控。
    """

    def __init__(self, wait_seconds: float = 180.0) -> None:
        self._lock = threading.Lock()
        self.wait_seconds = wait_seconds

    @contextmanager
    def slot(self, wait_seconds: float | None = None) -> Iterator[None]:
        timeout = self.wait_seconds if wait_seconds is None else wait_seconds
        if not self._lock.acquire(timeout=max(0.0, timeout)):
            raise GateBusy(f"采集通道被占用超过 {timeout:.0f}s，本次跳过")
        try:
            yield
        finally:
            self._lock.release()


_GLOBAL_GATE = GlobalGate()


def global_gate() -> GlobalGate:
    """进程级单例：所有适配器共用同一扇门。"""
    return _GLOBAL_GATE
