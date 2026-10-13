"""操作日志与审计（FR-041 / EDGE-025）。

所有写操作通过 `record()` 落库；请求参数按字段黑名单脱敏，禁止明文密钥与个人信息入库。
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, client_ip, client_ua
from app.core.logging import get_logger
from app.core.security import mask_dict, mask_secret, mask_text
from app.models.system import SysOperationLog

logger = get_logger(__name__)

#: 敏感字段名（用于脱敏后再序列化）
_SECRET_KEYS = {
    "password", "password_hash", "old_password", "new_password", "confirm_password",
    "api_key", "apikey", "apiKey", "secret", "secret_key", "secretKey",
    "smtp_password", "sms_api_key", "signature", "token", "access_token", "refresh_token",
}


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if key in _SECRET_KEYS:
                cleaned[key] = "******"
            else:
                cleaned[key] = _sanitize(item)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + "...(截断)"
    return value


def record(
    db: Session,
    *,
    module: str,
    action: str,
    user: CurrentUser | None = None,
    target_type: str | None = None,
    target_id: Any = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    request: Request | None = None,
    result: int = 1,
    error_msg: str | None = None,
    cost_ms: int = 0,
    operator_name: str | None = None,
    operator_id: int | None = None,
) -> SysOperationLog:
    """写入一条操作日志（脱敏后落库）。"""
    masked_params = ""
    if params:
        masked_params = json.dumps(_sanitize(mask_dict(params)), ensure_ascii=False, default=str)[:4000]

    before_clean = _sanitize(mask_dict(before)) if before else None
    after_clean = _sanitize(mask_dict(after)) if after else None

    log = SysOperationLog(
        operator_id=user.id if user else operator_id,
        operator_name=(user.nickname or user.username) if user else (operator_name or "system"),
        module=module,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        before_json=before_clean,
        after_json=after_clean,
        params_masked=masked_params or None,
        ip=client_ip(request) if request else None,
        ua=client_ua(request) if request else None,
        result=result,
        error_msg=mask_text(error_msg)[:512] if error_msg else None,
        cost_ms=cost_ms,
    )
    db.add(log)
    return log


def log_denied(
    db: Session,
    *,
    module: str,
    action: str,
    user: CurrentUser | None,
    target_type: str | None = None,
    target_id: Any = None,
    reason: str = "权限不足",
    request: Request | None = None,
) -> None:
    """记录越权尝试（EDGE-033）。"""
    record(
        db,
        module=module,
        action=f"denied:{action}",
        user=user,
        target_type=target_type,
        target_id=target_id,
        result=0,
        error_msg=reason,
        request=request,
    )


def diff_snapshot(before: dict[str, Any] | None, after: dict[str, Any] | None) -> dict[str, Any]:
    """仅保留发生变化的字段，控制日志体积。"""
    if not before or not after:
        return {"before": before, "after": after}
    changed = {
        key: {"before": before.get(key), "after": after.get(key)}
        for key in set(before) | set(after)
        if before.get(key) != after.get(key)
    }
    return changed


__all__ = ["record", "log_denied", "diff_snapshot", "mask_secret"]
