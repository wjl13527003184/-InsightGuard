"""关键词与语义搜索服务（FR-026 / FR-027 / R-05 / EDGE-020 / EDGE-029）。

关键词检索走自建倒排表 `yuqing_post_term`（jieba 分词写入），命中不足时回退 LIKE，
避免依赖 MySQL ngram 解析器配置；语义检索委托 `embedding_service`。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.config import settings
from app.models.keyword import MonitorSubject
from app.models.post import YuqingAnalysis, YuqingPost, YuqingPostTerm
from app.services import collect_service, embedding_service, post_service
from app.services.matcher import segment

MAX_QUERY_LENGTH = 100
TERM_LIMIT = 3000


def normalize_query(query: str) -> str:
    text = (query or "").strip()
    if not text:
        raise E.param_invalid("请输入检索内容")
    if len(text) > MAX_QUERY_LENGTH:
        raise E.param_invalid(f"检索内容不能超过 {MAX_QUERY_LENGTH} 字")
    return text


def extract_terms(query: str) -> list[str]:
    terms = [word.strip() for word, _, _ in segment(query) if len(word.strip()) >= 2]
    if not terms:
        terms = [query.strip()]
    return list(dict.fromkeys(terms))[:10]


def index_stats(db: Session) -> dict[str, Any]:
    term_count = int(db.execute(select(func.count()).select_from(YuqingPostTerm)).scalar_one())
    distinct = int(
        db.execute(select(func.count(func.distinct(YuqingPostTerm.term)))).scalar_one()
    )
    indexed_posts = int(
        db.execute(select(func.count(func.distinct(YuqingPostTerm.post_id)))).scalar_one()
    )
    total_posts = int(
        db.execute(
            select(func.count()).select_from(YuqingPost).where(YuqingPost.deleted_at.is_(None))
        ).scalar_one()
    )
    return {
        "termRows": term_count,
        "distinctTerms": distinct,
        "indexedPosts": indexed_posts,
        "totalPosts": total_posts,
        "coverage": round(indexed_posts * 100 / total_posts, 2) if total_posts else 0.0,
    }


def rebuild_index(db: Session, *, limit: int = 2000) -> dict[str, Any]:
    """为缺失倒排索引的舆情补写分词表（FR-026 运维动作）。

    原实现内联在路由 `POST /search/rebuild-index` 中，且直接调用 collect_service
    的私有函数；这里下沉到 service 层并改用公开 API。
    """
    indexed = select(YuqingPostTerm.post_id)
    rows = (
        db.execute(
            select(YuqingPost)
            .where(YuqingPost.deleted_at.is_(None), YuqingPost.id.notin_(indexed))
            .order_by(YuqingPost.id.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )

    written = 0
    for post in rows:
        raw = collect_service.RawPost(
            title=post.title,
            content=post.content,
            author=post.author,
            author_id=post.author_id,
            platform_code=post.platform_code,
        )
        collect_service.index_terms(db, post.id, raw)
        written += 1
    db.flush()
    return {"indexedPosts": written, "remaining": max(0, len(rows) - written)}


def semantic_status(db: Session) -> dict[str, Any]:
    """语义检索状态：模型 / 向量数 / 待补齐 / 覆盖率（EDGE-020）。"""
    status = embedding_service.status(db)
    total = int(
        db.execute(
            select(func.count()).select_from(YuqingPost).where(YuqingPost.deleted_at.is_(None))
        ).scalar_one()
    )
    coverage = round(status["cachedVectors"] * 100 / total, 2) if total else 0.0
    return {**status, "totalPosts": total, "coverage": coverage}


def keyword_search(
    db: Session,
    query: str,
    *,
    filters: dict[str, Any] | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    text = normalize_query(query)
    terms = extract_terms(text)

    hits: dict[int, int] = {}
    if terms:
        rows = db.execute(
            select(YuqingPostTerm.post_id, func.count().label("hits"))
            .where(YuqingPostTerm.term.in_(terms))
            .group_by(YuqingPostTerm.post_id)
            .order_by(func.count().desc())
            .limit(TERM_LIMIT)
        ).all()
        hits = {int(post_id): int(count) for post_id, count in rows}

    stmt = post_service.build_query(filters or {})
    if hits:
        stmt = stmt.where(YuqingPost.id.in_(list(hits.keys())))
    else:
        # 倒排表未命中：回退 LIKE（EDGE-029 已限制查询长度，避免全表大范围扫描）
        pattern = f"%{text}%"
        stmt = stmt.where(
            or_(
                YuqingPost.title.like(pattern),
                YuqingPost.content.like(pattern),
                YuqingPost.author.like(pattern),
            )
        )

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(YuqingAnalysis.risk_score.desc(), YuqingPost.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = []
    for post, analysis, _status, subject_word in rows:
        item = post_service.row_to_dict(post, analysis, None, subject_word)
        item["matchHits"] = hits.get(post.id, 0)
        item["matchedTerms"] = [term for term in terms if term in f"{post.title}{post.content}"]
        items.append(item)

    return {
        "mode": "keyword",
        "terms": terms,
        "indexHit": bool(hits),
        "items": items,
        "total": total,
        "page": page,
        "pageSize": page_size,
    }


def semantic_search(
    db: Session,
    query: str,
    *,
    filters: dict[str, Any] | None = None,
    top_k: int = 20,
) -> dict[str, Any]:
    text = normalize_query(query)
    status = embedding_service.status(db)
    if status["pendingCount"] and status["cachedVectors"] == 0:
        # 尚无任何向量时做一次小批量即时补齐，保证首次语义检索可用；
        # 其余向量由定时任务（每 30 分钟）后台补齐，避免请求线程长时间占用（EDGE-020）
        embedding_service.ensure_embeddings(db, limit=200)
        status = embedding_service.status(db)
    items = embedding_service.semantic_search(db, text, top_k=top_k, filters=filters)
    return {
        "mode": "semantic",
        "model": status["model"],
        "preferredModel": status["preferredModel"],
        "vectorCount": status["cachedVectors"],
        "degraded": not status["bgeAvailable"],
        "note": (
            "当前使用本地语义模型 bge-small-zh"
            if status["bgeAvailable"]
            else "当前使用零依赖哈希向量（未安装 sentence-transformers），语义精度有限但可离线运行"
        ),
        "items": items,
        "total": len(items),
    }


def unified_search(
    db: Session,
    query: str,
    *,
    mode: str = "keyword",
    filters: dict[str, Any] | None = None,
    page: int = 1,
    page_size: int = 20,
    top_k: int = 20,
) -> dict[str, Any]:
    if mode == "semantic":
        return semantic_search(db, query, filters=filters, top_k=top_k)
    if mode != "keyword":
        raise E.param_invalid("mode 只能为 keyword 或 semantic")
    return keyword_search(db, query, filters=filters, page=page, page_size=page_size)


def search_suggestions(db: Session, prefix: str, limit: int = 10) -> list[str]:
    """检索建议：主题词 + 倒排表高频词。"""
    text = (prefix or "").strip()
    results: list[str] = []
    if text:
        rows = db.execute(
            select(MonitorSubject.word)
            .where(MonitorSubject.deleted_at.is_(None), MonitorSubject.word.like(f"%{text}%"))
            .limit(limit)
        ).scalars().all()
        results.extend(rows)
        term_rows = db.execute(
            select(YuqingPostTerm.term, func.count().label("cnt"))
            .where(YuqingPostTerm.term.like(f"{text}%"))
            .group_by(YuqingPostTerm.term)
            .order_by(func.count().desc())
            .limit(limit)
        ).all()
        results.extend(term for term, _ in term_rows)
    return list(dict.fromkeys(results))[:limit]
