"""关键词与触发规则接口（FR-007 ~ FR-010）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user, require_permission
from app.core.response import ok
from app.core.response import page as page_payload
from app.db.session import get_db
from app.services import audit, keyword_service

router = APIRouter(prefix="/keywords", tags=["舆情关键词"])


class SubjectIn(BaseModel):
    word: str | None = Field(default=None, max_length=128)
    alias: str | None = Field(default=None, max_length=255)
    category: str | None = Field(default=None, max_length=64)
    ownerDept: str | None = Field(default=None, max_length=64)
    senseLevel: int | None = Field(default=None, ge=1, le=3)
    isEnabled: bool | None = None
    version: int | None = None


class NegativeWordIn(BaseModel):
    word: str | None = Field(default=None, max_length=64)
    weight: float | None = Field(default=None, ge=0, le=9.99)
    category: str | None = Field(default=None, max_length=64)
    isEnabled: bool | None = None
    source: str | None = Field(default=None, max_length=16)
    version: int | None = None


class RuleIn(BaseModel):
    subjectId: int | None = None
    negativeWordId: int | None = None
    matchWindow: int | None = Field(default=None, ge=0, le=500)
    enableNegation: bool | None = None
    whitelist: str | None = None
    minWeight: float | None = Field(default=None, ge=0, le=9.99)
    isEnabled: bool | None = None
    version: int | None = None


class WhitelistIn(BaseModel):
    phrase: str = Field(min_length=1, max_length=128)
    reason: str | None = Field(default=None, max_length=255)


class ApplyIn(BaseModel):
    words: list[dict[str, Any]] = Field(min_length=1)


def _subject_dict(row) -> dict[str, Any]:
    return {
        "id": row.id,
        "word": row.word,
        "alias": row.alias,
        "category": row.category,
        "ownerDept": row.owner_dept,
        "senseLevel": row.sense_level,
        "isEnabled": bool(row.is_enabled),
        "hitCount": int(row.hit_count or 0),
        "lastHitAt": row.last_hit_at.strftime("%Y-%m-%d %H:%M:%S") if row.last_hit_at else None,
        "version": row.version,
    }


def _word_dict(row) -> dict[str, Any]:
    return {
        "id": row.id,
        "word": row.word,
        "weight": float(row.weight or 0),
        "category": row.category,
        "source": row.source,
        "isEnabled": bool(row.is_enabled),
        "hitCount": int(row.hit_count or 0),
        "version": row.version,
    }


# ---------------------------------------------------------------- 主体词


@router.get("/subjects", summary="主体词列表")
def list_subjects(
    _: Annotated[CurrentUser, Depends(require_permission("system:keyword", "monitor:list"))],
    db: Annotated[Session, Depends(get_db)],
    keyword: str | None = None,
    isEnabled: int | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    rows, total = keyword_service.list_subjects(
        db, keyword=keyword, is_enabled=isEnabled, page=page, page_size=pageSize
    )
    return ok(page_payload([_subject_dict(row) for row in rows], total, page, pageSize))


@router.post("/subjects", summary="新增主体词")
def create_subject(
    payload: SubjectIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = keyword_service.create_subject(db, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="keywords", action="subject:create", user=user, target_type="monitor_subject",
        target_id=row.id, after={"word": row.word}, request=request,
    )
    return ok(_subject_dict(row))


@router.put("/subjects/{subject_id}", summary="更新主体词（乐观锁）")
def update_subject(
    subject_id: int,
    payload: SubjectIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = keyword_service.update_subject(db, subject_id, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="keywords", action="subject:update", user=user, target_type="monitor_subject",
        target_id=subject_id, after={"word": row.word, "isEnabled": bool(row.is_enabled)}, request=request,
    )
    return ok(_subject_dict(row))


@router.delete("/subjects/{subject_id}", summary="删除主体词")
def delete_subject(
    subject_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    keyword_service.delete_subject(db, subject_id)
    audit.record(
        db, module="keywords", action="subject:delete", user=user, target_type="monitor_subject",
        target_id=subject_id, request=request,
    )
    return ok({"id": subject_id})


# ---------------------------------------------------------------- 负面词


@router.get("/negative-words", summary="负面触发词列表")
def list_negative_words(
    _: Annotated[CurrentUser, Depends(require_permission("system:keyword", "monitor:list"))],
    db: Annotated[Session, Depends(get_db)],
    keyword: str | None = None,
    isEnabled: int | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    rows, total = keyword_service.list_negative_words(
        db, keyword=keyword, is_enabled=isEnabled, page=page, page_size=pageSize
    )
    return ok(page_payload([_word_dict(row) for row in rows], total, page, pageSize))


@router.post("/negative-words", summary="新增负面触发词")
def create_negative_word(
    payload: NegativeWordIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = keyword_service.create_negative_word(db, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="keywords", action="negative-word:create", user=user,
        target_type="monitor_negative_word", target_id=row.id, after={"word": row.word}, request=request,
    )
    return ok(_word_dict(row))


@router.put("/negative-words/{word_id}", summary="更新负面触发词（乐观锁）")
def update_negative_word(
    word_id: int,
    payload: NegativeWordIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = keyword_service.update_negative_word(db, word_id, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="keywords", action="negative-word:update", user=user,
        target_type="monitor_negative_word", target_id=word_id,
        after={"word": row.word, "weight": float(row.weight or 0)}, request=request,
    )
    return ok(_word_dict(row))


@router.delete("/negative-words/{word_id}", summary="删除负面触发词")
def delete_negative_word(
    word_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    keyword_service.delete_negative_word(db, word_id)
    audit.record(
        db, module="keywords", action="negative-word:delete", user=user,
        target_type="monitor_negative_word", target_id=word_id, request=request,
    )
    return ok({"id": word_id})


# ---------------------------------------------------------------- 组合规则


@router.get("/rules", summary="组合规则列表")
def list_rules(
    _: Annotated[CurrentUser, Depends(require_permission("system:keyword", "monitor:list"))],
    db: Annotated[Session, Depends(get_db)],
    subjectId: int | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    items, total = keyword_service.list_rules(db, subject_id=subjectId, page=page, page_size=pageSize)
    return ok(page_payload(items, total, page, pageSize))


@router.post("/rules", summary="新增组合规则")
def create_rule(
    payload: RuleIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = keyword_service.upsert_rule(db, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="keywords", action="rule:create", user=user, target_type="monitor_keyword_rule",
        target_id=row.id, request=request,
    )
    return ok({"id": row.id})


@router.put("/rules/{rule_id}", summary="更新组合规则")
def update_rule(
    rule_id: int,
    payload: RuleIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = keyword_service.upsert_rule(db, payload.model_dump(exclude_none=True), rule_id=rule_id)
    audit.record(
        db, module="keywords", action="rule:update", user=user, target_type="monitor_keyword_rule",
        target_id=rule_id, request=request,
    )
    return ok({"id": row.id})


@router.delete("/rules/{rule_id}", summary="删除组合规则")
def delete_rule(
    rule_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    keyword_service.delete_rule(db, rule_id)
    audit.record(
        db, module="keywords", action="rule:delete", user=user, target_type="monitor_keyword_rule",
        target_id=rule_id, request=request,
    )
    return ok({"id": rule_id})


# ---------------------------------------------------------------- 白名单


@router.get("/whitelist", summary="白名单列表")
def list_whitelist(
    _: Annotated[CurrentUser, Depends(require_permission("system:keyword", "monitor:list"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    rows = keyword_service.list_whitelist(db)
    return ok([
        {
            "id": row.id,
            "phrase": row.phrase,
            "reason": row.reason,
            "isEnabled": bool(row.is_enabled),
        }
        for row in rows
    ])


@router.post("/whitelist", summary="新增白名单短语")
def create_whitelist(
    payload: WhitelistIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = keyword_service.create_whitelist(db, payload.phrase, payload.reason)
    audit.record(
        db, module="keywords", action="whitelist:create", user=user, target_type="monitor_whitelist",
        target_id=row.id, after={"phrase": row.phrase}, request=request,
    )
    return ok({"id": row.id})


@router.delete("/whitelist/{item_id}", summary="删除白名单短语")
def delete_whitelist(
    item_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    keyword_service.delete_whitelist(db, item_id)
    audit.record(
        db, module="keywords", action="whitelist:delete", user=user, target_type="monitor_whitelist",
        target_id=item_id, request=request,
    )
    return ok({"id": item_id})


# ---------------------------------------------------------------- 统计与推荐


@router.get("/stats", summary="关键词命中统计与趋势")
def stats(
    _: Annotated[CurrentUser, Depends(require_permission("system:keyword", "monitor:list"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(7, ge=1, le=90),
    subjectId: int | None = None,
) -> dict:
    return ok(keyword_service.keyword_stats(db, days=days, subject_id=subjectId))


@router.post("/recommend", summary="AI 推荐关联负面词（不可用时退化为词频统计）")
def recommend(
    _: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
    subjectId: int = Query(..., description="主体词 ID"),
    topN: int = Query(10, ge=1, le=50),
) -> dict:
    return ok(keyword_service.recommend_negative_words(db, subject_id=subjectId, top_n=topN))


@router.post("/recommend/apply", summary="采纳推荐的负面词")
def apply_recommend(
    payload: ApplyIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:keyword"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    rows = keyword_service.apply_recommendations(db, payload.words)
    audit.record(
        db, module="keywords", action="recommend:apply", user=user,
        after={"created": [row.word for row in rows]}, request=request,
    )
    return ok({"created": [row.word for row in rows], "count": len(rows)})


@router.get("/matcher/status", summary="匹配引擎状态（规则数 / 灵敏度）")
def matcher_status(
    _: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.services import config_service

    return ok({
        "ruleCount": keyword_service.matcher_rule_count(db),
        "senseLevel": config_service.sense_level(db),
        "senseLabel": {1: "低灵敏（精准打击）", 2: "中灵敏", 3: "高灵敏（疑似即入库）"}[config_service.sense_level(db)],
    })
