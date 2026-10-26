"""后台任务线程池：导入、造数、聚类、报表、向量化统一在此调度。

单机本地部署采用进程内线程池 + 任务表状态落库（`collect_task` / `analysis_task` / `report_task`），
满足「异步任务 + 进度可查询」的接口契约（FR-004 / FR-019 / FR-036）。
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_pool: ThreadPoolExecutor | None = None
_collect_pool: ThreadPoolExecutor | None = None
_pool_lock = threading.Lock()


def get_pool() -> ThreadPoolExecutor:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(
                max_workers=max(1, settings.TASK_WORKERS),
                thread_name_prefix="yq-task",
            )
        return _pool


def get_collect_pool() -> ThreadPoolExecutor:
    """采集专用线程池（v1.21）：默认单线程串行。

    采集是唯一「打外网」的任务：多个平台并发执行会把出口 IP 的瞬时 QPS 叠加，
    风控概率远高于单平台低频。因此与通用任务池隔离，并默认串行执行。
    """
    global _collect_pool
    with _pool_lock:
        if _collect_pool is None:
            _collect_pool = ThreadPoolExecutor(
                max_workers=max(1, int(settings.COLLECT_MAX_CONCURRENCY)),
                thread_name_prefix="yq-collect",
            )
        return _collect_pool


def submit_collect(fn: Callable[..., None], *args, **kwargs) -> None:
    """提交采集任务到专用串行池；异常只记录日志。"""

    def _runner() -> None:
        try:
            fn(*args, **kwargs)
        except Exception:  # noqa: BLE001 - 采集失败不能拖垮调度器
            logger.exception("采集任务执行失败", extra={"task": getattr(fn, "__name__", str(fn))})

    get_collect_pool().submit(_runner)


def submit(fn: Callable[..., None], *args, **kwargs) -> None:
    """提交后台任务；异常只记录日志，避免影响请求线程。"""

    def _runner() -> None:
        try:
            fn(*args, **kwargs)
        except Exception:  # noqa: BLE001 - 后台任务必须吞掉异常
            logger.exception("后台任务执行失败", extra={"task": getattr(fn, "__name__", str(fn))})

    get_pool().submit(_runner)


def shutdown() -> None:
    global _pool, _collect_pool
    with _pool_lock:
        if _pool is not None:
            _pool.shutdown(wait=False, cancel_futures=True)
            _pool = None
        if _collect_pool is not None:
            _collect_pool.shutdown(wait=False, cancel_futures=True)
            _collect_pool = None
