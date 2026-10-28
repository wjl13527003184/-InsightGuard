"""采集接入服务：Excel/CSV 导入、模拟造数、采集适配器（FR-003 ~ FR-006）。

关键约束：
  - 只让负面词入库：未命中「主体词 + 负面词」的行记为 `unmatched`，不入库；
  - 逐行校验，错误精确到行号 + 列名 + 原因（EDGE-002/004）；
  - 超阈值转异步任务，进度可查询（EDGE-001 / NFR-004）；
  - `dedup_hash` 保证幂等，重跑不产生重复数据（EDGE-005）。
"""

from __future__ import annotations

import random
from datetime import timedelta
from typing import Any, Iterable, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.config import settings
from app.core.logging import get_logger
from app.core.timeutil import day_start, now, today
from app.db.session import session_scope
from app.models.keyword import MonitorKeywordRule, MonitorNegativeWord, MonitorSubject
from app.models.post import YuqingSource
from app.models.task import CollectTask
from app.services.ingest_parser import (  # noqa: F401  兼容旧导入路径（collect_service.X）
    ALLOWED_EXT,
    DEFAULT_FIELD_MAP,
    MAX_AUTHOR,
    MAX_TITLE,
    IngestStats,
    RawPost,
    RowError,
    build_rows,
    normalize_platform,
    read_tabular,
    resolve_field_map,
)
from app.services.ingest_pipeline import (  # noqa: F401  兼容旧导入路径（collect_service.X）
    _source_weight,
    build_term_rows,
    index_terms,
    ingest_batch,
)
from app.services.matcher import get_matcher, invalidate_matcher
from app.services.task_error import describe_task_error

logger = get_logger(__name__)

#: 单次事务提交的行数（避免长事务与大内存占用）
CHUNK_SIZE = 200

#: 适配器处于 running 超过该分钟数视为上次异常遗留：允许重跑，并在列表展示为 timeout
RUNNING_TIMEOUT_MINUTES = 30

#: 调度器巡检间隔（分钟）。排期相位必须与它对齐，否则槽位会落在两次巡检之间被跳过。
PATROL_MINUTES = 5


# ---------------------------------------------------------------- 采集适配器协议


class CollectAdapter(Protocol):
    """采集适配器接口（FR-006）：真实实现在 app/services/adapters，此处只约定协议。"""

    code: str

    def fetch(self, params: dict[str, Any]) -> Iterable[RawPost]:  # pragma: no cover - 占位协议
        ...


_ADAPTERS: dict[str, CollectAdapter] = {}

#: 适配器 → 凭据平台（v1.31）：采集侧报告 cookieExpired 时回写对应平台的健康状态。
#: 百度系三个入口共用一份 BAIDU_COOKIE，因此都映射到 baidu。
_CREDENTIAL_OF_ADAPTER: dict[str, str] = {
    "baidu_news": "baidu",
    "tieba": "baidu",
    "zhihu": "baidu",
    "weibo": "weibo",
    "bilibili": "bilibili",
}


def register_adapter(adapter: CollectAdapter) -> None:
    _ADAPTERS[adapter.code] = adapter


def adapter_to_dict(row) -> dict[str, Any]:
    last_status = row.last_status
    if (
        last_status == "running"
        and row.last_run_at
        and (now() - row.last_run_at).total_seconds() >= RUNNING_TIMEOUT_MINUTES * 60
    ):
        # 进程重启或线程异常会留下长期 running；展示为 timeout，避免「看似一直在跑」
        last_status = "timeout"
    return {
        "id": row.id,
        "name": row.name,
        "code": row.code,
        "adapterClass": row.adapter_class,
        "cronExpr": row.cron_expr,
        "isEnabled": bool(row.is_enabled),
        "registered": row.code in _ADAPTERS,
        "lastRunAt": row.last_run_at.strftime("%Y-%m-%d %H:%M:%S") if row.last_run_at else None,
        "lastStatus": last_status,
        # v1.21：最近一轮采集指标（抓取/丢弃/风控/耗时），无记录时为 None
        "lastMetrics": getattr(row, "last_metrics_json", None),
        "note": row.note,
    }


def list_adapters() -> list[dict[str, Any]]:
    from app.models.task import CollectAdapter as CollectAdapterModel

    with session_scope() as db:
        rows = db.execute(
            select(CollectAdapterModel).where(CollectAdapterModel.deleted_at.is_(None))
        ).scalars().all()
        return [adapter_to_dict(row) for row in rows]


def get_adapter_row(db: Session, code: str) -> CollectAdapter | None:
    from app.models.task import CollectAdapter as CollectAdapterModel

    return db.execute(
        select(CollectAdapterModel).where(
            CollectAdapterModel.code == code, CollectAdapterModel.deleted_at.is_(None)
        )
    ).scalar_one_or_none()


def set_adapter_enabled(db: Session, code: str, enabled: bool) -> dict[str, Any]:
    """启用/停用适配器的定时自动采集（v1.9）。仅影响调度器巡检，不影响手动触发。"""
    row = get_adapter_row(db, code)
    if row is None:
        raise E.not_found("采集适配器不存在")
    row.is_enabled = 1 if enabled else 0
    db.commit()
    db.refresh(row)
    return adapter_to_dict(row)


def _cron_plan(cron_expr: str | None) -> tuple[int, int | None]:
    """把调度表达式解析为 (最小间隔分钟, 相位分钟)，v1.24 起支持「固定槽位」。

    支持的写法（只看分钟字段）：
      - `*/N * * * *`   → 每 N 分钟，相位 0（N 能整除 60 时对齐整点/半点）
      - `M * * * *`     → 每小时第 M 分钟
      - `M-N/k * * * *` → 从第 M 分钟起每 k 分钟（如 `10-59/30` = :10 / :40）
      - `M/k * * * *`   → 同上，起始分钟可省略（如 `0/30`）
    相位为 None 表示不约束落点、只按「距上次运行时长」判定；间隔无法整除 60
    （如 `*/45`）时也退化为该口径，避免槽位计算出现 45 + 15 分钟的错位。
    空串与带小时/日期约束的写法按 60 分钟兜底（与 v1.9 口径一致）。
    """
    fields = (cron_expr or "").strip().split()
    if not fields:
        return 60, None
    first = fields[0]
    if "/" in first:
        head, _, step = first.partition("/")
        if not step.isdigit() or int(step) <= 0:
            return 60, None
        interval = int(step)
        start = head.split("-")[0]
        phase = int(start) if start.isdigit() else 0
    elif first.isdigit() and 0 <= int(first) < 60:
        interval, phase = 60, int(first)
    else:
        return 60, None
    if interval > 60 or 60 % interval != 0:
        return interval, None
    return interval, phase % interval


def _last_slot(current, interval: int, phase: int):
    """`current` 之前（含）最近的一个排期槽位时间；仅在间隔整除 60 时使用。"""
    base = current.replace(second=0, microsecond=0)
    return base - timedelta(minutes=(base.minute - phase) % interval)


def _adapter_is_due(row) -> bool:
    """判断适配器是否到期可跑：启用 + 已注册 + 上一轮已结束 + 本槽位还没跑过。

    v1.24：cron 带相位时按「槽位」判定，而不是「距上次运行 ≥ 间隔」——若上一次
    落在 10:12（巡检延迟），11:10 的槽位仍然会跑，不会逐轮漂移；巡检错过槽位时
    由下一个巡检周期补跑（`last_run_at` 仍早于该槽位）。
    """
    if not row.is_enabled or row.code not in _ADAPTERS:
        return False
    current = now()
    if row.last_status == "running" and row.last_run_at:
        # 防重叠：进行中且未超时则跳过；超时视为上次异常遗留，允许重跑
        if (current - row.last_run_at).total_seconds() < RUNNING_TIMEOUT_MINUTES * 60:
            return False
    if row.last_run_at is None:
        # 首次运行不等槽位（否则登记后要空等近一小时）；串行池 + 抖动保证不并发
        return True
    interval, phase = _cron_plan(row.cron_expr)
    if phase is None:
        return (current - row.last_run_at).total_seconds() >= interval * 60
    return row.last_run_at < _last_slot(current, interval, phase)


def due_adapter_codes() -> list[str]:
    """返回本轮到期需要执行的适配器编码（供调度器巡检调用）。"""
    from app.models.task import CollectAdapter as CollectAdapterModel

    with session_scope() as db:
        rows = db.execute(
            select(CollectAdapterModel).where(
                CollectAdapterModel.deleted_at.is_(None), CollectAdapterModel.is_enabled == 1
            )
        ).scalars().all()
        return [row.code for row in rows if _adapter_is_due(row)]


def create_adapter_run_task(db: Session, code: str, *, operator_id: int | None = None) -> dict[str, Any]:
    """手动触发采集：只登记任务并投递到采集线程池，立即返回（NFR-004）。

    v1.33 修复：此前接口在请求内同步跑完「抓取 + 详情补全 + LLM 复核 + 入库」，
    单次请求可达数十秒；反代默认 30~60s 超时后前端显示失败，而后台仍在写库
    （假失败真入库），并长期占用 worker。

    现在只做「校验 + 建任务 + 投递」，抓取由 `run_adapter_task` 在采集专用
    串行池中执行，前端用 `GET /collect/tasks/{id}` 轮询进度。
    """
    if _ADAPTERS.get(code) is None:
        return {
            "code": code,
            "started": False,
            "message": "该适配器尚未实现真实抓取，仅登记占位",
        }
    row = get_adapter_row(db, code)
    if row is None:
        return {"code": code, "started": False, "message": "适配器不存在"}
    if row.last_status == "running" and row.last_run_at and \
            (now() - row.last_run_at).total_seconds() < RUNNING_TIMEOUT_MINUTES * 60:
        return {"code": code, "started": False, "message": "上一次运行尚未结束，跳过"}

    task = CollectTask(
        type="adapter",
        total=0,
        status="queued",
        operator_id=operator_id,
        param_json={"code": code},
        started_at=now(),
    )
    db.add(task)
    db.flush()
    task_id = task.id
    db.commit()  # 后台线程使用独立会话，需先可见

    from app.tasks import executor

    executor.submit_collect(run_adapter_task, code, task_id=task_id)
    return {
        "code": code,
        "started": True,
        "async": True,
        "taskId": task_id,
        "status": "queued",
        "message": "采集任务已提交，正在后台执行",
    }


def _update_run_task(task_id: int | None, **fields: Any) -> None:
    """更新手动触发任务的状态（task_id 为空表示调度器触发，无需回写）。"""
    if task_id is None:
        return
    try:
        with session_scope() as db:
            task = db.get(CollectTask, task_id)
            if task is None:
                return
            for key, value in fields.items():
                setattr(task, key, value)
            db.commit()
    except Exception:  # noqa: BLE001 - 状态回写失败不能影响采集本身
        logger.exception("采集任务状态回写失败", extra={"taskId": task_id})


def _finalize_run_task(task_id: int | None) -> None:
    """收尾：只补 finished_at，不覆盖入库阶段已写好的 success/partial/skipped。"""
    if task_id is None:
        return
    try:
        with session_scope() as db:
            task = db.get(CollectTask, task_id)
            if task is None:
                return
            if task.status in {"queued", "running"}:
                task.status = "success"
            task.finished_at = task.finished_at or now()
            db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("采集任务收尾失败", extra={"taskId": task_id})


def run_adapter_task(code: str, *, task_id: int | None = None) -> dict[str, Any]:
    """采集线程池中执行一次适配器采集，并回写 last_run_at / last_status。

    `task_id`：手动触发时预先登记的 `collect_task` 行；调度器触发时为 None。
    """
    with session_scope() as db:
        row = get_adapter_row(db, code)
        if row is None:
            _update_run_task(task_id, status="failed", error_msg="适配器不存在", finished_at=now())
            return {"code": code, "started": False, "message": "适配器不存在"}
        if row.last_status == "running" and row.last_run_at and \
                (now() - row.last_run_at).total_seconds() < RUNNING_TIMEOUT_MINUTES * 60:
            _update_run_task(
                task_id, status="skipped", error_msg="上一次运行尚未结束，跳过", finished_at=now()
            )
            return {"code": code, "started": False, "message": "上一次运行尚未结束，跳过"}
        row.last_run_at = now()
        row.last_status = "running"
        db.commit()
    _update_run_task(task_id, status="running", started_at=now())
    try:
        result = submit_adapter_fetch(code, task_id=task_id)
        if result.get("cookieExpired"):
            # 凭据失效属可修复的配置问题：标 failed 让前端红标提示更新 Cookie，
            # 否则会显示「success 但 0 条」，把可诊断问题伪装成正常空结果。
            status = "failed"
        elif result.get("started"):
            status = "success"
        else:
            status = "skipped"
    except Exception as exc:  # noqa: BLE001 - 调度执行失败必须留痕且不能拖垮调度器
        logger.exception("适配器定时采集失败", extra={"adapter": code})
        with session_scope() as db:
            row = get_adapter_row(db, code)
            if row is not None:
                row.last_status = "failed"
                db.commit()
        _update_run_task(task_id, status="failed", error_msg=str(exc)[:500], finished_at=now())
        return {"code": code, "started": False, "message": str(exc)[:200]}
    with session_scope() as db:
        row = get_adapter_row(db, code)
        if row is not None:
            row.last_status = status
            db.commit()
    if result.get("cookieExpired"):
        _update_run_task(
            task_id,
            status="failed",
            error_msg="登录凭据已失效，请在采集凭据中更新 Cookie 后重试",
            finished_at=now(),
        )
    else:
        _finalize_run_task(task_id)
    return result


# ---------------------------------------------------------------- 任务编排


def _load_platform_map(db: Session) -> dict[str, str]:
    """平台编码 → 中文名映射，供导入归一化与权重查询使用。"""
    rows = db.execute(
        select(YuqingSource.code, YuqingSource.name).where(YuqingSource.deleted_at.is_(None))
    ).all()
    return {code: name for code, name in rows}


def create_import_task(
    db: Session,
    *,
    file_bytes: bytes,
    file_name: str,
    field_mapping: dict[str, str] | None,
    operator_id: int | None,
    dry_run: bool = False,
    idempotent_key: str | None = None,
    sense_level: int | None = None,
) -> CollectTask:
    """创建导入任务：小文件同步处理，大文件转异步（EDGE-001）。"""
    size_mb = len(file_bytes) / 1024 / 1024
    if size_mb > settings.IMPORT_MAX_FILE_MB:
        raise E.file_too_large(
            f"文件 {size_mb:.1f}MB 超过上限 {settings.IMPORT_MAX_FILE_MB}MB，请拆分后重传"
        )

    if idempotent_key:
        exists = db.execute(
            select(CollectTask).where(CollectTask.idempotent_key == idempotent_key)
        ).scalar_one_or_none()
        if exists is not None:
            return exists

    headers, rows = read_tabular(file_bytes, file_name)
    if len(rows) > settings.IMPORT_MAX_ROWS:
        raise E.file_too_large(f"数据行数 {len(rows)} 超过上限 {settings.IMPORT_MAX_ROWS}，请拆分后重传")
    mapping = resolve_field_map(headers, field_mapping)
    posts, errors = build_rows(rows, mapping, _load_platform_map(db))

    if dry_run:
        task = CollectTask(
            type="import", file_name=file_name, total=len(rows) + len(errors),
            success=0, failed=len(errors), processed=len(rows) + len(errors),
            status="success" if not errors else "partial",
            error_detail=[item.as_dict() for item in errors[:500]],
            operator_id=operator_id,
            param_json={"dryRun": True, "mapping": mapping},
            finished_at=now(),
        )
        db.add(task)
        db.flush()
        return task

    task = CollectTask(
        type="import",
        file_name=file_name,
        total=len(rows) + len(errors),
        failed=len(errors),
        status="queued",
        error_detail=[item.as_dict() for item in errors[:500]] or None,
        idempotent_key=idempotent_key,
        operator_id=operator_id,
        param_json={"mapping": mapping, "fileName": file_name},
    )
    db.add(task)
    db.flush()
    # 后台/子会话需要先能看到任务行，因此这里先提交（否则子会话读不到任务，状态会一直停留在 queued）
    db.commit()

    if len(posts) <= settings.IMPORT_ASYNC_THRESHOLD_ROWS:
        run_import_task(task.id, posts, sense_level)
    else:
        from app.tasks import executor

        executor.submit(run_import_task, task.id, posts, sense_level)
    db.refresh(task)
    return task


def run_import_task(task_id: int, posts: list[RawPost], sense_level: int | None = None) -> None:
    """执行导入（可被同步调用或后台线程调用）。"""
    with session_scope() as db:
        task = db.get(CollectTask, task_id)
        if task is None:
            return
        task.status = "running"
        task.started_at = now()
        db.commit()

        matcher = get_matcher(db, sense_level)
        stats = IngestStats()
        llm_left = settings.INGEST_LLM_MAX_PER_TASK
        try:
            for start in range(0, len(posts), CHUNK_SIZE):
                chunk = posts[start:start + CHUNK_SIZE]
                used_before = stats.llm_used
                ingest_batch(db, chunk, matcher=matcher, task=task, stats=stats, llm_budget=llm_left)
                llm_left = max(0, llm_left - (stats.llm_used - used_before))
                task.processed = min(task.total, (task.processed or 0) + len(chunk))
                task.success = stats.inserted
                task.failed = (len(task.error_detail or []) or 0) + 0
                db.commit()
            task.success = stats.inserted
            task.failed = len(task.error_detail or [])
            task.unmatched = stats.unmatched
            task.processed = task.total
            task.status = "partial" if (task.failed or stats.unmatched) else "success"
            ext = dict(task.ext_json or {})
            ext.update({
                "duplicated": stats.duplicated,
                "skipped": stats.skipped,
                "alerts": stats.alerts,
                "llmReviewed": stats.llm_used,
            })
            task.ext_json = ext
            task.finished_at = now()
            logger.info(
                "导入任务完成",
                extra={
                    "taskId": task_id,
                    "total": task.total,
                    "success": stats.inserted,
                    "unmatched": stats.unmatched,
                    "duplicated": stats.duplicated,
                    "alerts": stats.alerts,
                },
            )
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            task = db.get(CollectTask, task_id)
            if task is not None:
                task.status = "failed"
                task.error_msg = describe_task_error(exc, kind="数据导入")
                task.finished_at = now()
                db.commit()
            logger.exception("导入任务失败", extra={"taskId": task_id})
            raise


def _filter_adapter_posts(posts: list[RawPost]) -> tuple[list[RawPost], int, int]:
    """采集结果入库前的两道过滤，返回 (保留, 无发布时间丢弃数, 过期丢弃数)。

    1. **发布时间必填**：采集数据缺发布时间时入库会被兜底成采集时间，导致详情页
       「发布时间 = 入库时间」，趋势与预警口径同时被污染。采集适配器宁缺勿错，
       没有真实发布时间就不入库（导入数据不受此限制，CSV 里没有时间列属正常）。
    2. **新鲜度上限**：搜索入口普遍混入多年前旧帖（实测百度搜出 2022 年微博、
       微博综合排序返回 2013 年内容），旧帖入库会把早已平息的争议重新推成预警。
    """
    limit = int(settings.COLLECT_MAX_AGE_DAYS)
    threshold = now() - timedelta(days=limit) if limit > 0 else None
    kept: list[RawPost] = []
    dropped_no_time = 0
    dropped_stale = 0
    for post in posts:
        if post.publish_time is None:
            dropped_no_time += 1
            continue
        if threshold is not None and post.publish_time < threshold:
            dropped_stale += 1
            continue
        kept.append(post)
    return kept, dropped_no_time, dropped_stale


def _subject_words(db: Session) -> list[str]:
    """启用中的主体词 + 别名，用于采集侧粗筛（一次查询，供全批复用）。"""
    rows = db.execute(
        select(MonitorSubject).where(
            MonitorSubject.deleted_at.is_(None), MonitorSubject.is_enabled == 1
        )
    ).scalars().all()
    words: list[str] = []
    for row in rows:
        words.append(str(row.word or "").strip())
        words.extend(
            item.strip()
            for item in str(row.alias or "").replace("，", ",").split(",")
            if item.strip()
        )
    return [word for word in dict.fromkeys(words) if word]


def _prefilter_posts(posts: list[RawPost]) -> tuple[list[RawPost], int]:
    """采集侧粗筛：标题与正文都不含任何主体词/别名 → 记为无关条目。

    默认只统计不丢弃（`COLLECT_PREFILTER_STRICT=False`）：搜索结果里确实存在
    「只说学校不说全名」的讨论，直接丢会误砍召回；先观察比例，再决定是否开启。
    主体词表为空时不做任何判定（避免配置缺失导致全量丢弃）。
    """
    try:
        with session_scope() as db:
            words = _subject_words(db)
    except Exception:  # noqa: BLE001 - 粗筛失败不能影响入库
        logger.warning("采集侧粗筛跳过（主体词读取失败）")
        return posts, 0
    if not words:
        return posts, 0
    strict = bool(settings.COLLECT_PREFILTER_STRICT)
    kept: list[RawPost] = []
    irrelevant = 0
    for post in posts:
        text = f"{post.title or ''} {post.content or ''}"
        if any(word in text for word in words):
            kept.append(post)
            continue
        irrelevant += 1
        if not strict:
            kept.append(post)
    return kept, irrelevant


def _save_adapter_metrics(adapter_code: str, snapshot: dict[str, Any]) -> None:
    """把本轮指标写回 collect_adapter.last_metrics_json（失败只告警，不影响入库）。"""
    if not snapshot:
        return
    try:
        with session_scope() as db:
            row = get_adapter_row(db, adapter_code)
            if row is not None:
                row.last_metrics_json = snapshot
    except Exception:  # noqa: BLE001 - 指标属可观测性增强，不能拖垮采集主链路
        logger.warning("采集指标回写失败（不影响入库）", extra={"adapter": adapter_code})


def _persist_adapter_accounts(adapter, adapter_code: str) -> int:
    """适配器发现的「信源」幂等落库（当前仅微信账号）。

    适配器只暴露 `pop_accounts()`，不直接写库，便于离线单测；这里任何异常
    只记日志并返回 0，**绝不影响舆情入库主链路**（与「采集失败不阻塞入库」同原则）。
    """
    drain = getattr(adapter, "pop_accounts", None)
    if not callable(drain):
        return 0
    try:
        rows = drain() or []
    except Exception:  # noqa: BLE001 - 采集信源异常不能拖垮采集任务
        logger.exception("读取采集信源失败", extra={"adapter": adapter_code})
        return 0
    if not rows:
        return 0
    try:
        from app.services.wechat_account_service import upsert_accounts

        with session_scope() as db:
            return upsert_accounts(db, rows)
    except Exception:  # noqa: BLE001
        logger.exception("采集信源落库失败（不影响舆情入库）", extra={"adapter": adapter_code})
        return 0


def submit_adapter_fetch(
    adapter_code: str,
    params: dict[str, Any] | None = None,
    *,
    task_id: int | None = None,
) -> dict[str, Any]:
    """触发一次采集适配器抓取并入库（真实抓取见 app.services.adapters）。

    `task_id`：手动触发时复用它预先登记的 `collect_task` 行，避免一次手动采集
    在任务列表里出现「queued 空行 + running 实况行」两条记录。
    """
    adapter = _ADAPTERS.get(adapter_code)
    if adapter is None:
        _update_run_task(
            task_id, status="skipped", error_msg="该适配器尚未实现真实抓取", finished_at=now()
        )
        return {
            "code": adapter_code,
            "started": False,
            "message": "该适配器尚未实现真实抓取，仅登记占位",
        }
    posts = list(adapter.fetch(params or {}))
    cookie_expired = bool(getattr(adapter, "cookie_expired", False))
    if cookie_expired:
        # v1.31：采集侧已确认登录态失效，立即把凭据健康标红（不必等下一轮定时探测）
        credential_code = _CREDENTIAL_OF_ADAPTER.get(adapter_code)
        if credential_code:
            from app.services import cookie_health_service

            cookie_health_service.mark_from_collect(
                credential_code,
                f"{adapter.name} 采集时报告登录态失效，请在 backend/.env 更新对应 Cookie",
            )
    accounts_saved = _persist_adapter_accounts(adapter, adapter_code)
    fetched_raw = len(posts)

    # v1.22：按需进详情页补正文（默认关闭；失败只告警，不影响入库）
    enriched = 0
    detail_budget = 0
    budget_fn = getattr(adapter, "detail_budget", None)
    if callable(budget_fn) and posts:
        try:
            detail_budget = int(budget_fn(params or {}) or 0)
        except Exception:  # noqa: BLE001
            detail_budget = 0
    enrich_fn = getattr(adapter, "enrich_posts", None)
    if detail_budget > 0 and callable(enrich_fn):
        try:
            enriched = int(enrich_fn(posts, detail_budget) or 0)
            logger.info(
                "详情页补全完成",
                extra={"adapter": adapter_code, "budget": detail_budget, "enriched": enriched},
            )
        except Exception:  # noqa: BLE001 - 补全属增强能力，不能拖垮采集
            logger.warning("详情页补全失败（不影响入库）", extra={"adapter": adapter_code})
    # v1.21：适配器自带运行指标（请求数/风控/耗时），无则给一份空快照
    metrics_obj = getattr(adapter, "metrics", None)
    snapshot: dict[str, Any] = (
        metrics_obj.as_dict() if hasattr(metrics_obj, "as_dict")
        else {"adapter": adapter_code, "requests": 0, "blocked": 0, "durationMs": 0}
    )
    snapshot.update({"adapter": adapter_code, "fetched": fetched_raw})

    posts, skipped_irrelevant = _prefilter_posts(posts)
    posts, skipped_no_time, skipped_stale = _filter_adapter_posts(posts)
    snapshot.update({
        "skippedIrrelevant": skipped_irrelevant,
        "skippedNoTime": skipped_no_time,
        "skippedStale": skipped_stale,
        "enriched": enriched,
    })
    if skipped_no_time or skipped_stale or skipped_irrelevant:
        logger.info(
            "采集结果入库前过滤",
            extra={
                "adapter": adapter_code,
                "fetchedRaw": fetched_raw,
                "skippedIrrelevant": skipped_irrelevant,
                "skippedNoTime": skipped_no_time,
                "skippedStale": skipped_stale,
            },
        )
    skip_total = skipped_no_time + skipped_stale + skipped_irrelevant
    if not posts:
        _save_adapter_metrics(adapter_code, snapshot)
        _update_run_task(
            task_id,
            total=fetched_raw,
            status="failed" if cookie_expired else "success",
            error_msg="登录凭据已失效，请在采集凭据中更新 Cookie 后重试" if cookie_expired else None,
            finished_at=now(),
        )
        return {
            "code": adapter_code,
            "started": True,
            "fetched": fetched_raw,
            "accounts": accounts_saved,
            "skippedNoTime": skipped_no_time,
            "skippedStale": skipped_stale,
            "skippedIrrelevant": skipped_irrelevant,
            "enriched": enriched,
            "cookieExpired": cookie_expired,
            "metrics": snapshot,
        }

    with session_scope() as db:
        task = None
        if task_id is not None:
            task = db.get(CollectTask, task_id)
        if task is None:
            task = CollectTask(type="adapter", total=len(posts), status="running", started_at=now())
            db.add(task)
        task.total = len(posts)
        task.status = "running"
        task.started_at = task.started_at or now()
        db.flush()
        run_task_id = task.id
        matcher = get_matcher(db)
        stats = ingest_batch(db, posts, matcher=matcher, task=task)
        task.success = stats.inserted
        task.unmatched = stats.unmatched
        task.processed = task.total
        task.status = "success" if not stats.failed else "partial"
        task.finished_at = now()
        task.ext_json = {
            **(task.ext_json or {}),
            "fetched": fetched_raw,
            "duplicated": stats.duplicated,
            "alerts": stats.alerts,
            "skipped": skip_total,
            "enriched": enriched,
            "cookieExpired": cookie_expired,
            "metrics": snapshot,
        }
    snapshot.update({
        "fetched": fetched_raw,
        "ingested": stats.inserted,
        "unmatched": stats.unmatched,
        "duplicated": stats.duplicated,
        "alerts": stats.alerts,
    })
    _save_adapter_metrics(adapter_code, snapshot)
    # v1.9：返回入库/过滤明细，前端提示不再只显示抓取数（避免「抓了 314 条却没数据」的困惑）
    return {
        "code": adapter_code,
        "started": True,
        "taskId": run_task_id,
        "fetched": fetched_raw,
        "accounts": accounts_saved,
        "ingested": stats.inserted,
        "unmatched": stats.unmatched,
        "duplicated": stats.duplicated,
        "alerts": stats.alerts,
        "skippedNoTime": skipped_no_time,
        "skippedStale": skipped_stale,
        "skippedIrrelevant": skipped_irrelevant,
        "enriched": enriched,
        "cookieExpired": cookie_expired,
        "metrics": snapshot,
    }


# ---------------------------------------------------------------- 模拟造数

POSITIVE_TEMPLATES = [
    "今天{subject}新出的套餐味道不错，性价比挺高",
    "{subject}最近改善了排队流程，体验确实有提升，好评",
    "{subject}工作人员态度很好，问题当天就解决了，感谢",
    "关于{subject}的说明看到了，处理得挺及时，已解决",
]
NEGATIVE_TEMPLATES = [
    "{subject}{word}，希望学校能管一管，别一直装作没看到",
    "又是{subject}{word}，已经不是第一次了，真的无语",
    "{subject}{word}，已经在多个平台曝光了，请尽快处理",
    "同学们都在讨论{subject}{word}这件事，感觉越来越严重",
    "{subject}{word}，投诉了三天没有任何回应，太失望了",
    "曝光一下{subject}{word}，希望引起重视，不解决就继续向上反映",
]
#: 造数用的平台轮转表：只用「采集/检索链路能产出」的平台。
#: 此前含 `campus_wall`（校园墙，无任何采集入口），造出来的数据会让「来源平台」
#: 筛选多出一个只能靠造数维持的选项。
PLATFORM_CYCLE = ["weibo", "tieba", "xiaohongshu", "zhihu", "bilibili", "baidu_news"]
AUTHORS = ["匿名同学", "深大观察", "校园小喇叭", "后勤监督员", "南山区热心市民", "住校生小李", "热心师兄", "校媒记者"]


def create_generate_task(
    db: Session,
    *,
    count: int,
    operator_id: int | None,
    day_span: int = 7,
    platform_ratio: dict[str, float] | None = None,
    negative_ratio: float = 0.7,
    subject_id: int | None = None,
    synchronous: bool = False,
) -> CollectTask:
    """模拟数据生成任务（FR-005）：用于演示与验收，可复现（固定随机种子）。"""
    if count <= 0 or count > 50000:
        raise E.param_invalid("生成条数需在 1 ~ 50000 之间")
    day_span = max(1, min(90, int(day_span)))
    negative_ratio = max(0.0, min(1.0, float(negative_ratio)))
    if subject_id:
        subject = db.get(MonitorSubject, subject_id)
        if subject is None or subject.deleted_at is not None:
            raise E.not_found("主体词不存在")

    task = CollectTask(
        type="generate",
        file_name=f"模拟数据_{count}条",
        total=count,
        status="queued",
        operator_id=operator_id,
        param_json={
            "count": count, "daySpan": day_span, "negativeRatio": negative_ratio,
            "subjectId": subject_id,
        },
    )
    db.add(task)
    db.flush()
    task_id = task.id
    db.commit()

    if synchronous or count <= settings.IMPORT_ASYNC_THRESHOLD_ROWS:
        run_generate_task(task_id)
    else:
        from app.tasks import executor

        executor.submit(run_generate_task, task_id)
    db.refresh(task)
    return task


def _subject_pool(db: Session, subject_id: int | None) -> list[dict[str, Any]]:
    stmt = select(MonitorSubject).where(
        MonitorSubject.deleted_at.is_(None), MonitorSubject.is_enabled == 1
    )
    if subject_id:
        stmt = stmt.where(MonitorSubject.id == subject_id)
    rows = list(db.execute(stmt).scalars())
    pool = []
    for row in rows:
        words = db.execute(
            select(MonitorNegativeWord.word)
            .join(
                MonitorKeywordRule,
                MonitorKeywordRule.negative_word_id == MonitorNegativeWord.id,
            )
            .where(
                MonitorKeywordRule.subject_id == row.id,
                MonitorKeywordRule.deleted_at.is_(None),
                MonitorNegativeWord.deleted_at.is_(None),
                MonitorNegativeWord.is_enabled == 1,
            )
        ).scalars().all()
        if words:
            pool.append({"id": row.id, "word": row.word, "negativeWords": list(words)})
    return pool


def generate_posts(db: Session, count: int, day_span: int, negative_ratio: float,
                   subject_id: int | None = None, batch: int = 0) -> list[RawPost]:
    """生成模拟数据。`batch` 为批次号（任务 ID），使不同批次内容互不重复，
    同一批次内仍使用固定种子以保证可复现。"""
    pool = _subject_pool(db, subject_id)
    if not pool:
        raise E.param_invalid("请先配置主体词与负面触发词（系统管理 → 关键词设置）")

    rng = random.Random(20261012 + int(batch))
    posts: list[RawPost] = []
    base_day = today()
    for index in range(count):
        subject = rng.choice(pool)
        is_negative = rng.random() < negative_ratio
        publish_time = day_start(base_day - timedelta(days=rng.randint(0, day_span - 1))) + timedelta(
            hours=rng.randint(7, 23), minutes=rng.randint(0, 59)
        )
        platform = rng.choice(PLATFORM_CYCLE)
        author = rng.choice(AUTHORS)
        if is_negative:
            word = rng.choice(subject["negativeWords"])
            template = rng.choice(NEGATIVE_TEMPLATES)
            content = template.format(subject=subject["word"], word=word)
            title = f"{subject['word']}相关讨论 #{batch}-{index + 1}"
        else:
            content = rng.choice(POSITIVE_TEMPLATES).format(subject=subject["word"])
            title = f"{subject['word']}反馈 #{batch}-{index + 1}"
        posts.append(
            RawPost(
                title=title,
                content=content,
                author=author,
                author_id=author,
                platform_code=platform,
                url=f"https://example.com/{platform}/{rng.randint(100000, 999999)}",
                publish_time=publish_time,
                likes=rng.randint(0, 2000),
                comments=rng.randint(0, 500),
                shares=rng.randint(0, 300),
                row_no=index + 1,
            )
        )
    return posts


def run_generate_task(task_id: int) -> None:
    with session_scope() as db:
        task = db.get(CollectTask, task_id)
        if task is None:
            return
        params = task.param_json or {}
        task.status = "running"
        task.started_at = now()
        db.commit()
        try:
            posts = generate_posts(
                db,
                count=int(params.get("count", 100)),
                day_span=int(params.get("daySpan", 7)),
                negative_ratio=float(params.get("negativeRatio", 0.7)),
                subject_id=params.get("subjectId"),
                batch=task_id,
            )
            matcher = get_matcher(db)
            stats = IngestStats()
            llm_left = settings.INGEST_LLM_MAX_PER_TASK
            for start in range(0, len(posts), CHUNK_SIZE):
                chunk = posts[start:start + CHUNK_SIZE]
                used_before = stats.llm_used
                ingest_batch(db, chunk, matcher=matcher, task=task, stats=stats, llm_budget=llm_left)
                llm_left = max(0, llm_left - (stats.llm_used - used_before))
                task.processed = min(task.total, (task.processed or 0) + len(chunk))
                db.commit()
            task.success = stats.inserted
            task.unmatched = stats.unmatched
            task.processed = task.total
            task.status = "success"
            task.ext_json = {
                "duplicated": stats.duplicated,
                "alerts": stats.alerts,
                "llmReviewed": stats.llm_used,
            }
            task.finished_at = now()
            invalidate_matcher()
            logger.info(
                "模拟造数完成",
                extra={"taskId": task_id, "inserted": stats.inserted, "unmatched": stats.unmatched, "alerts": stats.alerts},
            )
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            task = db.get(CollectTask, task_id)
            if task is not None:
                task.status = "failed"
                task.error_msg = describe_task_error(exc, kind="模拟造数")
                task.finished_at = now()
                db.commit()
            logger.exception("模拟造数失败", extra={"taskId": task_id})
            raise


# ---------------------------------------------------------------- 任务查询


def task_to_dict(task: CollectTask) -> dict[str, Any]:
    progress = 0
    if task.total:
        progress = int(min(100, (task.processed or 0) * 100 / task.total))
    ext = task.ext_json or {}
    return {
        "id": task.id,
        "type": task.type,
        "fileName": task.file_name,
        "filePath": task.file_path,
        "total": task.total,
        "success": task.success,
        "failed": task.failed,
        "unmatched": task.unmatched,
        "duplicated": int(ext.get("duplicated", 0)),
        "skipped": int(ext.get("skipped", 0)),
        "alerts": int(ext.get("alerts", 0)),
        "fetched": int(ext.get("fetched", task.total or 0)),
        "cookieExpired": bool(ext.get("cookieExpired", False)),
        "metrics": ext.get("metrics") or {},
        "processed": task.processed,
        "progress": progress,
        "status": task.status,
        "errorMsg": task.error_msg,
        "errorDetail": task.error_detail or [],
        "param": task.param_json,
        "operatorId": task.operator_id,
        "startedAt": task.started_at.strftime("%Y-%m-%d %H:%M:%S") if task.started_at else None,
        "finishedAt": task.finished_at.strftime("%Y-%m-%d %H:%M:%S") if task.finished_at else None,
        "createdAt": task.created_at.strftime("%Y-%m-%d %H:%M:%S") if task.created_at else None,
    }


def get_task(db: Session, task_id: int) -> CollectTask:
    row = db.get(CollectTask, task_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("采集任务不存在")
    return row


def list_tasks(
    db: Session, *, type_: str | None = None, status: str | None = None,
    page: int = 1, page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(CollectTask).where(CollectTask.deleted_at.is_(None))
    if type_:
        stmt = stmt.where(CollectTask.type == type_)
    if status:
        stmt = stmt.where(CollectTask.status == status)
    from sqlalchemy import func

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(CollectTask.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return [task_to_dict(row) for row in rows], int(total)


def errors_csv(task: CollectTask) -> bytes:
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["行号", "列名", "原因", "原始值"])
    for item in task.error_detail or []:
        writer.writerow([item.get("row"), item.get("column"), item.get("reason"), item.get("value")])
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")
