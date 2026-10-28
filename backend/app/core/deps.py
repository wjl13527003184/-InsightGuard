"""FastAPI 依赖：当前用户解析、RBAC 权限校验、请求元信息。

对应 FR-001（每次请求校验账号状态）、FR-002（接口级 RBAC）。
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Annotated, Callable

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.logging import bind_user
from app.core.security import decode_token
from app.db.session import get_db
from app.models.system import SysPermission, SysUser, sys_role_permission, sys_user_role

bearer_scheme = HTTPBearer(auto_error=False, description="Bearer <access_token>")

SUPER_ROLE_CODE = "super_admin"

#: 权限码缓存 TTL（秒）。每个请求原先都要查「用户 + 角色 + 权限（三表 join）」，
#: 缓存后固定开销降为一次内存读取；角色/权限变更时显式失效（见 system_service）。
PERMISSION_CACHE_TTL_SECONDS = 60
_PERMISSION_CACHE: dict[int, tuple[float, frozenset[str]]] = {}
_PERMISSION_CACHE_LOCK = threading.Lock()


def invalidate_permission_cache(user_id: int | None = None) -> None:
    """失效权限缓存：传 `user_id` 只清该用户，不传则全清。"""
    with _PERMISSION_CACHE_LOCK:
        if user_id is None:
            _PERMISSION_CACHE.clear()
        else:
            _PERMISSION_CACHE.pop(user_id, None)


@dataclass
class CurrentUser:
    id: int
    username: str
    nickname: str
    dept: str | None
    roles: list[str] = field(default_factory=list)
    permissions: set[str] = field(default_factory=set)

    @property
    def is_super(self) -> bool:
        return SUPER_ROLE_CODE in self.roles

    def has(self, code: str) -> bool:
        return self.is_super or code in self.permissions


#: 超级管理员共用一份「全量权限码」缓存的哨兵键（user_id 从 1 开始，不会冲突）
_SUPER_CACHE_KEY = 0


def _load_permission_codes(db: Session, user_id: int, roles: list[str]) -> set[str]:
    # 超管仍需返回全量权限码（`/auth/me` 的接口契约），但所有超管共用一份缓存，
    # 不再每请求把整张权限表捞一遍。
    is_super = SUPER_ROLE_CODE in roles
    cache_key = _SUPER_CACHE_KEY if is_super else user_id

    now_ts = time.monotonic()
    with _PERMISSION_CACHE_LOCK:
        cached = _PERMISSION_CACHE.get(cache_key)
    if cached is not None and now_ts - cached[0] < PERMISSION_CACHE_TTL_SECONDS:
        return set(cached[1])

    if is_super:
        stmt = select(SysPermission.code).where(SysPermission.deleted_at.is_(None))
    else:
        stmt = (
            select(SysPermission.code)
            .join(sys_role_permission, sys_role_permission.c.permission_id == SysPermission.id)
            .join(sys_user_role, sys_user_role.c.role_id == sys_role_permission.c.role_id)
            .where(sys_user_role.c.user_id == user_id, SysPermission.deleted_at.is_(None))
        )
    codes = set(db.execute(stmt).scalars().all())
    with _PERMISSION_CACHE_LOCK:
        _PERMISSION_CACHE[cache_key] = (now_ts, frozenset(codes))
    return codes


def resolve_user_by_token(db: Session, token: str) -> CurrentUser:
    try:
        payload = decode_token(token)
    except jwt.ExpiredSignatureError as exc:
        raise E.token_expired() from exc
    except jwt.PyJWTError as exc:
        raise E.BizError("登录凭证无效，请重新登录", E.Err.TOKEN_INVALID, 401) from exc

    if payload.get("type") != "access":
        raise E.BizError("登录凭证类型错误", E.Err.TOKEN_INVALID, 401)

    user = db.get(SysUser, int(payload.get("sub", 0)))
    # EDGE-022：账号被禁用或删除后在途 token 立即失效
    if user is None or user.deleted_at is not None:
        raise E.BizError("账号不存在或已被删除", E.Err.TOKEN_INVALID, 401)
    if user.status != 1:
        raise E.account_disabled()
    roles = [role.code for role in user.roles if role.deleted_at is None]
    return CurrentUser(
        id=user.id,
        username=user.username,
        nickname=user.nickname or user.username,
        dept=user.dept,
        roles=roles,
        permissions=_load_permission_codes(db, user.id, roles),
    )


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> CurrentUser:
    if credentials is None or not credentials.credentials:
        raise E.BizError("请先登录", E.Err.TOKEN_INVALID, 401)
    user = resolve_user_by_token(db, credentials.credentials)
    bind_user(user.username)
    return user


def require_permission(*codes: str) -> Callable[[CurrentUser], CurrentUser]:
    """接口级鉴权依赖：任意一个权限码命中即通过。"""

    def _checker(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if not codes or any(user.has(code) for code in codes):
            return user
        raise E.forbidden(f"缺少权限：{' / '.join(codes)}")

    return _checker


def require_super(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    if not user.is_super:
        raise E.forbidden("仅超级管理员可执行该操作")
    return user


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "-"


def client_ua(request: Request) -> str:
    return (request.headers.get("user-agent") or "-")[:512]
