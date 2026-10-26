"""内容审核接口（v1.27）：审核流水、审核统计与人工复核。

权限：
  - `moderation:log`    查看审核流水与统计；
  - `moderation:review` 人工复核裁决（确认放行 / 判为误报）。

与 `/system/logs`（人工操作审计）互补：这里看的是**内容判定**，
能回答「这条为什么被冻结、命中哪个词的哪种写法、当时哪版规则」。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.deps import CurrentUser, require_permission
from app.core.response import ok
from app.core.response import page as page_payload
from app.db.session import get_db
from app.models.post import YuqingPost
from app.services import audit, moderation_service

router = APIRouter(tags=["内容审核"])


class ReviewIn(BaseModel):
    action: str = Field(description="confirm 确认真实 / reject 判为误报")
    reason: str | None = Field(default=None, max_length=255)


@router.get("/moderation/logs", summary="审核流水（按结论/关键词/平台筛选）")
def list_logs(
    _: Annotated[CurrentUser, Depends(require_permission("moderation:log", "system:log"))],
    db: Annotated[Session, Depends(get_db)],
    conclusion: str | None = Query(default=None, description="pass / review / block"),
    keyword: str | None = Query(default=None, description="命中词模糊匹配"),
    platform: str | None = Query(default=None),
    reviewStatus: str | None = Query(default=None, description="pending / confirmed / rejected / none"),
    days: int = Query(default=7, ge=0, le=180),
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=200),
) -> dict:
    items, total = moderation_service.list_logs(
        db,
        conclusion=conclusion,
        keyword=keyword,
        platform_code=platform,
        review_status=reviewStatus,
        days=days,
        page=page,
        page_size=pageSize,
    )
    return ok(page_payload(items, total, page, pageSize))


@router.get("/moderation/stats", summary="审核统计（结论分布 / 待复核数 / 命中词 Top / 变体占比）")
def stats(
    _: Annotated[CurrentUser, Depends(require_permission("moderation:log", "system:log"))],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=7, ge=1, le=180),
) -> dict:
    payload = moderation_service.logs_stats(db, days=days)
    block_weight, review_weight = moderation_service.thresholds(db)
    payload["thresholds"] = {"block": block_weight, "review": review_weight}
    return ok(payload)


@router.get("/moderation/pending", summary="待人工复核队列（冻结优先）")
def pending(
    _: Annotated[CurrentUser, Depends(require_permission("moderation:review", "moderation:log"))],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=200),
) -> dict:
    items, total = moderation_service.list_pending(db, page=page, page_size=pageSize)
    return ok(page_payload(items, total, page, pageSize))


@router.post("/moderation/{post_id}/review", summary="人工复核裁决")
def review(
    post_id: int,
    payload: ReviewIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("moderation:review"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    post = db.execute(
        select(YuqingPost).where(YuqingPost.id == post_id, YuqingPost.deleted_at.is_(None))
    ).scalar_one_or_none()
    if post is None:
        raise E.not_found("舆情不存在")
    if payload.action not in ("confirm", "reject"):
        raise E.param_invalid("action 只能是 confirm 或 reject")

    result = moderation_service.review(
        db, post, action=payload.action, user=user, reason=payload.reason
    )
    audit.record(
        db,
        module="moderation",
        action=f"review:{payload.action}",
        user=user,
        target_type="yuqing_post",
        target_id=post_id,
        before={"conclusion": post.moderation_conclusion},
        after={"reviewStatus": result["reviewStatus"], "conclusion": result["conclusion"]},
        params={"reason": payload.reason},
        request=request,
    )
    db.commit()
    return ok(result)
