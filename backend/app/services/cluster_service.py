"""热点话题追踪与聚类（FR-018 / FR-019 / EDGE-018）。

算法：jieba 分词 + TF-IDF 向量化 + MiniBatchKMeans；簇命名优先使用 LLM，不可用时
回退到质心 Top 词。聚类以异步任务执行（202 + task_id + 进度轮询）。
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.logging import get_logger
from app.core.timeutil import day_start, now, today
from app.models.keyword import MonitorSubject
from app.models.post import YuqingAnalysis, YuqingCluster, YuqingPost
from app.models.task import AnalysisTask
from app.services import config_service, llm, stats
from app.services.matcher import segment
from app.services.task_error import describe_task_error

logger = get_logger(__name__)

MIN_SAMPLE_DEFAULT = 10
MAX_DOCUMENTS = 5000
STOPWORDS = {
    "学校", "学生", "今天", "昨天", "现在", "我们", "他们", "什么", "怎么", "可以",
    "这个", "那个", "已经", "还是", "真的", "感觉", "而且", "但是", "因为", "所以",
    "一个", "没有", "不是", "自己", "大家", "一起", "知道", "觉得", "应该", "问题",
}


# ---------------------------------------------------------------- 任务


def create_cluster_task(
    db: Session,
    *,
    window_start: datetime,
    window_end: datetime,
    min_sample: int | None = None,
    algorithm: str = "tfidf-kmeans",
    created_by: int | None = None,
    synchronous: bool = False,
) -> AnalysisTask:
    if window_start >= window_end:
        raise E.range_invalid("时间窗起点必须早于终点")

    # 兜底：超过 30 分钟仍处于 queued/running 的任务视为僵死（进程重启等原因），自动置为失败
    stale_deadline = now() - timedelta(minutes=30)
    stale = db.execute(
        select(AnalysisTask).where(
            AnalysisTask.type == "clustering",
            AnalysisTask.status.in_(["queued", "running"]),
            AnalysisTask.created_at < stale_deadline,
            AnalysisTask.deleted_at.is_(None),
        )
    ).scalars().all()
    for row in stale:
        row.status = "failed"
        row.error_msg = "任务超时未完成（超过 30 分钟），已自动终止"
        row.finished_at = now()

    running = db.execute(
        select(AnalysisTask).where(
            AnalysisTask.type == "clustering",
            AnalysisTask.status.in_(["queued", "running"]),
            AnalysisTask.deleted_at.is_(None),
        )
    ).scalars().all()
    if running:
        raise E.state_conflict(f"已有聚类任务正在执行（taskId={running[0].id}），请稍后再试")

    cluster_min = int(min_sample or config_service.get_value(db, "cluster_min_sample", MIN_SAMPLE_DEFAULT) or MIN_SAMPLE_DEFAULT)
    if cluster_min < 2 or cluster_min > 1000:
        raise E.param_invalid("最小样本数需在 2 ~ 1000 之间")

    task = AnalysisTask(
        type="clustering",
        params_json={
            "windowStart": window_start.strftime("%Y-%m-%d %H:%M:%S"),
            "windowEnd": window_end.strftime("%Y-%m-%d %H:%M:%S"),
            "minSample": cluster_min,
            "algorithm": algorithm,
        },
        status="queued",
        created_by=created_by,
    )
    db.add(task)
    db.flush()
    task_id = task.id
    db.commit()

    if synchronous:
        run_clustering(task_id)
    else:
        from app.tasks import executor

        executor.submit(run_clustering, task_id)
    db.refresh(task)
    return task


def _load_corpus(
    db: Session, window_start: datetime, window_end: datetime, min_sample: int
) -> list[Any]:
    """取时间窗内的有效样本（已分析且未被软删 / 误报）；样本不足直接抛业务异常。"""
    rows = db.execute(
        select(YuqingPost, YuqingAnalysis)
        .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .where(
            stats.ANALYSIS_ALIVE_CONDITION,
            *stats.effective_conditions(window_start, window_end),
        )
        .order_by(YuqingPost.publish_time)
        .limit(MAX_DOCUMENTS)
    ).all()
    if len(rows) < min_sample:
        raise E.BizError(
            f"样本不足：时间窗内有效舆情 {len(rows)} 条，低于最小样本数 {min_sample}",
            E.Err.PARAM_INVALID, 400,
        )
    return list(rows)


def _corpus_texts(rows: list[Any]) -> list[str]:
    """聚类输入的文本口径：标题 + 负面摘要 + 正文前 300 字。"""
    return [
        f"{post.title} {analysis.negative_summary or ''} {post.content[:300]}"
        for post, analysis in rows
    ]


def _create_cluster(
    db: Session,
    task_id: int,
    params: dict[str, Any],
    window_start: datetime,
    window_end: datetime,
    *,
    label: int,
    members: list[Any],
    name: str,
    terms: list[str],
) -> int:
    """写入单个簇并回写成员的分析行，返回簇 id。"""
    avg_risk = sum((analysis.risk_score or 0) for _, analysis in members) / len(members)
    interactions = sum(
        (post.likes or 0) + (post.comments or 0) * 1.5 + (post.shares or 0) * 2
        for post, _ in members
    )
    heat = round(min(100.0, avg_risk * 0.6 + (math.log10(interactions + 1) / 4) * 40), 2)
    trend = _trend_of([post.publish_time for post, _ in members if post.publish_time])

    cluster = YuqingCluster(
        event_id=members[0][0].event_id,
        name=(name or "、".join(terms[:3]) or f"话题簇 {label + 1}")[:255],
        keywords=",".join(terms[:8]),
        heat=Decimal(str(heat)),
        sample_count=len(members),
        window_start=window_start,
        window_end=window_end,
        trend=trend,
        algorithm=params.get("algorithm", "tfidf-kmeans"),
        run_task_id=task_id,
        summary=(
            f"涵盖 {len(members)} 条舆情，平均风险分 {avg_risk:.0f}；"
            f"关键词：{'、'.join(terms[:5])}"
        ),
    )
    db.add(cluster)
    db.flush()
    db.execute(
        YuqingAnalysis.__table__.update()
        .where(YuqingAnalysis.post_id.in_([post.id for post, _ in members]))
        .values(cluster_id=cluster.id)
    )
    return int(cluster.id)


def _persist_clusters(
    db: Session,
    task_id: int,
    params: dict[str, Any],
    window_start: datetime,
    window_end: datetime,
    rows: list[Any],
    labels: list[int],
    cluster_names: dict[int, str],
    top_terms: dict[int, list[str]],
) -> list[int]:
    """按标签分组落库：先清同窗口旧簇，再逐簇写入成员关联。"""
    db.execute(
        YuqingCluster.__table__.delete().where(
            YuqingCluster.window_start == window_start,
            YuqingCluster.window_end == window_end,
        )
    )
    db.flush()

    created: list[int] = []
    for label in sorted(set(labels)):
        member_index = [index for index, value in enumerate(labels) if value == label]
        if not member_index:
            continue
        created.append(
            _create_cluster(
                db, task_id, params, window_start, window_end,
                label=label,
                members=[rows[index] for index in member_index],
                name=cluster_names.get(label, ""),
                terms=top_terms.get(label, []),
            )
        )
    return created


def _mark_failed(db: Session, task_id: int, message: str) -> None:
    """把任务标记为失败并记录原因（回滚本次事务后单独提交）。"""
    db.rollback()
    task = db.get(AnalysisTask, task_id)
    if task is not None:
        task.status = "failed"
        task.error_msg = message[:500]
        task.finished_at = now()
        db.commit()


def run_clustering(task_id: int) -> None:
    """聚类任务：取样本 → 向量化聚类 → 写入簇与成员关联（进度分 5/25/70/100 上报）。"""
    from app.db.session import session_scope

    with session_scope() as db:
        task = db.get(AnalysisTask, task_id)
        if task is None:
            return
        params = task.params_json or {}
        window_start = datetime.strptime(params["windowStart"], "%Y-%m-%d %H:%M:%S")
        window_end = datetime.strptime(params["windowEnd"], "%Y-%m-%d %H:%M:%S")
        min_sample = int(params.get("minSample", MIN_SAMPLE_DEFAULT))
        task.status = "running"
        task.progress = 5
        task.started_at = now()
        db.commit()

        try:
            rows = _load_corpus(db, window_start, window_end, min_sample)
            task.progress = 25
            db.commit()

            labels, cluster_names, top_terms = _cluster(_corpus_texts(rows))
            task.progress = 70
            db.commit()

            created = _persist_clusters(
                db, task_id, params, window_start, window_end,
                rows, labels, cluster_names, top_terms,
            )

            task.status = "success"
            task.progress = 100
            task.result_json = {"clusterIds": created, "sampleCount": len(rows)}
            task.result_ref = ",".join(str(item) for item in created)
            task.finished_at = now()
            db.commit()
            logger.info(
                "聚类任务完成",
                extra={"taskId": task_id, "clusters": len(created), "samples": len(rows)},
            )
        except E.BizError as exc:
            _mark_failed(db, task_id, exc.message)
            logger.warning("聚类任务中断", extra={"taskId": task_id, "reason": exc.message})
        except Exception as exc:  # noqa: BLE001
            _mark_failed(db, task_id, str(exc))
            logger.exception("聚类任务失败", extra={"taskId": task_id})
            raise


# ---------------------------------------------------------------- 算法


def _tokenize(text: str) -> list[str]:
    return [
        word for word, _, _ in segment(text)
        if len(word) >= 2 and word not in STOPWORDS and not word.isdigit()
    ]


def _cluster(texts: list[str]) -> tuple[list[int], dict[int, str], dict[int, list[str]]]:
    from sklearn.cluster import MiniBatchKMeans
    from sklearn.feature_extraction.text import TfidfVectorizer

    vectorizer = TfidfVectorizer(tokenizer=_tokenize, token_pattern=None, min_df=1, max_features=3000)
    matrix = vectorizer.fit_transform(texts)
    sample_count = matrix.shape[0]
    cluster_count = max(2, min(12, int(round(math.sqrt(sample_count / 2)))))
    cluster_count = min(cluster_count, sample_count)

    if cluster_count < 2:
        labels = [0] * sample_count
        model = None
    else:
        model = MiniBatchKMeans(n_clusters=cluster_count, random_state=42, n_init=5, batch_size=256)
        labels = model.fit_predict(matrix).tolist()

    features = np.array(vectorizer.get_feature_names_out())
    top_terms: dict[int, list[str]] = {}
    for label in sorted(set(labels)):
        if model is not None:
            centroid = model.cluster_centers_[label]
            order = np.argsort(-centroid)[:10]
            top_terms[label] = [str(features[index]) for index in order if centroid[index] > 0]
        else:
            member_rows = matrix[[index for index, value in enumerate(labels) if value == label]]
            weights = np.asarray(member_rows.mean(axis=0)).ravel()
            order = np.argsort(-weights)[:10]
            top_terms[label] = [str(features[index]) for index in order if weights[index] > 0]

    names = _name_clusters(top_terms)
    return labels, names, top_terms


def _name_clusters(top_terms: dict[int, list[str]]) -> dict[int, str]:
    """LLM 可用时由模型命名话题；不可用则用 Top 关键词拼名（降级）。"""
    if llm.available() and top_terms:
        payload = "\n".join(
            f"{label}: {'、'.join(terms[:8])}" for label, terms in sorted(top_terms.items())
        )
        prompt = (
            "以下是校园舆情聚类得到的话题簇及其关键词，请为每个簇起一个不超过 12 字的中文名称，"
            '只输出 JSON，形如 {"clusters":[{"label":0,"name":"食堂排队问题"}]}\n\n' + payload
        )
        data = llm.chat_json(prompt, system="你是舆情话题归纳助手，只输出 JSON。")
        if data and isinstance(data.get("clusters"), list):
            result: dict[int, str] = {}
            for item in data["clusters"]:
                try:
                    label = int(item.get("label"))
                except (TypeError, ValueError):
                    continue
                name = str(item.get("name") or "").strip()
                if name:
                    result[label] = name[:32]
            if result:
                return result
    return {}


def _trend_of(times: list[datetime]) -> str:
    if len(times) < 2:
        return "flat"
    ordered = sorted(times)
    span = ordered[-1] - ordered[0]
    if span.total_seconds() <= 0:
        return "flat"
    middle = ordered[0] + span / 2
    first = sum(1 for moment in ordered if moment <= middle)
    second = len(ordered) - first
    if second >= first * 1.6:
        return "up"
    if first >= second * 1.6:
        return "down"
    return "flat"


# ---------------------------------------------------------------- 查询


def task_to_dict(task: AnalysisTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "type": task.type,
        "status": task.status,
        "progress": task.progress,
        "params": task.params_json,
        "result": task.result_json,
        "errorMsg": task.error_msg,
        "createdBy": task.created_by,
        "startedAt": task.started_at.strftime("%Y-%m-%d %H:%M:%S") if task.started_at else None,
        "finishedAt": task.finished_at.strftime("%Y-%m-%d %H:%M:%S") if task.finished_at else None,
        "createdAt": task.created_at.strftime("%Y-%m-%d %H:%M:%S") if task.created_at else None,
    }


def get_task(db: Session, task_id: int) -> AnalysisTask:
    task = db.get(AnalysisTask, task_id)
    if task is None or task.deleted_at is not None:
        raise E.not_found("分析任务不存在")
    return task


def list_clusters(
    db: Session, filters: dict[str, Any], page: int = 1, page_size: int = 20
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(YuqingCluster).where(YuqingCluster.deleted_at.is_(None))
    if filters.get("startTime"):
        stmt = stmt.where(YuqingCluster.window_end >= filters["startTime"])
    if filters.get("endTime"):
        stmt = stmt.where(YuqingCluster.window_start < filters["endTime"])
    if filters.get("subjectId"):
        subject_posts = select(YuqingPost.event_id).where(
            YuqingPost.subject_id == int(filters["subjectId"]), YuqingPost.deleted_at.is_(None)
        )
        stmt = stmt.where(YuqingCluster.event_id.in_(subject_posts))
    if filters.get("minHeat") is not None:
        stmt = stmt.where(YuqingCluster.heat >= float(filters["minHeat"]))
    if filters.get("trend"):
        stmt = stmt.where(YuqingCluster.trend == filters["trend"])

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(YuqingCluster.heat.desc(), YuqingCluster.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).scalars().all()
    return [_cluster_to_dict(row) for row in rows], total


def _cluster_to_dict(row: YuqingCluster) -> dict[str, Any]:
    return {
        "id": row.id,
        "eventId": row.event_id,
        "name": row.name,
        "keywords": [item for item in (row.keywords or "").split(",") if item],
        "heat": float(row.heat or 0),
        "sampleCount": row.sample_count,
        "windowStart": row.window_start.strftime("%Y-%m-%d %H:%M:%S") if row.window_start else None,
        "windowEnd": row.window_end.strftime("%Y-%m-%d %H:%M:%S") if row.window_end else None,
        "trend": row.trend,
        "algorithm": row.algorithm,
        "summary": row.summary,
        "createdAt": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else None,
    }


def cluster_detail(db: Session, cluster_id: int, sample_limit: int = 20) -> dict[str, Any]:
    cluster = db.get(YuqingCluster, cluster_id)
    if cluster is None or cluster.deleted_at is not None:
        raise E.not_found("话题簇不存在")
    rows = db.execute(
        select(YuqingPost, YuqingAnalysis, MonitorSubject.word)
        .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .outerjoin(MonitorSubject, MonitorSubject.id == YuqingPost.subject_id)
        .where(
            YuqingAnalysis.cluster_id == cluster_id,
            *stats.effective_conditions(),
        )
        .order_by(YuqingAnalysis.risk_score.desc())
        .limit(sample_limit)
    ).all()
    from app.services import post_service

    data = _cluster_to_dict(cluster)
    data["samples"] = [
        post_service.row_to_dict(post, analysis, None, subject_word)
        for post, analysis, subject_word in rows
    ]
    return data


def topic_trends(db: Session, *, days: int = 14, top_n: int = 8) -> list[dict[str, Any]]:
    """热点话题趋势：每个簇的窗口热度序列。"""
    start = day_start(today()) - timedelta(days=days - 1)
    rows = db.execute(
        select(YuqingCluster)
        .where(YuqingCluster.deleted_at.is_(None), YuqingCluster.window_end >= start)
        .order_by(YuqingCluster.heat.desc())
        .limit(top_n)
    ).scalars().all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "heat": float(row.heat or 0),
            "sampleCount": row.sample_count,
            "trend": row.trend,
            "windowStart": row.window_start.strftime("%Y-%m-%d %H:%M:%S") if row.window_start else None,
            "windowEnd": row.window_end.strftime("%Y-%m-%d %H:%M:%S") if row.window_end else None,
        }
        for row in rows
    ]


def list_analysis_tasks(
    db: Session, *, type_: str | None = None, status: str | None = None,
    page: int = 1, page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(AnalysisTask).where(AnalysisTask.deleted_at.is_(None))
    if type_:
        stmt = stmt.where(AnalysisTask.type == type_)
    if status:
        stmt = stmt.where(AnalysisTask.status == status)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(AnalysisTask.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return [task_to_dict(row) for row in rows], total


def create_embedding_task(db: Session, *, limit: int = 2000, created_by: int | None = None) -> AnalysisTask:
    task = AnalysisTask(
        type="embedding",
        params_json={"limit": limit},
        status="queued",
        created_by=created_by,
    )
    db.add(task)
    db.flush()
    task_id = task.id
    db.commit()
    from app.tasks import executor

    executor.submit(run_embedding_task, task_id)
    db.refresh(task)
    return task


def run_embedding_task(task_id: int) -> None:
    from app.db.session import session_scope
    from app.services import embedding_service

    with session_scope() as db:
        task = db.get(AnalysisTask, task_id)
        if task is None:
            return
        task.status = "running"
        task.started_at = now()
        db.commit()
        try:
            limit = int((task.params_json or {}).get("limit", 2000))
            result = embedding_service.ensure_embeddings(db, limit=limit)
            task.progress = 100
            task.status = "success"
            task.result_json = result
            task.finished_at = now()
            db.commit()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            task = db.get(AnalysisTask, task_id)
            if task is not None:
                task.status = "failed"
                task.error_msg = describe_task_error(exc, kind="向量化")
                task.finished_at = now()
                db.commit()
            logger.exception("向量化任务失败", extra={"taskId": task_id})
