"""认证服务：登录、令牌刷新、菜单树、账号锁定与限流（FR-001/FR-002、NFR-006）。"""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import timedelta
from typing import Any

import jwt
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.config import settings
from app.core.deps import CurrentUser, client_ip, resolve_user_by_token
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    mask_partial_fields,
    verify_password,
)
from app.core.timeutil import now
from app.models.system import SysPermission, SysUser
from app.services import audit, captcha_service

logger = get_logger(__name__)

#: 登录频率限制（进程内滑动窗口，单机足够；多实例部署时应替换为 Redis）
_login_attempts: dict[str, deque[float]] = defaultdict(deque)
#: 续期接口频率限制（v1.31）：与登录分开计数，避免正常续期挤占登录额度
_refresh_attempts: dict[str, deque[float]] = defaultdict(deque)


def _sliding_window_guard(
    bucket: dict[str, deque[float]], ip: str, limit: int, message: str
) -> None:
    """进程内滑动窗口限流：60 秒内同一 key 超过 limit 次即拒绝。"""
    import time

    window = bucket[ip]
    threshold = time.time() - 60
    while window and window[0] < threshold:
        window.popleft()
    if len(window) >= limit:
        raise E.too_many_requests(message)
    window.append(time.time())


def _check_rate_limit(ip: str) -> None:
    _sliding_window_guard(
        _login_attempts, ip, settings.LOGIN_RATE_LIMIT_PER_MINUTE, "登录过于频繁，请稍后再试"
    )


def check_refresh_rate_limit(ip: str) -> None:
    """续期接口限流：前端单飞后正常每 2 小时 1 次，触发上限基本只可能是探测/爆破。"""
    _sliding_window_guard(
        _refresh_attempts, ip, settings.REFRESH_RATE_LIMIT_PER_MINUTE, "续期过于频繁，请稍后再试"
    )


def _token_payload(user: SysUser) -> dict[str, Any]:
    roles = [role.code for role in user.roles if role.deleted_at is None]
    return {
        "accessToken": create_access_token(user.id, user.username, roles),
        "refreshToken": create_refresh_token(user.id),
        "tokenType": "Bearer",
        "expiresIn": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        #: 刷新令牌有效期（秒）：前端据此提示「连续 N 天无操作需重新登录」
        "refreshExpiresIn": settings.REFRESH_TOKEN_EXPIRE_MINUTES * 60,
        "user": {
            "id": user.id,
            "username": user.username,
            "nickname": user.nickname,
            "dept": user.dept,
            "roles": roles,
        },
    }


def login(
    db: Session,
    username: str,
    password: str,
    request: Request | None = None,
    *,
    captcha_id: str | None = None,
    captcha_code: str | None = None,
) -> dict[str, Any]:
    ip = client_ip(request) if request else "-"
    # v1.20：验证码先于账号密码校验，避免用错误口令探测账号是否存在
    try:
        captcha_service.verify(captcha_id, captcha_code, ip=ip, username=username)
    except E.BizError as exc:
        logger.warning("登录验证码校验未通过", extra={"ip": ip, "username": username, "reason": exc.message})
        raise
    _check_rate_limit(ip)

    user = db.execute(
        select(SysUser).where(SysUser.username == username.strip(), SysUser.deleted_at.is_(None))
    ).scalar_one_or_none()

    if user is None:
        audit.record(
            db, module="auth", action="login", request=request, result=0,
            error_msg="账号不存在", operator_name=username,
        )
        raise E.auth_failed()

    # EDGE-023：锁定期内直接拒绝
    if user.locked_until and user.locked_until > now():
        remain = int((user.locked_until - now()).total_seconds() // 60) + 1
        raise E.account_locked(remain, f"密码错误次数过多，请 {remain} 分钟后再试")

    if user.status != 1:
        audit.record(db, module="auth", action="login", user=CurrentUser(
            id=user.id, username=user.username, nickname=user.nickname, dept=user.dept,
        ), request=request, result=0, error_msg="账号已禁用")
        raise E.account_disabled()

    if not verify_password(password, user.password_hash):
        user.login_fail_count = (user.login_fail_count or 0) + 1
        locked = False
        if user.login_fail_count >= settings.LOGIN_MAX_FAIL:
            user.locked_until = now() + timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
            user.login_fail_count = 0
            locked = True
        audit.record(
            db, module="auth", action="login", request=request, result=0,
            error_msg="密码错误" + ("，账号已锁定" if locked else ""), operator_name=user.username,
        )
        db.commit()  # 失败计数必须落库，因此显式提交后再抛错
        if locked:
            raise E.account_locked(settings.LOGIN_LOCK_MINUTES)
        raise E.auth_failed()

    # 登录成功：重置计数与锁定，记录最后登录
    user.login_fail_count = 0
    user.locked_until = None
    user.last_login_at = now()
    _login_attempts.pop(ip, None)
    payload = _token_payload(user)
    audit.record(
        db,
        module="auth",
        action="login",
        user=CurrentUser(
            id=user.id, username=user.username, nickname=user.nickname, dept=user.dept,
            roles=[role.code for role in user.roles if role.deleted_at is None],
        ),
        request=request,
        after={"lastLoginAt": user.last_login_at.strftime("%Y-%m-%d %H:%M:%S")},
    )
    return payload


def refresh(db: Session, refresh_token: str) -> dict[str, Any]:
    try:
        payload = decode_token(refresh_token)
    except jwt.ExpiredSignatureError as exc:
        raise E.token_expired("登录状态已过期，请重新登录") from exc
    except jwt.PyJWTError as exc:
        raise E.BizError("刷新凭证无效", E.Err.TOKEN_INVALID, 401) from exc

    if payload.get("type") != "refresh":
        raise E.BizError("刷新凭证类型错误", E.Err.TOKEN_INVALID, 401)

    user = db.get(SysUser, int(payload.get("sub", 0)))
    if user is None or user.deleted_at is not None:
        raise E.BizError("账号不存在或已被删除", E.Err.TOKEN_INVALID, 401)
    if user.status != 1:
        raise E.account_disabled()
    return _token_payload(user)


def build_menu(db: Session, user: CurrentUser) -> list[dict[str, Any]]:
    """按权限组装菜单树（FR-002）。"""
    rows = (
        db.execute(
            select(SysPermission)
            .where(SysPermission.deleted_at.is_(None), SysPermission.type == "menu")
            .order_by(SysPermission.sort, SysPermission.id)
        )
        .scalars()
        .all()
    )
    allowed = [row for row in rows if user.has(row.code)]
    allowed_ids = {row.id for row in allowed}
    nodes = {
        row.id: {
            "id": row.id,
            "code": row.code,
            "name": row.name,
            "path": row.route_path,
            "icon": row.icon,
            "sort": row.sort,
            "parentId": row.parent_id if row.parent_id in allowed_ids else None,
            "children": [],
        }
        for row in allowed
    }
    roots: list[dict[str, Any]] = []
    for node in nodes.values():
        if node["parentId"]:
            nodes[node["parentId"]]["children"].append(node)
        else:
            roots.append(node)

    def _sort(items: list[dict[str, Any]]) -> None:
        items.sort(key=lambda item: (item["sort"], item["id"]))
        for item in items:
            _sort(item["children"])

    _sort(roots)
    return roots


def me(db: Session, user: CurrentUser) -> dict[str, Any]:
    row = db.get(SysUser, user.id)
    return mask_partial_fields({
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "dept": user.dept,
        "email": row.email if row else None,
        "phone": row.phone if row else None,
        "roles": user.roles,
        "permissions": sorted(user.permissions),
        "lastLoginAt": row.last_login_at.strftime("%Y-%m-%d %H:%M:%S") if row and row.last_login_at else None,
        "menu": build_menu(db, user),
    })


def resolve(token: str, db: Session) -> CurrentUser:
    return resolve_user_by_token(db, token)
