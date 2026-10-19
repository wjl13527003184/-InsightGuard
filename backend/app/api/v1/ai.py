"""快捷 AI 问答与站内消息中心接口（FR-046 / FR-048）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user, require_permission
from app.core.response import ok
from app.core.response import page as page_payload
from app.db.session import get_db
from app.services import ai_service, audit

router = APIRouter(tags=["AI 问答与消息"])


class AskIn(BaseModel):
    question: str = Field(default="", max_length=300)
    template: str | None = Field(default=None, description="daily / weekly / risk")


class ReadIn(BaseModel):
    ids: list[int] = Field(default_factory=list, description="为空表示全部标记已读")


@router.get("/ai/ask", summary="快捷 AI 问答（GET 便于直接分享链接）")
def ask_get(
    _: Annotated[CurrentUser, Depends(require_permission("ai:ask"))],
    db: Annotated[Session, Depends(get_db)],
    question: str = Query(default="", max_length=300),
    template: str | None = None,
) -> dict:
    return ok(ai_service.ask(db, question, template))


@router.post("/ai/ask", summary="快捷 AI 问答")
def ask_post(
    payload: AskIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("ai:ask"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    result = ai_service.ask(db, payload.question, payload.template)
    audit.record(
        db, module="ai", action="ask", user=user,
        after={"question": result["question"], "modelVersion": result["modelVersion"]},
        request=request,
    )
    return ok(result)


@router.get("/ai/templates", summary="快捷提问模板")
def templates(
    _: Annotated[CurrentUser, Depends(get_current_user)],
) -> dict:
    return ok(ai_service.templates())


@router.get("/ai/status", summary="AI 能力状态（是否启用 / 熔断 / 模型）")
def status(
    _: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.services import llm

    return ok(llm.llm_status())


@router.get("/messages", summary="站内消息列表")
def list_messages(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    unreadOnly: bool = False,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=100),
) -> dict:
    items, total = ai_service.list_messages(
        db, user.id, unread_only=unreadOnly, page=page, page_size=pageSize
    )
    return ok(page_payload(items, total, page, pageSize))


@router.get("/messages/unread-count", summary="未读消息数")
def unread_count(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok({"unread": ai_service.unread_count(db, user.id)})


@router.put("/messages/read", summary="标记消息已读")
def mark_read(
    payload: ReadIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok({"updated": ai_service.mark_read(db, user.id, payload.ids or None)})
