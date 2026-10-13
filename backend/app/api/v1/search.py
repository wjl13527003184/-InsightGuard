"""关键词与语义搜索接口（FR-026 / FR-027）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.response import ok
from app.core.timeutil import parse_datetime
from app.db.session import get_db
from app.models.post import YuqingPost, YuqingPostTerm
from app.services import audit, collect_service, post_service, search_service
from app.services.matcher import segment

router = APIRouter(tags=["检索"])


@router.get("/search", summary="舆情检索（keyword / semantic）")
def search(
    _: Annotated[CurrentUser, Depends(require_permission("monitor:list", "search:semantic"))],
    db: Annotated[Session, Depends(get_db)],
    q: str = Query(..., description="检索内容，最长 100 字"),
    mode: str = Query(default="keyword", description="keyword / semantic"),
    platform: str | None = None,
    subjectId: int | None = None,
    negativeLevel: str | None = None,
    emotionLevel: str | None = None,
    riskMin: int | None = None,
    riskMax: int | None = None,
    startTime: str | None = None,
    endTime: str | None = None,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=200),
    topK: int = Query(default=20, ge=1, le=50, description="语义检索返回条数"),
) -> dict:
    filters: dict[str, Any] = {
        "platform": platform,
        "subjectId": subjectId,
        "negativeLevel": negativeLevel,
        "emotionLevel": emotionLevel,
        "riskMin": riskMin,
        "riskMax": riskMax,
        "startTime": parse_datetime(startTime),
        "endTime": parse_datetime(endTime),
    }
    return ok(
        search_service.unified_search(
            db, q, mode=mode, filters=filters, page=page, page_size=pageSize, top_k=topK
        )
    )


@router.get("/search/suggest", summary="检索建议（主体词 + 倒排高频词）")
def suggest(
    _: Annotated[CurrentUser, Depends(require_permission("monitor:list"))],
    db: Annotated[Session, Depends(get_db)],
    prefix: str = Query(default="", max_length=50),
    limit: int = Query(default=10, ge=1, le=30),
) -> dict:
    return ok(search_service.search_suggestions(db, prefix, limit))


@router.get("/search/index-stats", summary="索引覆盖情况")
def index_stats(
    _: Annotated[CurrentUser, Depends(require_permission("monitor:list", "system:config"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(search_service.index_stats(db))


@router.post("/search/rebuild-index", summary="重建倒排索引（对缺失索引的舆情补写分词表）")
def rebuild_index(
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:config", "collect:import"))],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=2000, ge=1, le=20000),
) -> dict:
    indexed = select(YuqingPostTerm.post_id)
    rows = db.execute(
        select(YuqingPost)
        .where(YuqingPost.deleted_at.is_(None), YuqingPost.id.notin_(indexed))
        .order_by(YuqingPost.id.desc())
        .limit(limit)
    ).scalars().all()

    written = 0
    for post in rows:
        raw = collect_service.RawPost(
            title=post.title, content=post.content, author=post.author,
            author_id=post.author_id, platform_code=post.platform_code,
        )
        collect_service._index_terms(db, post.id, raw)
        written += 1
    db.flush()
    audit.record(
        db, module="search", action="rebuild-index", user=user, after={"posts": written}, request=request
    )
    return ok({"indexedPosts": written, "remaining": max(0, len(rows) - written)})


@router.post("/search/tokenize", summary="分词预览（调试与规则调试用）")
def tokenize(
    _: Annotated[CurrentUser, Depends(require_permission("monitor:list"))],
    text: str = Query(..., max_length=500),
) -> dict:
    return ok({
        "text": text,
        "tokens": [{"word": word, "start": start, "end": end} for word, start, end in segment(text)],
        "terms": search_service.extract_terms(text),
    })


@router.get("/search/semantic-status", summary="语义检索状态（模型 / 向量数 / 待补齐）")
def semantic_status(
    _: Annotated[CurrentUser, Depends(require_permission("search:semantic", "analysis:view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.services import embedding_service

    status = embedding_service.status(db)
    total = int(
        db.execute(
            select(func.count()).select_from(YuqingPost).where(YuqingPost.deleted_at.is_(None))
        ).scalar_one()
    )
    return ok({**status, "totalPosts": total, "coverage": round(status["cachedVectors"] * 100 / total, 2) if total else 0.0})
