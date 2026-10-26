"""入库管线：匹配 → 打分 → 建事件 → 触发预警。

从 `collect_service` 拆出（QUA-001）：本模块只负责「RawPost → 落库」，
任务编排（线程池、进度、分片提交）留在 `collect_service`，避免调度层与数据层互相纠缠。

性能口径：
  - 平台权重整批预取（`_source_weight_map`），不逐条 SELECT；
  - 内容指纹分片批量探测（`_existing_dedup_hashes`，分片 `DEDUP_PROBE_CHUNK`）；
  - 倒排表按批合并写入（`build_term_rows`）；
  - LLM 复核受 `ingest_batch(llm_budget=...)` / `INGEST_LLM_MAX_PER_TASK` 约束，
    额度耗尽后走规则打分，避免占满任务线程池（NFR-004 / NFR-012）。

`ingest_batch` 本身只做编排，四个阶段各自独立：
`_select_candidates`（纯计算）→ `_existing_dedup_hashes`（批量探测）→
`_write_candidate`（单条落库 + 分析 + 预警）→ `_bump_counters`（命中计数）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timeutil import now
from app.models.keyword import MonitorNegativeWord, MonitorSubject
from app.models.post import YuqingPost, YuqingPostTerm, YuqingSource
from app.models.task import CollectTask
from app.services import alert_service, analysis_service, event_service, moderation_service
from app.services.ingest_parser import MAX_TITLE, IngestStats, RawPost
from app.services.matcher import KeywordMatcher, MatchOutcome, segment

#: 内容指纹批量探测的分片大小（避免单条 SQL 的 IN 参数过多）
DEDUP_PROBE_CHUNK = 500


@dataclass
class _Candidate:
    """已命中规则、待落库的单条舆情。"""

    post: RawPost
    match: MatchOutcome
    dedup_hash: str
    event_id: str
    publish_time: datetime


def _source_weight_map(db: Session) -> dict[str, float]:
    """平台编码 / 名称 → 权重映射，批量入库时一次取回，避免逐条 SELECT。"""
    rows = db.execute(
        select(YuqingSource.code, YuqingSource.name, YuqingSource.weight).where(
            YuqingSource.deleted_at.is_(None)
        )
    ).all()
    weights: dict[str, float] = {}
    for code, _name, weight in rows:
        if code:
            weights[str(code)] = float(weight or 1)
    # 名称仅作兜底，且不覆盖编码权重（与原逐条实现「先编码后名称」的优先级一致）
    for _code, name, weight in rows:
        if name and str(name) not in weights:
            weights[str(name)] = float(weight or 1)
    return weights


def _source_weight(db: Session, platform_code: str) -> float:
    """单条入口（`post_service` 重算单条时使用）；批量场景请用 `_source_weight_map`。"""
    return _source_weight_map(db).get(platform_code, 1.0)


def build_term_rows(post_id: int, post: RawPost) -> list[dict[str, Any]]:
    """构造倒排表行（纯计算：便于批量写入与单测）。"""
    rows: list[dict[str, Any]] = []
    for field_name, text in (("title", post.title), ("content", post.content), ("author", post.author or "")):
        if not text:
            continue
        seen: set[str] = set()
        for word, start, _ in segment(text):
            word = word.strip()
            if len(word) < 2 or word in seen or word.isdigit():
                continue
            seen.add(word)
            rows.append({"post_id": post_id, "term": word[:64], "field": field_name, "pos": start})
    return rows


def index_terms(db: Session, post_id: int, post: RawPost) -> None:
    """写入倒排表，支撑关键词检索与统计（R-05）。

    公开 API：供采集入库与「重建索引」共同使用（原为私有函数 `_index_terms`）。
    """
    rows = build_term_rows(post_id, post)
    if rows:
        db.bulk_insert_mappings(YuqingPostTerm, rows)


def _existing_dedup_hashes(db: Session, hashes: set[str]) -> set[str]:
    """批量探测内容指纹是否已入库（分片 IN，避免单条 SQL 参数过多）。"""
    found: set[str] = set()
    items = list(hashes)
    for start in range(0, len(items), DEDUP_PROBE_CHUNK):
        chunk = items[start:start + DEDUP_PROBE_CHUNK]
        found.update(
            db.execute(select(YuqingPost.dedup_hash).where(YuqingPost.dedup_hash.in_(chunk))).scalars()
        )
    return found


def _select_candidates(
    posts: list[RawPost], matcher: KeywordMatcher, stats: IngestStats
) -> list[_Candidate]:
    """匹配规则并做批内去重（纯计算，不访问数据库）。"""
    candidates: list[_Candidate] = []
    batch_hashes: set[str] = set()
    for post in posts:
        if not post.title and not post.content:
            stats.skipped += 1
            continue

        # v1.27：标题 / 正文 / 评论三通道一起审核，命中结果带字段归属
        match = matcher.match(post.title, post.content, post.comments_text)
        if not match.hit:
            stats.unmatched += 1
            continue

        dedup_hash = event_service.compute_dedup_hash(
            post.platform_code, post.author, post.title, post.content
        )
        if dedup_hash in batch_hashes:
            stats.duplicated += 1
            continue
        batch_hashes.add(dedup_hash)
        candidates.append(
            _Candidate(
                post=post,
                match=match,
                dedup_hash=dedup_hash,
                event_id=event_service.compute_event_id(match.subject_id, post.title, post.content),
                publish_time=post.publish_time or now(),
            )
        )
    return candidates


def _write_candidate(
    db: Session,
    candidate: _Candidate,
    *,
    platform_weight: float,
    task: CollectTask | None,
    trigger_alert: bool,
    use_llm: bool,
    stats: IngestStats,
    term_rows: list[dict[str, Any]],
    subject_counter: dict[int, int],
    word_counter: dict[str, int],
    rule_version: str = "",
) -> None:
    """单条落库：SAVEPOINT 隔离 → 分析 → 事件 → 倒排行 → 审核判定 → 预警 → 命中计数。"""
    post, match = candidate.post, candidate.match
    entity = YuqingPost(
        event_id=candidate.event_id,
        title=post.title[:MAX_TITLE],
        content=post.content,
        author=post.author,
        author_id=post.author_id,
        platform_code=post.platform_code,
        url=post.url,
        publish_time=candidate.publish_time,
        collect_time=now(),
        likes=post.likes,
        comments=post.comments,
        shares=post.shares,
        comments_text=post.comments_text,
        subject_id=match.subject_id,
        matched_rule_id=match.rule_id,
        matched_words=",".join(match.matched_words)[:512],
        source_type="import" if task is None or task.type == "import" else task.type,
        content_type=(post.content_type or "post")[:16],
        ext_json=post.extra or None,
        collect_task_id=task.id if task else None,
        dedup_hash=candidate.dedup_hash,
    )
    # 使用 SAVEPOINT 隔离单行失败，避免 rollback 丢弃同批次已处理的数据
    savepoint = db.begin_nested()
    db.add(entity)
    try:
        db.flush()
        savepoint.commit()
    except IntegrityError:
        savepoint.rollback()
        stats.duplicated += 1
        return

    analysis = analysis_service.analyze(
        db, entity, match,
        platform_weight=platform_weight,
        owner_dept=match.owner_dept,
        use_llm=use_llm,
    )

    # v1.27 内容审核分级：规则权重 + 语义复核结论 → pass / review / block
    llm_negative = bool((analysis.risk_dimension_json or {}).get("isNegative", True))
    decision = moderation_service.evaluate(match, llm_negative=llm_negative, db=db)
    entity.moderation_conclusion = decision.conclusion
    entity.review_status = (
        moderation_service.REVIEW_PENDING if decision.needs_human else moderation_service.REVIEW_NONE
    )
    moderation_service.record(
        db,
        post=entity,
        match=match,
        decision=decision,
        title=post.title,
        content=post.content,
        comments=post.comments_text,
        risk_score=analysis.risk_score,
        llm_model=analysis.model_version,
        rule_version=rule_version,
    )

    # 冻结内容不进事件聚合与倒排检索：它对内可追溯，但对外表现与「已拦截」一致
    if not decision.frozen:
        event_service.upsert_event(
            db,
            event_id=candidate.event_id,
            subject_id=match.subject_id,
            title=post.title or post.content[:60],
            platform_code=post.platform_code,
            publish_time=candidate.publish_time,
            risk_score=analysis.risk_score,
        )
        term_rows.extend(build_term_rows(entity.id, post))

    stats.inserted += 1
    if decision.frozen:
        stats.blocked += 1
    elif decision.conclusion == moderation_service.REVIEW:
        stats.pending_review += 1
    if match.subject_id:
        subject_counter[match.subject_id] = subject_counter.get(match.subject_id, 0) + 1
    for word in match.matched_words:
        word_counter[word] = word_counter.get(word, 0) + 1

    # 待复核 / 冻结内容一律不推送预警：未经人工确认的判定不应触发对外动作
    if trigger_alert and decision.conclusion == moderation_service.PASS:
        result = alert_service.trigger(
            db, post=entity, risk_score=analysis.risk_score, subject_id=match.subject_id
        )
        if result.get("triggered"):
            stats.alerts += 1


def _bump_counters(
    db: Session, subject_counter: dict[int, int], word_counter: dict[str, int]
) -> None:
    """回写「主体词命中数 / 负面词命中数」，供看板与关键词管理展示。"""
    for subject_id, count in subject_counter.items():
        db.execute(
            update(MonitorSubject)
            .where(MonitorSubject.id == subject_id)
            .values(hit_count=MonitorSubject.hit_count + count, last_hit_at=now())
        )
    for word, count in word_counter.items():
        db.execute(
            update(MonitorNegativeWord)
            .where(MonitorNegativeWord.word == word)
            .values(hit_count=MonitorNegativeWord.hit_count + count, last_hit_at=now())
        )


def ingest_batch(
    db: Session,
    posts: list[RawPost],
    *,
    matcher: KeywordMatcher,
    task: CollectTask | None = None,
    trigger_alert: bool = True,
    stats: IngestStats | None = None,
    llm_budget: int | None = None,
) -> IngestStats:
    """批量入库：匹配 -> 打分 -> 建事件 -> 触发预警。

    三处逐条 SQL 收敛为整批一次：平台权重预取（`_source_weight_map`）、内容指纹
    分片批量探测（`_existing_dedup_hashes`）、倒排行合并写入（`build_term_rows`）。

    `llm_budget`：本次允许调用 LLM 复核的条数（None 取 `INGEST_LLM_MAX_PER_TASK`）。
    额度耗尽后改用规则打分——逐条同步调用 LLM 会长期占满任务线程池，
    导致聚类/报表等任务被饿死（NFR-004 / NFR-012）。
    """
    stats = stats or IngestStats(total=len(posts))
    budget = settings.INGEST_LLM_MAX_PER_TASK if llm_budget is None else max(0, int(llm_budget))

    candidates = _select_candidates(posts, matcher, stats)
    existing_hashes = (
        _existing_dedup_hashes(db, {item.dedup_hash for item in candidates}) if candidates else set()
    )
    weights = _source_weight_map(db)
    term_rows: list[dict[str, Any]] = []
    subject_counter: dict[int, int] = {}
    word_counter: dict[str, int] = {}

    for candidate in candidates:
        if candidate.dedup_hash in existing_hashes:
            stats.duplicated += 1
            continue
        use_llm = budget > 0
        if use_llm:
            budget -= 1
            stats.llm_used += 1
        _write_candidate(
            db,
            candidate,
            platform_weight=weights.get(candidate.post.platform_code, 1.0),
            task=task,
            trigger_alert=trigger_alert,
            use_llm=use_llm,
            stats=stats,
            term_rows=term_rows,
            subject_counter=subject_counter,
            word_counter=word_counter,
            rule_version=matcher.fingerprint(),
        )

    if term_rows:
        db.bulk_insert_mappings(YuqingPostTerm, term_rows)
    db.flush()
    _bump_counters(db, subject_counter, word_counter)
    return stats
