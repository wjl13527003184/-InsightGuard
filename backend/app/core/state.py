"""共享状态存储（RISK-001）。

背景：验证码答案、频率限制窗口、采集冷却等状态此前全部存在**进程内字典**里。
单进程部署时行为正确，但一旦 `--workers N` 或多副本：
- 验证码在 A 实例生成、B 实例校验必然失败（一次性语义直接崩）；
- 频率限制按进程各算一份，等于把配额放大 N 倍。

本模块把这类状态收敛到统一接口：
- 默认 `MemoryStateStore`（单机、零依赖，行为与改造前一致）；
- 配置 `REDIS_URL` 且安装了 `redis` 时自动切到 `RedisStateStore`（多实例可用）；
- 两者都不满足时**降级回内存并告警**，不会让服务起不来。

刻意保持窄接口：只提供 `get/set/pop/ttl/window_hit`。
token bucket、配额上限这类与业务语义强耦合的限流仍留在 `adapters/rate_limit.py`
（采集是单进程串行设计），不强行统一。
"""

from __future__ import annotations

import threading
import time
from typing import Protocol

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class StateStore(Protocol):
    """共享状态最小接口。所有方法都必须线程安全。"""

    def get(self, key: str) -> str | None: ...

    def set(self, key: str, value: str, ttl_seconds: float) -> None: ...

    def pop(self, key: str) -> str | None:
        """取值并删除（原子），用于验证码这类一次性凭据。"""

    def ttl(self, key: str) -> float:
        """剩余存活秒数；不存在返回 -1。"""

    def window_hit(self, key: str, limit: int, window_seconds: float) -> tuple[bool, int]:
        """滑动窗口计数：未超限则记一次并返回 (True, 当前次数)，超限返回 (False, 次数)。"""

    def count_prefix(self, prefix: str) -> int:
        """按前缀统计键数量（仅用于状态展示，不参与业务判定）。"""


class MemoryStateStore:
    """进程内实现：单机默认，语义与原 `captcha_service._store/_hits` 一致。"""

    def __init__(self) -> None:
        self._values: dict[str, tuple[str, float]] = {}
        self._windows: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _expired(self, key: str, now_ts: float) -> bool:
        item = self._values.get(key)
        if item is None:
            return True
        if item[1] <= now_ts:
            self._values.pop(key, None)
            return True
        return False

    def get(self, key: str) -> str | None:
        with self._lock:
            if self._expired(key, time.time()):
                return None
            return self._values[key][0]

    def set(self, key: str, value: str, ttl_seconds: float) -> None:
        if ttl_seconds <= 0:
            return
        with self._lock:
            self._values[key] = (value, time.time() + ttl_seconds)

    def pop(self, key: str) -> str | None:
        with self._lock:
            if self._expired(key, time.time()):
                return None
            return self._values.pop(key)[0]

    def ttl(self, key: str) -> float:
        with self._lock:
            if self._expired(key, time.time()):
                return -1.0
            return max(0.0, self._values[key][1] - time.time())

    def window_hit(self, key: str, limit: int, window_seconds: float) -> tuple[bool, int]:
        now_ts = time.time()
        threshold = now_ts - window_seconds
        with self._lock:
            window = self._windows.setdefault(key, [])
            while window and window[0] < threshold:
                window.pop(0)
            if len(window) >= max(1, limit):
                return False, len(window)
            window.append(now_ts)
            return True, len(window)

    def count_prefix(self, prefix: str) -> int:
        now_ts = time.time()
        with self._lock:
            return sum(
                1 for key, (_, expire_at) in self._values.items() if key.startswith(prefix) and expire_at > now_ts
            )

    def clear(self) -> None:
        with self._lock:
            self._values.clear()
            self._windows.clear()


class RedisStateStore:
    """Redis 实现：多实例部署用。`redis` 未安装或连接失败时不构造（见 `get_store`）。"""

    def __init__(self, url: str) -> None:
        import redis  # 局部导入：未启用时不影响启动

        self._client = redis.Redis.from_url(url, decode_responses=True)
        self._client.ping()

    def _key(self, key: str) -> str:
        return f"yuqing:state:{key}"

    def get(self, key: str) -> str | None:
        return self._client.get(self._key(key))

    def set(self, key: str, value: str, ttl_seconds: float) -> None:
        if ttl_seconds <= 0:
            return
        self._client.set(self._key(key), value, ex=max(1, int(ttl_seconds)))

    def pop(self, key: str) -> str | None:
        return self._client.getdel(self._key(key))

    def ttl(self, key: str) -> float:
        value = self._client.ttl(self._key(key))
        return -1.0 if value is None or value < 0 else float(value)

    def window_hit(self, key: str, limit: int, window_seconds: float) -> tuple[bool, int]:
        now_ts = time.time()
        redis_key = self._key(f"win:{key}")
        pipe = self._client.pipeline()
        pipe.zremrangebyscore(redis_key, 0, now_ts - window_seconds)
        pipe.zcard(redis_key)
        pipe.zadd(redis_key, {str(now_ts): now_ts})
        pipe.expire(redis_key, max(1, int(window_seconds)))
        _, count, _, _ = pipe.execute()
        if int(count) >= max(1, limit):
            # 超限时不保留本次时间戳，避免把窗口继续推满
            self._client.zrem(redis_key, str(now_ts))
            return False, int(count)
        return True, int(count) + 1

    def count_prefix(self, prefix: str) -> int:
        return sum(1 for _ in self._client.scan_iter(f"{self._key(prefix)}*"))

    def clear(self) -> None:
        for key in self._client.scan_iter("yuqing:state:*"):
            self._client.delete(key)


_store: StateStore | None = None
_backend = "unknown"
_lock = threading.Lock()


def get_store() -> StateStore:
    """获取状态存储单例（首次调用时按配置决定后端）。"""
    global _store, _backend
    if _store is not None:
        return _store
    with _lock:
        if _store is not None:
            return _store
        url = (getattr(settings, "REDIS_URL", "") or "").strip()
        if url:
            try:
                _store = RedisStateStore(url)
                _backend = "redis"
                logger.info("共享状态后端：Redis", extra={"url": _mask_url(url)})
                return _store
            except Exception as exc:  # noqa: BLE001 - 连不上就降级，不能阻塞启动
                logger.error(
                    "Redis 不可用，验证码与频率限制降级为进程内存储（多实例下会不一致）",
                    extra={"error": str(exc)[:200]},
                )
        _store = MemoryStateStore()
        _backend = "memory"
        logger.info("共享状态后端：进程内（单实例部署）")
        return _store


def backend_name() -> str:
    get_store()
    return _backend


def reset_store() -> None:
    """测试用：清空单例。"""
    global _store, _backend
    with _lock:
        _store = None
        _backend = "unknown"


def _mask_url(url: str) -> str:
    """Redis URL 可能含口令，日志里只保留主机部分。"""
    if "@" not in url:
        return url
    head, tail = url.split("@", 1)
    scheme = head.split("://", 1)[0] if "://" in head else "redis"
    return f"{scheme}://***@{tail}"
