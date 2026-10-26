"""搜索词计划（v1.21 相关性加固）：让采集跟着词库走，而不是跟着配置常量走。

问题：抓取用 `COLLECT_PROBE_WORDS`（配置里的 13 个通用词），判定用数据库里的
`monitor_negative_word`；两边会漂移——词库里新增「体罚」「就业歧视」时，采集
根本搜不到，等于白配。

做法：把「主体词（含别名） × 启用中的负面词」组合成候选搜索词，按
「历史命中数 → 权重」排序，交给 `BaseAdapter.limited_queries` 按配额截断。
这样词库一改，下一轮采集自动跟着变（受 TTL 缓存约束）。

约束：
  - 只读数据库，不写任何状态；查询失败一律返回空列表，由调用方回落到配置词表；
  - 有 TTL 缓存，避免每轮采集都打库、也避免同一轮内多次展开时重复查询。
"""

from __future__ import annotations

import threading
import time
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import session_scope
from app.models.keyword import MonitorNegativeWord, MonitorSubject

logger = get_logger(__name__)

#: 单条搜索词的长度上限（过长的组合在搜索引擎里几乎等价于噪声）
MAX_QUERY_CHARS = 40
#: 候选搜索词上限（真正发多少由 COLLECT_MAX_QUERIES 决定）
MAX_PLANNED_QUERIES = 30
#: 参与组合的负面词上限
MAX_NEGATIVE_WORDS = 12

_cache: dict[tuple[str, str, int], tuple[float, list[str]]] = {}
_cache_lock = threading.Lock()


def _subject_tokens(row: MonitorSubject) -> list[str]:
    """主体词 + 别名（别名沿用 matcher 的逗号分隔口径）。"""
    tokens = [str(row.word or "").strip()]
    for item in str(row.alias or "").replace("，", ",").split(","):
        token = item.strip()
        if token:
            tokens.append(token)
    return [token for token in dict.fromkeys(tokens) if token]


def _load_candidates(keyword: str) -> tuple[list[str], list[str]]:
    """读取「主体词前缀」与「负面词」，按命中率与权重排序。"""
    with session_scope() as db:
        subjects = db.execute(
            select(MonitorSubject).where(
                MonitorSubject.deleted_at.is_(None), MonitorSubject.is_enabled == 1
            )
        ).scalars().all()
        words = db.execute(
            select(MonitorNegativeWord).where(
                MonitorNegativeWord.deleted_at.is_(None),
                MonitorNegativeWord.is_enabled == 1,
            )
        ).scalars().all()

    bases: list[str] = [keyword]
    for row in subjects:
        tokens = _subject_tokens(row)
        # 主体词或别名与采集关键词有交集时才纳入，避免把无关主体的别名混进来
        if any(token and (token in keyword or keyword in token) for token in tokens):
            bases.extend(tokens)
    bases = [item for item in dict.fromkeys(bases) if item]

    ranked = sorted(
        (
            (str(row.word or "").strip(), int(row.hit_count or 0), float(row.weight or 0))
            for row in words
            if str(row.word or "").strip()
        ),
        key=lambda item: (-item[1], -item[2]),
    )
    return bases, [item[0] for item in ranked[:MAX_NEGATIVE_WORDS]]


def plan_queries(
    keyword: str,
    *,
    platform_code: str = "",
    limit: int | None = None,
) -> list[str]:
    """生成候选搜索词（含主体词本身）；不可用时返回空列表。

    :param keyword: 本轮主体词（通常来自 `COLLECT_KEYWORD`）
    :param platform_code: 适配器编码，仅参与缓存键（后续可按平台差异化排序）
    :param limit: 候选上限，默认 `COLLECT_MAX_QUERIES * 3`（留出截断空间）
    """
    keyword = (keyword or "").strip()
    if not keyword or not settings.COLLECT_QUERY_PLANNER_ENABLED:
        return []
    cap = max(1, min(MAX_PLANNED_QUERIES, int(limit or settings.COLLECT_MAX_QUERIES * 3)))
    key = (keyword, platform_code, cap)

    ttl = max(0, int(settings.COLLECT_QUERY_PLANNER_TTL_SECONDS))
    now_ts = time.time()
    with _cache_lock:
        cached = _cache.get(key)
        if cached is not None and now_ts - cached[0] < ttl:
            return list(cached[1])

    try:
        bases, negatives = _load_candidates(keyword)
    except Exception as exc:  # noqa: BLE001 - 词库不可用必须回落到配置词表
        logger.warning("搜索词计划读取词库失败，回落配置词表", extra={"error": str(exc)})
        return []

    planned: list[str] = [keyword]
    for base in bases:
        for word in negatives:
            query = f"{base} {word}".strip()
            if query in planned or len(query) > MAX_QUERY_CHARS:
                continue
            planned.append(query)
            if len(planned) >= cap:
                break
        if len(planned) >= cap:
            break

    # 词库为空时只剩主体词本身：交给调用方回落到配置探测词（否则召回骤降）
    if len(planned) <= 1:
        return []

    with _cache_lock:
        _cache[key] = (now_ts, list(planned))
    logger.info(
        "搜索词计划已生成",
        extra={
            "keyword": keyword,
            "platform": platform_code,
            "bases": len(bases),
            "negatives": len(negatives),
            "planned": len(planned),
        },
    )
    return planned


def invalidate_plan_cache() -> None:
    """词库变更后立即失效（供关键词管理接口调用，可选）。"""
    with _cache_lock:
        _cache.clear()


def _debug_snapshot() -> dict[str, Any]:  # pragma: no cover - 仅排障用
    with _cache_lock:
        return {f"{k[0]}|{k[1]}": len(v[1]) for k, v in _cache.items()}
