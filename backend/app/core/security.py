"""安全工具：密码哈希、JWT 签发校验、敏感信息脱敏与加密存储。

对应 NFR-006（密码与 JWT）、NFR-008（密钥掩码 / 脱敏）、EDGE-025。
"""

from __future__ import annotations

import base64
import hashlib
import re
from datetime import timedelta
from typing import Any

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.core.timeutil import now

# ---------------------------------------------------------------- 密码


def hash_password(plain: str) -> str:
    """bcrypt 加盐哈希。"""
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=10)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    if not plain or not hashed:
        return False
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def password_strength_error(plain: str) -> str | None:
    """基础密码强度校验，返回错误消息或 None。"""
    if not plain or len(plain) < 6:
        return "密码长度不能少于 6 位"
    if len(plain) > 64:
        return "密码长度不能超过 64 位"
    if plain.isdigit():
        return "密码不能为纯数字"
    return None


# ---------------------------------------------------------------- JWT


def _token(subject: str, token_type: str, expires: timedelta, extra: dict[str, Any] | None = None) -> str:
    issued = now()
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": int(issued.timestamp()),
        "exp": int((issued + expires).timestamp()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_access_token(user_id: int, username: str, roles: list[str]) -> str:
    return _token(
        str(user_id),
        "access",
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        {"username": username, "roles": roles},
    )


def create_refresh_token(user_id: int) -> str:
    return _token(str(user_id), "refresh", timedelta(minutes=settings.REFRESH_TOKEN_EXPIRE_MINUTES))


def decode_token(token: str) -> dict[str, Any]:
    """解析 JWT；过期或非法抛出 jwt 异常，由上层转换为业务错误。"""
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])


# ---------------------------------------------------------------- 脱敏

#: 需脱敏的字段名黑名单（统一用于接口响应、结构化日志、操作日志）
MASK_FIELDS: frozenset[str] = frozenset(
    {
        "password", "password_hash", "old_password", "new_password", "confirm_password",
        "access_token", "accessToken", "refresh_token", "refreshToken", "token",
        "api_key", "apikey", "apiKey", "secret", "secret_key", "secretKey",
        "smtp_password", "sms_api_key", "smsApikey", "signature", "private_key",
    }
)
#: 部分脱敏字段
PARTIAL_MASK_FIELDS: frozenset[str] = frozenset({"phone", "mobile", "email"})

PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)(\d{4})(\d{4})(?!\d)")
EMAIL_RE = re.compile(r"([\w.+-]{1,3})[\w.+-]*(@[\w-]+\.[\w.-]+)")


def mask_phone(value: str) -> str:
    return PHONE_RE.sub(lambda m: f"{m.group(1)}****{m.group(3)}", value)


def mask_email(value: str) -> str:
    return EMAIL_RE.sub(lambda m: f"{m.group(1)}***{m.group(2)}", value)


def mask_text(value: str) -> str:
    """对自由文本做手机号 / 邮箱脱敏（用于日志 msg 与备注类字段）。"""
    return mask_email(mask_phone(value))


def mask_secret(value: Any, keep: int = 4) -> Any:
    if value is None or value == "":
        return value
    text = str(value)
    if len(text) <= keep:
        return "*" * len(text)
    return text[:keep] + "*" * (len(text) - keep)


def mask_dict(data: Any, *, deep: bool = True) -> Any:
    """递归脱敏：命中黑名单的字段整体替换，手机/邮箱做部分脱敏。"""
    if isinstance(data, dict):
        result: dict[str, Any] = {}
        for key, value in data.items():
            if key in MASK_FIELDS:
                result[key] = "******"
            elif key in PARTIAL_MASK_FIELDS and isinstance(value, str):
                result[key] = mask_phone(value) if key in {"phone", "mobile"} else mask_email(value)
            elif deep:
                result[key] = mask_dict(value)
            else:
                result[key] = value
        return result
    if isinstance(data, list):
        return [mask_dict(item) for item in data]
    if isinstance(data, str):
        return mask_text(data)
    return data


def mask_partial_fields(data: dict[str, Any]) -> dict[str, Any]:
    """只对手机号 / 邮箱等「部分脱敏字段」做掩码，其余字段原样返回。

    用于接口响应边界（NFR-008 / EDGE-025）：不能直接用 `mask_dict`，
    否则昵称、备注等自由文本也会被改写。
    """
    masked = dict(data)
    for key in PARTIAL_MASK_FIELDS:
        value = masked.get(key)
        if isinstance(value, str) and value:
            masked[key] = mask_phone(value) if key in {"phone", "mobile"} else mask_email(value)
    return masked


def mask_partial_fields_list(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [mask_partial_fields(row) for row in rows]


def is_masked(value: Any) -> bool:
    """判断入参是否已是脱敏占位值（含 `*`）。

    写接口用它拒绝把脱敏值回写数据库：前端列表展示的是掩码手机号，
    编辑表单回填后再提交会把 `138****0000` 存进库里。
    """
    return isinstance(value, str) and "*" in value


# ---------------------------------------------------------------- 密钥加密存储

_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest()))
_PREFIX = "enc:v1:"


def encrypt_secret(plain: str) -> str:
    """密钥类配置加密落库（明文不回显）。"""
    if not plain:
        return plain
    if plain.startswith(_PREFIX):
        return plain
    return _PREFIX + _fernet.encrypt(plain.encode("utf-8")).decode("utf-8")


def decrypt_secret(stored: str) -> str:
    if not stored or not stored.startswith(_PREFIX):
        return stored or ""
    try:
        return _fernet.decrypt(stored[len(_PREFIX):].encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""
