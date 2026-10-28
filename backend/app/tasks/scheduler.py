"""定时任务调度（NFR-004 / R-19 / FR-042）。

- 每 N 分钟：物化 `yuqing_stat_daily` 并清空看板缓存；
- 每 30 分钟：补齐缺失的语义向量；
- 每小时：刷新关键词命中计数、清理过期报表文件；
- 每日 02:30：重建近 7 天事件的传播图；
- 每日 03:10：清理超过保留期的操作日志。
"""

from __future__ import annotations

import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from typing import Any, Callable

from apscheduler.schedulers.background import BackgroundScheduler

from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import session_scope

logger = get_logger(__name__)

_scheduler: BackgroundScheduler | None = None

#: 各 job 的运行态（最近一次开始/结束时间、状态、失败原因），供 `job_status()` 与运维排查
_JOB_STATE: dict[str, dict[str, Any]] = {}
_JOB_STATE_LOCK = threading.Lock()

#: 单次执行的超时（秒）。未列出的 job 取 `settings.TASK_JOB_TIMEOUT_SECONDS`。
_JOB_TIMEOUTS: dict[str, int] = {
    "materialize_stats": 120,
    "backfill_embeddings": 600,
    "run_due_adapters": 120,
    "rebuild_propagation": 900,
}


def _record_job(name: str, **fields: Any) -> None:
    with _JOB_STATE_LOCK:
        state = _JOB_STATE.setdefault(name, {})
        state.update(fields)
        state["updatedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")


def run_job(name: str, fn: Callable[[], None], *, retries: int | None = None) -> None:
    """统一 job 执行壳：超时兜底 + 有限重试 + 运行态可观测。

    背景：8 个 job 统一 `max_instances=1, coalesce=True`，一旦某个 job 卡住，
    该 job 会**永久不再触发**且只留一条无告警的日志，只能靠 `fix_stuck_tasks.py`
    人工兜底。
    """
    timeout = int(_JOB_TIMEOUTS.get(name, settings.TASK_JOB_TIMEOUT_SECONDS))
    max_retry = max(0, settings.TASK_JOB_MAX_RETRY if retries is None else retries)
    started = time.monotonic()
    last_error = ""

    for attempt in range(1, max_retry + 2):
        _record_job(name, status="running", attempt=attempt, lastError=last_error or None,
                    startedAt=time.strftime("%Y-%m-%d %H:%M:%S"),
                    timeoutSeconds=timeout)
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"yq-job-{name}")
        future = pool.submit(fn)
        try:
            future.result(timeout=timeout)
        except FuturesTimeout:
            # 线程无法安全强杀：记录超时并释放调度槽位，让下一轮仍能触发
            last_error = f"执行超时（>{timeout}s）"
            logger.error("定时任务超时", extra={"job": name, "timeout": timeout, "attempt": attempt})
            pool.shutdown(wait=False)
            _record_job(name, status="timeout", lastError=last_error,
                        costMs=int((time.monotonic() - started) * 1000))
            return
        except Exception as exc:  # noqa: BLE001 - job 失败不能拖垮调度器
            last_error = str(exc)[:300]
            logger.exception("定时任务失败", extra={"job": name, "attempt": attempt})
        else:
            pool.shutdown(wait=False)
            _record_job(name, status="success", lastError=None,
                        costMs=int((time.monotonic() - started) * 1000))
            return
        pool.shutdown(wait=False)
        if attempt <= max_retry:
            time.sleep(min(2.0 * attempt, 5.0))

    _record_job(name, status="failed", lastError=last_error,
                costMs=int((time.monotonic() - started) * 1000))


def _job(name: str, fn: Callable[[], None]) -> Callable[[], None]:
    """把业务函数包成带超时/重试/状态的调度入口。"""
    return lambda: run_job(name, fn)


def _materialize() -> None:
    from app.services import dashboard_service

    with session_scope() as db:
        dashboard_service.materialize_stats(db, days=30)
    dashboard_service.clear_cache()


def _backfill_embeddings() -> None:
    from app.services import embedding_service

    with session_scope() as db:
        result = embedding_service.ensure_embeddings(db, limit=500)
    if result.get("updated"):
        logger.info("语义向量补齐完成", extra=result)


def _refresh_keyword_counters() -> None:
    from app.services import keyword_service

    with session_scope() as db:
        keyword_service.refresh_hit_counters(db)


def _cleanup_reports() -> None:
    from app.services import report_service

    with session_scope() as db:
        result = report_service.cleanup_expired(db)
    if result.get("removed"):
        logger.info("过期报表已清理", extra=result)


def _purge_logs() -> None:
    from app.services import system_service

    with session_scope() as db:
        removed = system_service.purge_expired_logs(db)
    if removed:
        logger.info("过期操作日志已清理", extra={"removed": removed})


def _rebuild_propagation() -> None:
    from sqlalchemy import select

    from app.models.post import YuqingEvent
    from app.services import propagation_service

    with session_scope() as db:
        events = db.execute(
            select(YuqingEvent.event_id)
            .where(YuqingEvent.deleted_at.is_(None), YuqingEvent.status == "active")
            .order_by(YuqingEvent.last_seen_at.desc())
            .limit(200)
        ).scalars().all()
        built = 0
        for event_id in events:
            try:
                propagation_service.build_for_event(db, event_id)
                built += 1
            except Exception:  # noqa: BLE001
                logger.exception("传播图重建失败", extra={"eventId": event_id})
    if built:
        logger.info("传播图批量重建完成", extra={"events": built})


def _run_due_adapters() -> None:
    """巡检到期的采集适配器并投入**采集专用串行池**执行（v1.9 / v1.21 / v1.24）。

    到期判定见 collect_service._adapter_is_due：启用 + 已注册 + 上一轮已结束 +
    本槽位还没跑过（相位排期见 app/services/adapters/schedule.py）。执行本身异步，
    不阻塞调度器。

    v1.21：改用 `executor.submit_collect`（默认并发 1）+ 随机错峰，避免多个平台
    在同一巡检周期同时启动、把出口 IP 的瞬时请求量叠加成风控特征。
    """
    from app.services import collect_service
    from app.tasks import executor

    try:
        codes = collect_service.due_adapter_codes()
    except Exception:  # noqa: BLE001
        logger.exception("采集适配器巡检失败")
        return
    for code in codes:
        executor.submit_collect(_run_collect_with_jitter, code)
        logger.info("适配器定时采集已提交", extra={"adapter": code})


def _run_collect_with_jitter(code: str) -> None:
    """错峰执行：每个适配器在启动前随机等待 0~COLLECT_STARTUP_JITTER_SECONDS。

    等待发生在采集线程内（串行池），不会占用调度器线程；多个适配器自然错开，
    不会出现「同一秒四个平台一起开抓」的机器特征。
    """
    from app.services import collect_service

    delay = random.uniform(0.0, max(0.0, float(settings.COLLECT_STARTUP_JITTER_SECONDS)))
    if delay > 0:
        time.sleep(delay)
    collect_service.run_adapter_task(code)


def _scan_alerts_for_recent() -> None:
    """对最近入库但尚无预警记录的高分舆情补发预警（防止导入时通道异常导致漏报）。"""
    from sqlalchemy import select

    from app.core.constants import ALERT_TIER_LOW_MIN
    from app.models.alert import AlertRecord
    from app.models.post import YuqingAnalysis, YuqingPost
    from app.services import alert_service

    with session_scope() as db:
        rows = db.execute(
            select(YuqingPost, YuqingAnalysis)
            .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
            .outerjoin(AlertRecord, AlertRecord.post_id == YuqingPost.id)
            .where(
                YuqingPost.deleted_at.is_(None),
                YuqingAnalysis.is_false_positive == 0,
                YuqingAnalysis.risk_score >= ALERT_TIER_LOW_MIN,
                AlertRecord.id.is_(None),
            )
            .order_by(YuqingPost.id.desc())
            .limit(200)
        ).all()
        triggered = 0
        for post, analysis in rows:
            result = alert_service.trigger(
                db, post=post, risk_score=analysis.risk_score, subject_id=post.subject_id
            )
            triggered += 1 if result.get("triggered") else 0
        if triggered:
            logger.info("补充触发预警", extra={"count": triggered})


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler

    scheduler = BackgroundScheduler(timezone=settings.TIMEZONE, daemon=True)
    interval = max(1, settings.STAT_MATERIALIZE_MINUTES)
    scheduler.add_job(_job("materialize_stats", _materialize), "interval", minutes=interval,
                      id="materialize_stats", max_instances=1, coalesce=True)
    scheduler.add_job(_job("backfill_embeddings", _backfill_embeddings), "interval", minutes=30,
                      id="backfill_embeddings", max_instances=1, coalesce=True)
    scheduler.add_job(_job("refresh_keyword", _refresh_keyword_counters), "interval", hours=1,
                      id="refresh_keyword", max_instances=1, coalesce=True)
    scheduler.add_job(_job("cleanup_reports", _cleanup_reports), "interval", hours=1,
                      id="cleanup_reports", max_instances=1, coalesce=True)
    scheduler.add_job(_job("scan_alerts", _scan_alerts_for_recent), "interval",
                      minutes=max(5, interval * 2), id="scan_alerts",
                      max_instances=1, coalesce=True)
    # 巡检间隔与排期相位共用一个常量：相位不是它的整数倍时槽位会被跳过
    from app.services.collect_service import PATROL_MINUTES

    scheduler.add_job(_job("run_due_adapters", _run_due_adapters), "interval",
                      minutes=PATROL_MINUTES, id="run_due_adapters",
                      max_instances=1, coalesce=True)
    scheduler.add_job(_job("rebuild_propagation", _rebuild_propagation), "cron",
                      hour=2, minute=30, id="rebuild_propagation")
    scheduler.add_job(_job("purge_logs", _purge_logs), "cron", hour=3, minute=10, id="purge_logs")

    scheduler.start()
    _scheduler = scheduler
    logger.info(
        "定时任务已启动",
        extra={"jobs": [job.id for job in scheduler.get_jobs()], "materializeMinutes": interval},
    )
    return scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("定时任务已停止")


def job_status() -> list[dict[str, Any]]:
    if _scheduler is None:
        return []
    with _JOB_STATE_LOCK:
        states = {key: dict(value) for key, value in _JOB_STATE.items()}
    return [
        {
            "id": job.id,
            "nextRunTime": job.next_run_time.strftime("%Y-%m-%d %H:%M:%S") if job.next_run_time else None,
            # 最近一次运行结果：status=success/failed/timeout/running，lastError 为失败原因
            "lastStatus": states.get(job.id, {}).get("status"),
            "lastError": states.get(job.id, {}).get("lastError"),
            "lastStartedAt": states.get(job.id, {}).get("startedAt"),
            "lastCostMs": states.get(job.id, {}).get("costMs"),
        }
        for job in _scheduler.get_jobs()
    ]
