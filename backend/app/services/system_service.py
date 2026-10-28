"""系统管理服务：用户、角色、权限、配置与操作日志（FR-040 / FR-041 / FR-042）。"""

from __future__ import annotations

import csv
import io
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.deps import CurrentUser, invalidate_permission_cache
from app.core.security import (
    hash_password,
    is_masked,
    mask_dict,
    mask_partial_fields,
    password_strength_error,
)
from app.core.timeutil import now
from app.models.system import (
    SysConfig,
    SysDictItem,
    SysOperationLog,
    SysPermission,
    SysRole,
    SysUser,
    sys_role_permission,
    sys_user_role,
)
from app.services import config_service

SUPER_ROLE_CODE = "super_admin"


# ---------------------------------------------------------------- 用户


def _user_to_dict(user: SysUser) -> dict[str, Any]:
    return mask_partial_fields({
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "email": user.email,
        "phone": user.phone,
        "dept": user.dept,
        "status": user.status,
        "roles": [
            {"id": role.id, "code": role.code, "name": role.name}
            for role in user.roles
            if role.deleted_at is None
        ],
        "roleCodes": [role.code for role in user.roles if role.deleted_at is None],
        "lastLoginAt": user.last_login_at.strftime("%Y-%m-%d %H:%M:%S") if user.last_login_at else None,
        "lockedUntil": user.locked_until.strftime("%Y-%m-%d %H:%M:%S") if user.locked_until else None,
        "remark": user.remark,
        "version": user.version,
        "createdAt": user.created_at.strftime("%Y-%m-%d %H:%M:%S") if user.created_at else None,
    })


def list_users(
    db: Session, *, keyword: str | None = None, status: int | None = None,
    dept: str | None = None, role_code: str | None = None, page: int = 1, page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(SysUser).where(SysUser.deleted_at.is_(None))
    if keyword:
        pattern = f"%{keyword}%"
        stmt = stmt.where(or_(SysUser.username.like(pattern), SysUser.nickname.like(pattern)))
    if status is not None:
        stmt = stmt.where(SysUser.status == status)
    if dept:
        stmt = stmt.where(SysUser.dept == dept)
    if role_code:
        stmt = (
            stmt.join(sys_user_role, sys_user_role.c.user_id == SysUser.id)
            .join(SysRole, SysRole.id == sys_user_role.c.role_id)
            .where(SysRole.code == role_code)
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(stmt.order_by(SysUser.id).offset((page - 1) * page_size).limit(page_size))
        .scalars()
        .unique()
        .all()
    )
    return [_user_to_dict(row) for row in rows], int(total)


def _load_roles(db: Session, role_ids: list[int]) -> list[SysRole]:
    if not role_ids:
        return []
    rows = db.execute(
        select(SysRole).where(SysRole.id.in_(role_ids), SysRole.deleted_at.is_(None))
    ).scalars().all()
    if len(rows) != len(set(role_ids)):
        raise E.param_invalid("存在无效的角色 ID")
    return list(rows)


def create_user(db: Session, payload: dict[str, Any]) -> SysUser:
    username = (payload.get("username") or "").strip()
    if not username:
        raise E.param_invalid("登录账号不能为空")
    if not username.replace("_", "").replace("-", "").isalnum():
        raise E.param_invalid("登录账号只能包含字母、数字、下划线与连字符")
    dup = db.execute(
        select(SysUser.id).where(SysUser.username == username, SysUser.deleted_at.is_(None))
    ).scalar_one_or_none()
    if dup:
        raise E.duplicate(f"账号「{username}」已存在")

    password = payload.get("password")
    if not password:
        raise E.param_invalid("初始密码必填")
    if (msg := password_strength_error(password)):
        raise E.param_invalid(msg)

    user = SysUser(
        username=username,
        password_hash=hash_password(password),
        nickname=payload.get("nickname") or username,
        email=payload.get("email"),
        phone=payload.get("phone"),
        dept=payload.get("dept"),
        status=1 if payload.get("status", 1) in (1, True) else 0,
        remark=payload.get("remark"),
        ext_json=payload.get("extJson"),
    )
    user.roles = _load_roles(db, list(payload.get("roleIds") or []))
    if not user.roles:
        raise E.param_invalid("请至少分配一个角色")
    db.add(user)
    db.flush()
    return user


def update_user(db: Session, user_id: int, payload: dict[str, Any], operator: CurrentUser) -> SysUser:
    user = db.get(SysUser, user_id)
    if user is None or user.deleted_at is not None:
        raise E.not_found("用户不存在")
    if payload.get("version") is not None and user.version != int(payload["version"]):
        raise E.version_conflict()

    if "nickname" in payload:
        user.nickname = payload["nickname"] or user.username
    for field in ("email", "phone", "dept", "remark"):
        if field in payload:
            # 列表接口返回的是脱敏值，编辑表单回填后原样提交会覆盖真实数据，这里直接忽略
            if field in ("email", "phone") and is_masked(payload[field]):
                continue
            setattr(user, field, payload[field])

    if "status" in payload:
        want = 1 if payload["status"] in (1, True) else 0
        if user.id == operator.id and want == 0:
            raise E.state_conflict("不能禁用当前登录账号")
        if want == 0 and SUPER_ROLE_CODE in {role.code for role in user.roles}:
            _ensure_not_last_super(db, exclude_user_id=user.id)
        user.status = want

    if payload.get("roleIds") is not None:
        new_roles = _load_roles(db, list(payload["roleIds"]))
        if not new_roles:
            raise E.param_invalid("请至少保留一个角色")
        had_super = SUPER_ROLE_CODE in {role.code for role in user.roles}
        will_super = SUPER_ROLE_CODE in {role.code for role in new_roles}
        if had_super and not will_super:
            _ensure_not_last_super(db, exclude_user_id=user.id)
        user.roles = new_roles

    user.version = (user.version or 1) + 1
    db.flush()
    # 角色/状态变更后立即失效该用户的权限缓存（TTL 兜底，不依赖过期时间）
    invalidate_permission_cache(user.id)
    return user


def _ensure_not_last_super(db: Session, *, exclude_user_id: int) -> None:
    rows = (
        db.execute(
            select(SysUser)
            .join(sys_user_role, sys_user_role.c.user_id == SysUser.id)
            .join(SysRole, SysRole.id == sys_user_role.c.role_id)
            .where(
                SysRole.code == SUPER_ROLE_CODE,
                SysUser.deleted_at.is_(None),
                SysUser.status == 1,
                SysUser.id != exclude_user_id,
            )
        )
        .scalars()
        .unique()
        .all()
    )
    if not rows:
        raise E.state_conflict("系统必须保留至少一名启用状态的超级管理员")


def delete_user(db: Session, user_id: int, operator: CurrentUser) -> None:
    user = db.get(SysUser, user_id)
    if user is None or user.deleted_at is not None:
        raise E.not_found("用户不存在")
    if user.id == operator.id:
        raise E.state_conflict("不能删除当前登录账号")
    if SUPER_ROLE_CODE in {role.code for role in user.roles}:
        _ensure_not_last_super(db, exclude_user_id=user.id)
    user.deleted_at = now()
    user.status = 0
    invalidate_permission_cache(user.id)


def reset_password(db: Session, user_id: int, new_password: str) -> None:
    user = db.get(SysUser, user_id)
    if user is None or user.deleted_at is not None:
        raise E.not_found("用户不存在")
    if (msg := password_strength_error(new_password)):
        raise E.param_invalid(msg)
    user.password_hash = hash_password(new_password)
    user.login_fail_count = 0
    user.locked_until = None


def change_own_password(db: Session, user: CurrentUser, old_password: str, new_password: str) -> None:
    from app.core.security import verify_password

    row = db.get(SysUser, user.id)
    if row is None:
        raise E.not_found("用户不存在")
    if not verify_password(old_password, row.password_hash):
        raise E.param_invalid("原密码不正确")
    if (msg := password_strength_error(new_password)):
        raise E.param_invalid(msg)
    row.password_hash = hash_password(new_password)


# ---------------------------------------------------------------- 角色与权限


def list_roles(db: Session) -> list[dict[str, Any]]:
    roles = (
        db.execute(select(SysRole).where(SysRole.deleted_at.is_(None)).order_by(SysRole.id))
        .scalars()
        .all()
    )
    result = []
    for role in roles:
        user_count = db.execute(
            select(func.count())
            .select_from(sys_user_role)
            .where(sys_user_role.c.role_id == role.id)
        ).scalar_one()
        perms = [p.code for p in role.permissions if p.deleted_at is None]
        result.append(
            {
                "id": role.id,
                "code": role.code,
                "name": role.name,
                "description": role.description,
                "isBuiltin": bool(role.is_builtin),
                "userCount": int(user_count),
                "permissions": perms,
                "permissionCount": len(perms),
                "version": role.version,
            }
        )
    return result


def _sync_role_permissions(db: Session, role: SysRole, codes: list[str]) -> None:
    perms = db.execute(
        select(SysPermission).where(
            SysPermission.code.in_(codes) if codes else False,
            SysPermission.deleted_at.is_(None),
        )
    ).scalars().all()
    found = {p.code for p in perms}
    missing = set(codes) - found
    if missing:
        raise E.param_invalid(f"存在无效的权限码：{', '.join(sorted(missing)[:5])}")
    db.execute(sys_role_permission.delete().where(sys_role_permission.c.role_id == role.id))
    for perm in perms:
        db.execute(sys_role_permission.insert().values(role_id=role.id, permission_id=perm.id))
    # 角色权限矩阵变化影响所有持有该角色的用户，直接全清（条目少，成本可忽略）
    invalidate_permission_cache()


def create_role(db: Session, payload: dict[str, Any]) -> SysRole:
    code = (payload.get("code") or "").strip()
    name = (payload.get("name") or "").strip()
    if not code or not name:
        raise E.param_invalid("角色编码与名称必填")
    dup = db.execute(
        select(SysRole.id).where(SysRole.code == code, SysRole.deleted_at.is_(None))
    ).scalar_one_or_none()
    if dup:
        raise E.duplicate(f"角色编码「{code}」已存在")
    role = SysRole(code=code, name=name, description=payload.get("description"), is_builtin=0)
    db.add(role)
    db.flush()
    _sync_role_permissions(db, role, list(payload.get("permissions") or []))
    return role


def update_role(db: Session, role_id: int, payload: dict[str, Any]) -> SysRole:
    role = db.get(SysRole, role_id)
    if role is None or role.deleted_at is not None:
        raise E.not_found("角色不存在")
    if payload.get("version") is not None and role.version != int(payload["version"]):
        raise E.version_conflict()
    # 内置角色允许调整权限，但不允许修改编码（避免与代码常量失配）
    if payload.get("name"):
        role.name = payload["name"]
    if "description" in payload:
        role.description = payload["description"]
    if payload.get("permissions") is not None:
        _sync_role_permissions(db, role, list(payload["permissions"]))
    role.version = (role.version or 1) + 1
    db.flush()
    return role


def delete_role(db: Session, role_id: int) -> None:
    role = db.get(SysRole, role_id)
    if role is None or role.deleted_at is not None:
        raise E.not_found("角色不存在")
    if role.is_builtin:
        raise E.state_conflict("内置角色不允许删除")
    in_use = db.execute(
        select(func.count()).select_from(sys_user_role).where(sys_user_role.c.role_id == role.id)
    ).scalar_one()
    if in_use:
        raise E.referenced(f"该角色仍被 {in_use} 个用户使用，请先解除关联")
    role.deleted_at = now()


def permission_tree(db: Session) -> list[dict[str, Any]]:
    rows = (
        db.execute(
            select(SysPermission)
            .where(SysPermission.deleted_at.is_(None))
            .order_by(SysPermission.sort, SysPermission.id)
        )
        .scalars()
        .all()
    )
    nodes = {
        row.id: {
            "id": row.id,
            "code": row.code,
            "name": row.name,
            "type": row.type,
            "path": row.route_path,
            "icon": row.icon,
            "sort": row.sort,
            "children": [],
        }
        for row in rows
    }
    roots: list[dict[str, Any]] = []
    for row in rows:
        node = nodes[row.id]
        if row.parent_id and row.parent_id in nodes:
            nodes[row.parent_id]["children"].append(node)
        else:
            roots.append(node)
    return roots


# ---------------------------------------------------------------- 配置与字典


def list_configs(db: Session, group: str | None = None) -> list[dict[str, Any]]:
    return config_service.list_configs(db, group)


def update_configs(db: Session, items: list[dict[str, Any]]) -> list[SysConfig]:
    updated: list[SysConfig] = []
    for item in items:
        key = item.get("configKey")
        if not key:
            raise E.param_invalid("configKey 必填")
        updated.append(
            config_service.upsert_config(db, key, item.get("configValue"), version=item.get("version"))
        )
    db.flush()
    return updated


def list_dicts(db: Session, dict_type: str | None = None) -> list[dict[str, Any]]:
    stmt = select(SysDictItem).where(SysDictItem.deleted_at.is_(None))
    if dict_type:
        stmt = stmt.where(SysDictItem.dict_type == dict_type)
    rows = db.execute(stmt.order_by(SysDictItem.dict_type, SysDictItem.sort)).scalars().all()
    return [
        {
            "dictType": row.dict_type,
            "itemKey": row.item_key,
            "itemValue": row.item_value,
            "color": row.color,
            "sort": row.sort,
        }
        for row in rows
    ]


# ---------------------------------------------------------------- 操作日志


def _log_filters(stmt, filters: dict[str, Any]):
    if filters.get("module"):
        stmt = stmt.where(SysOperationLog.module == filters["module"])
    if filters.get("action"):
        stmt = stmt.where(SysOperationLog.action.like(f"%{filters['action']}%"))
    if filters.get("operatorId"):
        stmt = stmt.where(SysOperationLog.operator_id == int(filters["operatorId"]))
    if filters.get("keyword"):
        stmt = stmt.where(SysOperationLog.operator_name.like(f"%{filters['keyword']}%"))
    if filters.get("result") is not None and filters["result"] != "":
        stmt = stmt.where(SysOperationLog.result == int(filters["result"]))
    if filters.get("startTime"):
        stmt = stmt.where(SysOperationLog.created_at >= filters["startTime"])
    if filters.get("endTime"):
        stmt = stmt.where(SysOperationLog.created_at < filters["endTime"])
    return stmt


def _log_to_dict(row: SysOperationLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "operatorId": row.operator_id,
        "operatorName": row.operator_name,
        "module": row.module,
        "action": row.action,
        "targetType": row.target_type,
        "targetId": row.target_id,
        "before": mask_dict(row.before_json),
        "after": mask_dict(row.after_json),
        "params": row.params_masked,
        "ip": row.ip,
        "ua": row.ua,
        "result": row.result,
        "errorMsg": row.error_msg,
        "costMs": row.cost_ms,
        "createdAt": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else None,
    }


def list_logs(db: Session, filters: dict[str, Any], page: int = 1, page_size: int = 20) -> tuple[list[dict[str, Any]], int]:
    stmt = _log_filters(select(SysOperationLog), filters)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(
            stmt.order_by(SysOperationLog.id.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        .scalars()
        .all()
    )
    return [_log_to_dict(row) for row in rows], int(total)


def export_logs_csv(db: Session, filters: dict[str, Any], limit: int = 50000) -> bytes:
    stmt = _log_filters(select(SysOperationLog), filters).order_by(SysOperationLog.id.desc()).limit(limit)
    rows = db.execute(stmt).scalars().all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["时间", "操作人", "模块", "动作", "对象", "结果", "耗时(ms)", "IP", "错误信息"])
    for row in rows:
        writer.writerow([
            row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else "",
            row.operator_name,
            row.module,
            row.action,
            f"{row.target_type or ''}#{row.target_id or ''}",
            "成功" if row.result == 1 else "失败",
            row.cost_ms,
            row.ip,
            row.error_msg or "",
        ])
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def purge_expired_logs(db: Session) -> int:
    """按保留期清理操作日志（FR-042）。"""
    days = int(config_service.get_value(db, "log_retain_days", 180) or 180)
    if days <= 0:
        return 0
    deadline = now() - timedelta(days=days)
    result = db.execute(
        SysOperationLog.__table__.delete().where(SysOperationLog.created_at < deadline)
    )
    return int(result.rowcount or 0)


def system_status(db: Session) -> dict[str, Any]:
    from app.core import state
    from app.db.session import check_database
    from app.services import llm

    total_users = db.execute(
        select(func.count()).select_from(SysUser).where(SysUser.deleted_at.is_(None))
    ).scalar_one()
    # 共享状态后端：memory 表示「只能单实例部署」（验证码/频率限制不跨进程）
    backend = state.backend_name()
    return {
        "database": check_database(),
        "llm": llm.llm_status(),
        "userCount": int(total_users),
        "senseLevel": config_service.sense_level(db),
        "serverTime": now().strftime("%Y-%m-%d %H:%M:%S"),
        "stateStore": {
            "backend": backend,
            "multiInstanceReady": backend != "memory",
            "hint": (
                "验证码与频率限制走 Redis，可多实例部署"
                if backend != "memory"
                else "进程内存储：仅支持单实例部署；扩容前请配置 REDIS_URL"
            ),
        },
    }
