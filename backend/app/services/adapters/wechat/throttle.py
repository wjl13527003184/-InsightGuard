"""微信通道频控（v1.18）→ v1.21 起统一收敛到 `app.services.adapters.rate_limit`。

保留本模块只为兼容既有导入路径（微信适配器、单测、探针脚本）；实现不再重复，
避免「微信一套、其它平台另一套」的参数漂移。
"""

from __future__ import annotations

from app.services.adapters.rate_limit import (  # noqa: F401
    BLOCK_MARKERS,
    BLOCKED,
    FATAL,
    OK,
    RETRY,
    RETRYABLE_STATUS,
    Cooldown,
    GateBusy,
    GlobalGate,
    Quota,
    TokenBucket,
    classify_response,
    global_gate,
    looks_blocked,
    max_attempts,
    retry_delay,
)

__all__ = [
    "BLOCKED",
    "BLOCK_MARKERS",
    "FATAL",
    "OK",
    "RETRY",
    "RETRYABLE_STATUS",
    "Cooldown",
    "GateBusy",
    "GlobalGate",
    "Quota",
    "TokenBucket",
    "classify_response",
    "global_gate",
    "looks_blocked",
    "max_attempts",
    "retry_delay",
]
