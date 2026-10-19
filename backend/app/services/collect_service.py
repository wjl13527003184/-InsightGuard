"""采集接入服务：Excel/CSV 导入、模拟造数、采集适配器（FR-003 ~ FR-006）。

关键约束：
  - 只让负面词入库：未命中「主体词 + 负面词」的行记为 `unmatched`，不入库；
  - 逐行校验，错误精确到行号 + 列名 + 原因（EDGE-002/004）；
  - 超阈值转异步任务，进度可查询（EDGE-001 / NFR-004）；
  - `dedup_hash` 保证幂等，重跑不产生重复数据（EDGE-005）。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Iterable, Protocol

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.config import settings
from app.core.logging import get_logger
from app.core.timeutil import day_start, now, parse_datetime, today
from app.db.session import session_scope
from app.models.keyword import MonitorKeywordRule, MonitorNegativeWord, MonitorSubject
from app.models.post import YuqingPost, YuqingPostTerm, YuqingSource
from app.models.task import CollectTask
from app.services import alert_service, analysis_service, event_service
from app.services.matcher import KeywordMatcher, MatchOutcome, get_matcher, invalidate_matcher, segment

logger = get_logger(__name__)

#: 单次事务提交的行数（避免长事务与大内存占用）
CHUNK_SIZE = 200
#: 内容指纹批量探测的分片大小（避免单条 SQL 的 IN 参数过多）
DEDUP_PROBE_CHUNK = 500
#: 字段长度约束（EDGE-004）
MAX_TITLE = 512
MAX_AUTHOR = 128
MAX_CONTENT = 5000
#: 支持的文件扩展名
ALLOWED_EXT = {".csv", ".xlsx", ".xls", ".txt"}

#: 默认列名映射（中文表头 -> 标准字段）
DEFAULT_FIELD_MAP: dict[str, str] = {
    "标题": "title", "title": "title", "题目": "title",
    "内容": "content", "正文": "content", "content": "content", "帖子内容": "content",
    "作者": "author", "author": "author", "博主": "author", "发帖人": "author",
    "平台": "platform", "来源": "platform", "platform": "platform", "来源平台": "platform",
    "链接": "url", "url": "url", "地址": "url",
    "发布时间": "publish_time", "publish_time": "publish_time", "时间": "publish_time", "发布日期": "publish_time",
    "点赞": "likes", "likes": "likes", "点赞数": "likes",
    "评论": "comments", "comments": "comments", "评论数": "comments",
    "转发": "shares", "shares": "shares", "转发数": "shares", "分享": "shares",
}
REQUIRED_FIELDS = ("content",)


# ---------------------------------------------------------------- 数据结构


@dataclass
class RawPost:
    title: str = ""
    content: str = ""
    author: str | None = None
    author_id: str | None = None
    platform_code: str = "import"
    url: str | None = None
    publish_time: datetime | None = None
    likes: int = 0
    comments: int = 0
    shares: int = 0
    row_no: int = 0


@dataclass
class RowError:
    row: int
    column: str
    reason: str
    value: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"row": self.row, "column": self.column, "reason": self.reason, "value": self.value[:80]}


@dataclass
class IngestStats:
    total: int = 0
    inserted: int = 0
    unmatched: int = 0
    duplicated: int = 0
    skipped: int = 0
    failed: int = 0
    alerts: int = 0
    #: 本任务中实际走 LLM 复核的条数（受 `INGEST_LLM_MAX_PER_TASK` 额度约束）
    llm_used: int = 0
    errors: list[RowError] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "success": self.inserted,
            "failed": self.failed,
            "unmatched": self.unmatched,
            "duplicated": self.duplicated,
            "skipped": self.skipped,
            "alerts": self.alerts,
            "llmReviewed": self.llm_used,
            "errors": [item.as_dict() for item in self.errors[:500]],
        }


# ---------------------------------------------------------------- 采集适配器协议


class CollectAdapter(Protocol):
    """采集适配器接口（FR-006）：本期只定义协议与占位实现，不做真实抓取。"""

    code: str

    def fetch(self, params: dict[str, Any]) -> Iterable[RawPost]:  # pragma: no cover - 占位协议
        ...


_ADAPTERS: dict[str, CollectAdapter] = {}


def register_adapter(adapter: CollectAdapter) -> None:
    _ADAPTERS[adapter.code] = adapter


def adapter_to_dict(row) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "code": row.code,
        "adapterClass": row.adapter_class,
        "cronExpr": row.cron_expr,
        "isEnabled": bool(row.is_enabled),
        "registered": row.code in _ADAPTERS,
        "lastRunAt": row.last_run_at.strftime("%Y-%m-%d %H:%M:%S") if row.last_run_at else None,
        "lastStatus": row.last_status,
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


def _cron_interval_minutes(cron_expr: str | None) -> int:
    """把调度表达式解析为最小间隔分钟数（v1.9 简化口径）。

    支持 `*/N * * * *`（每 N 分钟）；`M * * * *`（每小时第 M 分钟）与其余
    无法解析的表达式一律按 60 分钟兜底。
    """
    text = (cron_expr or "").strip()
    if not text:
        return 60
    fields = text.split()
    if not fields:
        return 60
    first = fields[0]
    if first.startswith("*/"):
        try:
            return max(1, int(first[2:]))
        except ValueError:
            return 60
    return 60


def _adapter_is_due(row) -> bool:
    """判断适配器是否到期可跑：启用 + 已注册 + 距上次运行超过 cron 间隔 + 无进行中的运行。"""
    if not row.is_enabled or row.code not in _ADAPTERS:
        return False
    current = now()
    if row.last_status == "running" and row.last_run_at:
        # 防重叠：进行中且未超时（30 分钟）则跳过；超时视为上次异常遗留，允许重跑
        if (current - row.last_run_at).total_seconds() < 30 * 60:
            return False
    if row.last_run_at is None:
        return True
    minutes = _cron_interval_minutes(row.cron_expr)
    return (current - row.last_run_at).total_seconds() >= minutes * 60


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


def run_adapter_task(code: str) -> dict[str, Any]:
    """调度器线程池中执行一次适配器采集，并回写 last_run_at / last_status。"""
    with session_scope() as db:
        row = get_adapter_row(db, code)
        if row is None:
            return {"code": code, "started": False, "message": "适配器不存在"}
        if row.last_status == "running" and row.last_run_at and \
                (now() - row.last_run_at).total_seconds() < 30 * 60:
            return {"code": code, "started": False, "message": "上一次运行尚未结束，跳过"}
        row.last_run_at = now()
        row.last_status = "running"
        db.commit()
    try:
        result = submit_adapter_fetch(code)
        status = "success" if result.get("started") else "skipped"
    except Exception as exc:  # noqa: BLE001 - 调度执行失败必须留痕且不能拖垮调度器
        logger.exception("适配器定时采集失败", extra={"adapter": code})
        with session_scope() as db:
            row = get_adapter_row(db, code)
            if row is not None:
                row.last_status = "failed"
                db.commit()
        return {"code": code, "started": False, "message": str(exc)[:200]}
    with session_scope() as db:
        row = get_adapter_row(db, code)
        if row is not None:
            row.last_status = status
            db.commit()
    return result


# ---------------------------------------------------------------- 解析


def _decode_error(errors: str) -> bool:
    return "codec" in errors or "decode" in errors


def read_tabular(content: bytes, filename: str) -> tuple[list[str], list[dict[str, Any]]]:
    """读取 CSV / Excel 为 (表头, 行字典列表)；自动探测 UTF-8 / GBK 编码。"""
    import io
    from pathlib import Path

    import pandas as pd

    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXT:
        raise E.unsupported_media(f"仅支持 {', '.join(sorted(ALLOWED_EXT))} 格式")

    if suffix in {".csv", ".txt"}:
        last_error: Exception | None = None
        for encoding in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
            try:
                frame = pd.read_csv(
                    io.BytesIO(content), encoding=encoding, dtype=str, keep_default_na=False,
                    on_bad_lines="skip",
                )
                break
            except (UnicodeDecodeError, pd.errors.ParserError) as exc:  # type: ignore[attr-defined]
                last_error = exc
                continue
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
        else:
            raise E.unsupported_media(
                f"文件编码无法识别，请另存为 UTF-8 或 GBK 后重传（{last_error}）"
            )
    else:
        try:
            frame = pd.read_excel(io.BytesIO(content), dtype=str, keep_default_na=False)
        except Exception as exc:  # noqa: BLE001
            raise E.unsupported_media(f"Excel 解析失败：{exc}") from exc

    frame.columns = [str(col).strip() for col in frame.columns]
    headers = list(frame.columns)
    rows = frame.to_dict(orient="records")
    return headers, rows


def resolve_field_map(headers: list[str], custom: dict[str, str] | None = None) -> dict[str, str]:
    """将表头映射为标准字段名，冲突时忽略重复列。"""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for header in headers:
        field = (custom or {}).get(header) or DEFAULT_FIELD_MAP.get(header.strip())
        if not field or field in used:
            continue
        mapping[header] = field
        used.add(field)
    missing = [field for field in REQUIRED_FIELDS if field not in used]
    if missing:
        raise E.param_invalid(
            "缺少必填列：" + "、".join("正文/内容" if m == "content" else m for m in missing)
            + f"；当前识别到的列：{headers[:12]}"
        )
    return mapping


def _to_int(value: Any) -> int:
    try:
        text = str(value).strip().replace(",", "").replace("+", "")
        if text.endswith("万"):
            return int(float(text[:-1]) * 10000)
        if text.endswith("k") or text.endswith("K"):
            return int(float(text[:-1]) * 1000)
        return int(float(text or 0))
    except (TypeError, ValueError):
        return 0


def normalize_platform(raw: Any, platform_map: dict[str, str]) -> str:
    """把导入文件里的平台值归一到字典编码。

    命中编码直接使用；命中中文名（如「校园墙」）转成对应编码；
    未登记的自定义来源统一归入 `import`，避免中文名混入 platform_code 维度
    导致按平台筛选失效、来源分布出现重复项。
    """
    value = str(raw or "").strip()
    if not value:
        return "import"
    if value in platform_map:
        return value
    for code, name in platform_map.items():
        if name == value:
            return code
    return "import"


def build_rows(
    rows: list[dict[str, Any]], mapping: dict[str, str], platform_map: dict[str, str]
) -> tuple[list[RawPost], list[RowError]]:
    """逐行转换为 RawPost，并收集行级错误（EDGE-004）。"""
    posts: list[RawPost] = []
    errors: list[RowError] = []
    field_of = {v: k for k, v in mapping.items()}

    for index, raw in enumerate(rows, start=2):  # 第 1 行为表头
        title = str(raw.get(field_of.get("title", ""), "") or "").strip()
        content = str(raw.get(field_of.get("content", ""), "") or "").strip()
        author = str(raw.get(field_of.get("author", ""), "") or "").strip()
        url = str(raw.get(field_of.get("url", ""), "") or "").strip()
        platform_raw = str(raw.get(field_of.get("platform", ""), "") or "").strip()
        publish_raw = str(raw.get(field_of.get("publish_time", ""), "") or "").strip()

        if not content and not title:
            errors.append(RowError(index, "content", "正文与标题均为空"))
            continue
        if len(title) > MAX_TITLE:
            errors.append(RowError(index, "title", f"标题超过 {MAX_TITLE} 字", title))
            continue
        if len(author) > MAX_AUTHOR:
            errors.append(RowError(index, "author", f"作者超过 {MAX_AUTHOR} 字", author))
            continue
        if url and not (url.startswith("http://") or url.startswith("https://")):
            errors.append(RowError(index, "url", "链接必须以 http:// 或 https:// 开头", url))
            continue
        publish_time = None
        if publish_raw:
            publish_time = parse_datetime(publish_raw)
            if publish_time is None:
                errors.append(RowError(index, "publish_time", "时间格式无法识别", publish_raw))
                continue

        # platform_code 必须是字典编码（FR-011 按来源平台筛选、来源分布统计都依赖编码维度）
        platform_code = normalize_platform(platform_raw, platform_map)

        posts.append(
            RawPost(
                title=title,
                content=content[:MAX_CONTENT],
                author=author or None,
                author_id=author or None,
                platform_code=platform_code,
                url=url or None,
                publish_time=publish_time,
                likes=_to_int(raw.get(field_of.get("likes", ""), 0)),
                comments=_to_int(raw.get(field_of.get("comments", ""), 0)),
                shares=_to_int(raw.get(field_of.get("shares", ""), 0)),
                row_no=index,
            )
        )
    return posts, errors


# ---------------------------------------------------------------- 入库管线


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
    subject_counter: dict[int, int] = {}
    word_counter: dict[str, int] = {}
    weights = _source_weight_map(db)
    budget = settings.INGEST_LLM_MAX_PER_TASK if llm_budget is None else max(0, int(llm_budget))

    matched: list[tuple[RawPost, MatchOutcome, str, str, datetime]] = []
    batch_hashes: set[str] = set()
    for post in posts:
        if not post.title and not post.content:
            stats.skipped += 1
            continue

        match = matcher.match(post.title, post.content)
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
        matched.append(
            (
                post,
                match,
                dedup_hash,
                event_service.compute_event_id(match.subject_id, post.title, post.content),
                post.publish_time or now(),
            )
        )

    existing_hashes = _existing_dedup_hashes(db, batch_hashes) if batch_hashes else set()
    term_rows: list[dict[str, Any]] = []

    for post, match, dedup_hash, event_id, publish_time in matched:
        if dedup_hash in existing_hashes:
            stats.duplicated += 1
            continue

        entity = YuqingPost(
            event_id=event_id,
            title=post.title[:MAX_TITLE],
            content=post.content,
            author=post.author,
            author_id=post.author_id,
            platform_code=post.platform_code,
            url=post.url,
            publish_time=publish_time,
            collect_time=now(),
            likes=post.likes,
            comments=post.comments,
            shares=post.shares,
            subject_id=match.subject_id,
            matched_rule_id=match.rule_id,
            matched_words=",".join(match.matched_words)[:512],
            source_type="import" if task is None or task.type == "import" else task.type,
            collect_task_id=task.id if task else None,
            dedup_hash=dedup_hash,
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
            continue

        use_llm = budget > 0
        if use_llm:
            budget -= 1
            stats.llm_used += 1
        analysis = analysis_service.analyze(
            db, entity, match,
            platform_weight=weights.get(post.platform_code, 1.0),
            owner_dept=match.owner_dept,
            use_llm=use_llm,
        )
        event_service.upsert_event(
            db,
            event_id=event_id,
            subject_id=match.subject_id,
            title=post.title or post.content[:60],
            platform_code=post.platform_code,
            publish_time=publish_time,
            risk_score=analysis.risk_score,
        )
        term_rows.extend(build_term_rows(entity.id, post))

        stats.inserted += 1
        if match.subject_id:
            subject_counter[match.subject_id] = subject_counter.get(match.subject_id, 0) + 1
        for word in match.matched_words:
            word_counter[word] = word_counter.get(word, 0) + 1

        if trigger_alert:
            result = alert_service.trigger(
                db, post=entity, risk_score=analysis.risk_score, subject_id=match.subject_id
            )
            if result.get("triggered"):
                stats.alerts += 1

    if term_rows:
        db.bulk_insert_mappings(YuqingPostTerm, term_rows)
    db.flush()
    if subject_counter:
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
    return stats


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
                task.error_msg = str(exc)[:500]
                task.finished_at = now()
                db.commit()
            logger.exception("导入任务失败", extra={"taskId": task_id})
            raise


def submit_adapter_fetch(adapter_code: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """触发采集适配器（本期仅返回占位说明，不做真实抓取）。"""
    adapter = _ADAPTERS.get(adapter_code)
    if adapter is None:
        return {
            "code": adapter_code,
            "started": False,
            "message": "该适配器仅登记占位，本期不实现真实抓取（见规约非目标）",
        }
    posts = list(adapter.fetch(params or {}))
    if not posts:
        return {"code": adapter_code, "started": True, "fetched": 0}

    with session_scope() as db:
        task = CollectTask(type="adapter", total=len(posts), status="running", started_at=now())
        db.add(task)
        db.flush()
        task_id = task.id
        matcher = get_matcher(db)
        stats = ingest_batch(db, posts, matcher=matcher, task=task)
        task.success = stats.inserted
        task.unmatched = stats.unmatched
        task.processed = task.total
        task.status = "success" if not stats.failed else "partial"
        task.finished_at = now()
    # v1.9：返回入库/过滤明细，前端提示不再只显示抓取数（避免「抓了 314 条却没数据」的困惑）
    return {
        "code": adapter_code,
        "started": True,
        "taskId": task_id,
        "fetched": len(posts),
        "ingested": stats.inserted,
        "unmatched": stats.unmatched,
        "duplicated": stats.duplicated,
        "alerts": stats.alerts,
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
PLATFORM_CYCLE = ["campus_wall", "weibo", "tieba", "xiaohongshu", "zhihu", "douyin"]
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
                task.error_msg = str(exc)[:500]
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
