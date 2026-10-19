"""系统管理接口：用户、角色、权限、配置与操作日志审计（FR-040/FR-041/FR-042）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import (
    CurrentUser,
    get_current_user,
    require_permission,
    require_super,
)
from app.core.response import ok
from app.core.response import page as page_payload
from app.core.timeutil import parse_datetime
from app.db.session import get_db
from app.services import audit, model_service, system_service

router = APIRouter(prefix="/system", tags=["系统管理"])


# ---------------------------------------------------------------- 请求模型


class UserIn(BaseModel):
    username: str | None = Field(default=None, max_length=64)
    nickname: str | None = Field(default=None, max_length=64)
    password: str | None = Field(default=None, max_length=64, description="创建时必填；更新时留空表示不修改")
    email: str | None = Field(default=None, max_length=128)
    phone: str | None = Field(default=None, max_length=32)
    dept: str | None = Field(default=None, max_length=64)
    status: int | None = None
    remark: str | None = Field(default=None, max_length=255)
    roleIds: list[int] | None = None
    version: int | None = None


class PasswordIn(BaseModel):
    password: str = Field(min_length=6, max_length=64)


class ProfilePasswordIn(BaseModel):
    oldPassword: str = Field(min_length=1, max_length=64)
    newPassword: str = Field(min_length=6, max_length=64)


class StatusIn(BaseModel):
    status: int = Field(ge=0, le=1)


class RoleIn(BaseModel):
    code: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    permissions: list[str] | None = None
    version: int | None = None


class ConfigItemIn(BaseModel):
    configKey: str = Field(min_length=1, max_length=128)
    configValue: Any = None
    version: int | None = None


class ConfigBatchIn(BaseModel):
    items: list[ConfigItemIn] = Field(min_length=1)


class ModelIn(BaseModel):
    """模型配置入参（FR-052）。`apiKey` 留空或保持掩码表示不修改。"""

    name: str | None = Field(default=None, max_length=64)
    modelType: str | None = Field(default=None, max_length=32)
    apiBase: str | None = Field(default=None, max_length=255)
    apiKey: str | None = Field(default=None, max_length=512)
    temperature: float | None = Field(default=None, ge=0, le=2)
    maxTokens: int | None = Field(default=None, ge=1, le=32768)
    topP: float | None = Field(default=None, ge=0, le=1)
    timeoutSeconds: int | None = Field(default=None, ge=1, le=600)
    isEnabled: bool | None = None
    isDefault: bool | None = None
    remark: str | None = Field(default=None, max_length=255)
    version: int | None = None


class ModelStatusIn(BaseModel):
    isEnabled: bool


# ---------------------------------------------------------------- 状态与用户


@router.get("/status", summary="系统运行状态（数据库 / LLM 熔断 / 配置摘要）")
def status(
    _: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(system_service.system_status(db))


@router.get("/users", summary="用户列表")
def list_users(
    _: Annotated[CurrentUser, Depends(require_permission("system:user"))],
    db: Annotated[Session, Depends(get_db)],
    keyword: str | None = None,
    status: int | None = None,
    dept: str | None = None,
    roleCode: str | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    items, total = system_service.list_users(
        db, keyword=keyword, status=status, dept=dept, role_code=roleCode,
        page=page, page_size=pageSize,
    )
    return ok(page_payload(items, total, page, pageSize))


@router.post("/users", summary="创建用户")
def create_user(
    payload: UserIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:user"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = system_service.create_user(db, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="system", action="user:create", user=user, target_type="sys_user", target_id=row.id,
        after={"username": row.username, "roles": [r.code for r in row.roles]}, request=request,
    )
    return ok(system_service.list_users(db, keyword=row.username)[0][0])


@router.put("/users/{user_id}", summary="更新用户")
def update_user(
    user_id: int,
    payload: UserIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:user"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    data = payload.model_dump(exclude_none=True)
    data.pop("username", None)  # 账号不可改，避免破坏审计追溯
    before_rows, _ = system_service.list_users(db, keyword=None, page=1, page_size=200)
    before = next((item for item in before_rows if item["id"] == user_id), None)
    row = system_service.update_user(db, user_id, data, user)
    audit.record(
        db, module="system", action="user:update", user=user, target_type="sys_user", target_id=user_id,
        before=before,
        after={"nickname": row.nickname, "status": row.status, "roles": [r.code for r in row.roles]},
        request=request,
    )
    items, _ = system_service.list_users(db, keyword=row.username)
    return ok(items[0] if items else None)


@router.delete("/users/{user_id}", summary="删除用户（软删除）")
def delete_user(
    user_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:user"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    system_service.delete_user(db, user_id, user)
    audit.record(
        db, module="system", action="user:delete", user=user, target_type="sys_user", target_id=user_id,
        request=request,
    )
    return ok({"id": user_id})


@router.put("/users/{user_id}/password", summary="重置指定用户密码")
def reset_password(
    user_id: int,
    payload: PasswordIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:user"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    system_service.reset_password(db, user_id, payload.password)
    audit.record(
        db, module="system", action="user:reset-password", user=user, target_type="sys_user",
        target_id=user_id, request=request,
    )
    return ok({"id": user_id, "message": "密码已重置"})


@router.put("/users/{user_id}/status", summary="启用 / 禁用用户")
def change_status(
    user_id: int,
    payload: StatusIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:user"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    system_service.update_user(db, user_id, {"status": payload.status}, user)
    audit.record(
        db, module="system", action="user:status", user=user, target_type="sys_user", target_id=user_id,
        after={"status": payload.status}, request=request,
    )
    return ok({"id": user_id, "status": payload.status})


@router.put("/profile/password", summary="修改本人密码")
def change_own_password(
    payload: ProfilePasswordIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    system_service.change_own_password(db, user, payload.oldPassword, payload.newPassword)
    audit.record(db, module="system", action="profile:password", user=user, request=request)
    return ok({"message": "密码修改成功，请使用新密码重新登录"})


# ---------------------------------------------------------------- 角色与权限


@router.get("/roles", summary="角色列表（含权限与用户数）")
def list_roles(
    _: Annotated[CurrentUser, Depends(require_permission("system:role", "system:user"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(system_service.list_roles(db))


@router.post("/roles", summary="创建角色")
def create_role(
    payload: RoleIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:role"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = system_service.create_role(db, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="system", action="role:create", user=user, target_type="sys_role", target_id=row.id,
        after={"code": row.code, "name": row.name}, request=request,
    )
    return ok({"id": row.id, "code": row.code})


@router.put("/roles/{role_id}", summary="更新角色与权限矩阵")
def update_role(
    role_id: int,
    payload: RoleIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:role"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = system_service.update_role(db, role_id, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="system", action="role:update", user=user, target_type="sys_role", target_id=role_id,
        after={"name": row.name, "permissions": [p.code for p in row.permissions]}, request=request,
    )
    return ok({"id": row.id})


@router.delete("/roles/{role_id}", summary="删除角色")
def delete_role(
    role_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:role"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    system_service.delete_role(db, role_id)
    audit.record(
        db, module="system", action="role:delete", user=user, target_type="sys_role", target_id=role_id,
        request=request,
    )
    return ok({"id": role_id})


@router.get("/permissions", summary="权限树（菜单 + 按钮 + 接口）")
def permissions(
    _: Annotated[CurrentUser, Depends(require_super)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return ok(system_service.permission_tree(db))


# ---------------------------------------------------------------- 模型配置


@router.get("/models/types", summary="模型类型字典（含默认 API 地址）")
def list_model_types(
    _: Annotated[CurrentUser, Depends(require_permission("system:model"))],
) -> dict:
    return ok(model_service.model_types())


@router.get("/models", summary="模型配置列表（API 密钥掩码）")
def list_models(
    _: Annotated[CurrentUser, Depends(require_permission("system:model"))],
    db: Annotated[Session, Depends(get_db)],
    keyword: str | None = Query(None, description="按模型名称模糊匹配"),
    modelType: str | None = Query(None, description="按模型类型过滤"),
    isEnabled: bool | None = Query(None, description="按启用状态过滤"),
) -> dict:
    return ok(model_service.list_models(db, keyword=keyword, model_type=modelType, is_enabled=isEnabled))


@router.post("/models", summary="新增模型配置")
def create_model(
    payload: ModelIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:model"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = model_service.create_model(db, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="system", action="model:create", user=user, target_type="sys_model",
        target_id=row.id,
        after={"name": row.name, "modelType": row.model_type, "isEnabled": bool(row.is_enabled)},
        request=request,
    )
    return ok(model_service.model_to_dict(row))


@router.put("/models/{model_id}", summary="编辑模型配置（乐观锁）")
def update_model(
    model_id: int,
    payload: ModelIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:model"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = model_service.update_model(db, model_id, payload.model_dump(exclude_none=True))
    audit.record(
        db, module="system", action="model:update", user=user, target_type="sys_model",
        target_id=row.id,
        after={"name": row.name, "modelType": row.model_type, "isEnabled": bool(row.is_enabled)},
        request=request,
    )
    return ok(model_service.model_to_dict(row))


@router.put("/models/{model_id}/status", summary="启用 / 禁用模型")
def change_model_status(
    model_id: int,
    payload: ModelStatusIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:model"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = model_service.set_status(db, model_id, payload.isEnabled)
    audit.record(
        db, module="system", action="model:status", user=user, target_type="sys_model",
        target_id=row.id, after={"isEnabled": payload.isEnabled}, request=request,
    )
    return ok(model_service.model_to_dict(row))


@router.put("/models/{model_id}/default", summary="设为当前使用")
def set_default_model(
    model_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:model"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = model_service.set_default(db, model_id)
    audit.record(
        db, module="system", action="model:default", user=user, target_type="sys_model",
        target_id=row.id, after={"isDefault": True}, request=request,
    )
    return ok(model_service.model_to_dict(row))


@router.delete("/models/{model_id}", summary="删除模型配置（软删除）")
def delete_model(
    model_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:model"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    row = model_service.delete_model(db, model_id)
    audit.record(
        db, module="system", action="model:delete", user=user, target_type="sys_model",
        target_id=row.id, before={"name": row.name}, request=request,
    )
    return ok({"id": model_id})


# ---------------------------------------------------------------- 配置与字典


@router.get("/configs", summary="配置项列表（密钥掩码）")
def list_configs(
    _: Annotated[CurrentUser, Depends(require_permission("system:config", "system:model", "system:channel"))],
    db: Annotated[Session, Depends(get_db)],
    group: str | None = Query(None, description="model / alert / sms / email / common"),
) -> dict:
    return ok(system_service.list_configs(db, group))


@router.put("/configs", summary="批量更新配置项（乐观锁）")
def update_configs(
    payload: ConfigBatchIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_permission("system:config", "system:model", "system:channel"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    rows = system_service.update_configs(db, [item.model_dump() for item in payload.items])
    audit.record(
        db, module="system", action="config:update", user=user, target_type="sys_config",
        after={"keys": [row.config_key for row in rows]}, request=request,
    )
    return ok({"updated": [row.config_key for row in rows]})


@router.get("/dicts", summary="数据字典")
def dicts(
    _: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    dictType: str | None = None,
) -> dict:
    return ok(system_service.list_dicts(db, dictType))


# ---------------------------------------------------------------- 操作日志


@router.get("/logs", summary="操作日志查询")
def list_logs(
    _: Annotated[CurrentUser, Depends(require_permission("system:log"))],
    db: Annotated[Session, Depends(get_db)],
    module: str | None = None,
    action: str | None = None,
    operatorId: int | None = None,
    keyword: str | None = None,
    result: int | None = None,
    startTime: str | None = None,
    endTime: str | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=200),
) -> dict:
    filters = {
        "module": module,
        "action": action,
        "operatorId": operatorId,
        "keyword": keyword,
        "result": result,
        "startTime": parse_datetime(startTime),
        "endTime": parse_datetime(endTime),
    }
    items, total = system_service.list_logs(db, filters, page, pageSize)
    return ok(page_payload(items, total, page, pageSize))


@router.get("/logs/export", summary="导出操作日志（CSV）")
def export_logs(
    _: Annotated[CurrentUser, Depends(require_permission("system:log"))],
    db: Annotated[Session, Depends(get_db)],
    module: str | None = None,
    action: str | None = None,
    result: int | None = None,
    startTime: str | None = None,
    endTime: str | None = None,
) -> Response:
    content = system_service.export_logs_csv(
        db,
        {
            "module": module,
            "action": action,
            "result": result,
            "startTime": parse_datetime(startTime),
            "endTime": parse_datetime(endTime),
        },
    )
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="operation_logs.csv"'},
    )
