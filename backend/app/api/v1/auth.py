"""认证与身份接口（FR-001 / FR-002）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, client_ip, get_current_user
from app.core.response import ok
from app.db.session import get_db
from app.services import audit, auth_service, captcha_service

router = APIRouter(prefix="/auth", tags=["认证与身份"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64, description="登录账号")
    password: str = Field(min_length=1, max_length=64, description="密码")
    # v1.20 增量：验证码字段可选（保持旧客户端 schema 兼容），
    # 但 CAPTCHA_ENABLED=true 时缺失会返回 40004 并阻止登录。
    captchaId: str | None = Field(default=None, max_length=64, description="验证码标识，取自 GET /auth/captcha")
    captchaCode: str | None = Field(default=None, max_length=16, description="验证码字符，大小写不敏感")


class RefreshIn(BaseModel):
    refreshToken: str = Field(min_length=10, description="刷新令牌")


@router.get("/captcha", summary="获取登录图形验证码（有效期 + 一次性）")
def captcha(
    request: Request,
    response: Response,
    username: str | None = Query(default=None, max_length=64, description="用于同账号维度的频率限制"),
) -> dict:
    # 验证码不可缓存：同一 captchaId 只能使用一次，缓存会导致前端拿到已失效的答案
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return ok(captcha_service.create(client_ip(request), username))


@router.post("/login", summary="登录并签发令牌（校验图形验证码）")
def login(payload: LoginIn, request: Request, db: Annotated[Session, Depends(get_db)]) -> dict:
    return ok(
        auth_service.login(
            db,
            payload.username,
            payload.password,
            request,
            captcha_id=payload.captchaId,
            captcha_code=payload.captchaCode,
        )
    )


@router.post("/refresh", summary="刷新访问令牌（v1.31：前端临期静默续期）")
def refresh(
    payload: RefreshIn, request: Request, db: Annotated[Session, Depends(get_db)]
) -> dict:
    # 续期不需要旧 access token（它可能刚好过期），只校验 refreshToken 本身；
    # 因此这里单独限流，防止被当作令牌爆破入口。
    auth_service.check_refresh_rate_limit(client_ip(request))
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
