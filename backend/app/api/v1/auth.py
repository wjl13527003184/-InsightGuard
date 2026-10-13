"""认证与身份接口（FR-001 / FR-002）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user
from app.core.response import ok
from app.db.session import get_db
from app.services import auth_service, audit

router = APIRouter(prefix="/auth", tags=["认证与身份"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64, description="登录账号")
    password: str = Field(min_length=1, max_length=64, description="密码")


class RefreshIn(BaseModel):
    refreshToken: str = Field(min_length=10, description="刷新令牌")


@router.post("/login", summary="登录并签发令牌")
def login(payload: LoginIn, request: Request, db: Annotated[Session, Depends(get_db)]) -> dict:
    return ok(auth_service.login(db, payload.username, payload.password, request))


@router.post("/refresh", summary="刷新访问令牌")
def refresh(payload: RefreshIn, db: Annotated[Session, Depends(get_db)]) -> dict:
    return ok(auth_service.refresh(db, payload.refreshToken))


@router.get("/me", summary="当前用户信息、权限与菜单树")
def me(user: Annotated[CurrentUser, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict:
    return ok(auth_service.me(db, user))


@router.post("/logout", summary="退出登录（前端清理令牌）")
def logout(
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    audit.record(db, module="auth", action="logout", user=user, request=request)
    return ok({"message": "已退出登录，请在前端清除本地令牌"})
