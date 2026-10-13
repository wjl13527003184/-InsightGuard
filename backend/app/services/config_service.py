"""系统配置服务：DB 配置项读写、缓存、密钥加密与掩码（FR-037/FR-038/FR-039 / NFR-008）。"""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.models.system import SysConfig

CACHE_TTL_SECONDS = 30

#: 内置默认值（同时用于初始化种子数据）
DEFAULTS: dict[str, dict[str, Any]] = {
    # 情感与模型
    "sense_level": {"value": 2, "type": "int", "group": "model", "secret": 0, "desc": "情感分析灵敏度：1 低 / 2 中 / 3 高"},
    "model_mode": {"value": "precision", "type": "string", "group": "model", "secret": 0, "desc": "模型模式：speed 速度优先 / precision 精度优先"},
    "llm_enhance": {"value": True, "type": "bool", "group": "model", "secret": 0, "desc": "是否启用 LLM 增强（无 Key 时自动降级）"},
    # 预警
    "alert_silence_minutes": {"value": 30, "type": "int", "group": "alert", "secret": 0, "desc": "同事件静默期（分钟）"},
    "alert_upgrade_notify": {"value": True, "type": "bool", "group": "alert", "secret": 0, "desc": "静默期内等级升高是否补发"},
    # 短信接口
    "sms_provider": {"value": "mock", "type": "string", "group": "sms", "secret": 0, "desc": "短信网关类型，mock 表示模拟发送"},
    "sms_api_key": {"value": "", "type": "string", "group": "sms", "secret": 1, "desc": "短信网关 API Key"},
    "sms_sign": {"value": "", "type": "string", "group": "sms", "secret": 1, "desc": "短信签名"},
    "sms_endpoint": {"value": "", "type": "string", "group": "sms", "secret": 0, "desc": "短信网关地址"},
    "phone_alert_enabled": {"value": True, "type": "bool", "group": "sms", "secret": 0, "desc": "是否启用电话外呼（模拟）"},
    # 邮箱接口
    "smtp_host": {"value": "", "type": "string", "group": "email", "secret": 0, "desc": "SMTP 服务器"},
    "smtp_port": {"value": 465, "type": "int", "group": "email", "secret": 0, "desc": "SMTP 端口"},
    "smtp_user": {"value": "", "type": "string", "group": "email", "secret": 0, "desc": "SMTP 账号"},
    "smtp_password": {"value": "", "type": "string", "group": "email", "secret": 1, "desc": "SMTP 密码 / 授权码"},
    "smtp_from": {"value": "", "type": "string", "group": "email", "secret": 0, "desc": "发件人地址"},
    "smtp_ssl": {"value": True, "type": "bool", "group": "email", "secret": 0, "desc": "是否使用 SSL"},
    # 其他
    "collect_realtime_minutes": {"value": 5, "type": "int", "group": "common", "secret": 0, "desc": "实时性口径：入库后 N 分钟内可见"},
    "cluster_min_sample": {"value": 10, "type": "int", "group": "common", "secret": 0, "desc": "聚类最小样本数"},
    "hot_rank_topn": {"value": 5, "type": "int", "group": "common", "secret": 0, "desc": "热度榜条数"},
    "report_retain_days": {"value": 7, "type": "int", "group": "common", "secret": 0, "desc": "报表文件保留天数"},
    "log_retain_days": {"value": 180, "type": "int", "group": "common", "secret": 0, "desc": "操作日志保留天数"},
}

_lock = threading.Lock()
_cache: tuple[float, dict[str, Any]] | None = None


def _cast(raw: str | None, value_type: str) -> Any:
    if raw is None:
        return None
    if value_type == "int":
        try:
            return int(raw)
        except (TypeError, ValueError):
            return 0
    if value_type == "bool":
        return str(raw).lower() in {"1", "true", "yes", "on"}
    if value_type == "json":
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None
    return raw


def invalidate() -> None:
    global _cache
    with _lock:
        _cache = None


def _load(db: Session) -> dict[str, Any]:
    global _cache
    now_ts = time.time()
    with _lock:
        if _cache and now_ts - _cache[0] < CACHE_TTL_SECONDS:
            return _cache[1]
    rows = db.execute(select(SysConfig).where(SysConfig.deleted_at.is_(None))).scalars().all()
    values: dict[str, Any] = {}
    for row in rows:
        values[row.config_key] = _cast(row.config_value, row.value_type)
    for key, meta in DEFAULTS.items():
        values.setdefault(key, meta["value"])
    with _lock:
        _cache = (now_ts, values)
    return values


def get_value(db: Session, key: str, default: Any = None) -> Any:
    return _load(db).get(key, DEFAULTS.get(key, {}).get("value", default))


def sense_level(db: Session) -> int:
    try:
        level = int(get_value(db, "sense_level", 2) or 2)
    except (TypeError, ValueError):
        level = 2
    return min(3, max(1, level))


def llm_enhance_enabled(db: Session) -> bool:
    return bool(get_value(db, "llm_enhance", True))


def list_configs(db: Session, group: str | None = None) -> list[dict[str, Any]]:
    """按分组返回配置项；`is_secret` 项的值一律掩码（FR-038 / NFR-008）。"""
    stmt = select(SysConfig).where(SysConfig.deleted_at.is_(None))
    if group:
        stmt = stmt.where(SysConfig.group_name == group)
    rows = db.execute(stmt.order_by(SysConfig.group_name, SysConfig.config_key)).scalars().all()
    result: list[dict[str, Any]] = []
    for row in rows:
        raw = decrypt_secret(row.config_value or "") if row.is_secret else row.config_value
        display = mask_secret(raw) if row.is_secret and raw else raw
        result.append(
            {
                "id": row.id,
                "configKey": row.config_key,
                "configValue": display,
                "valueType": row.value_type,
                "group": row.group_name,
                "isSecret": bool(row.is_secret),
                "description": row.description,
                "version": row.version,
                "updatedAt": row.updated_at.strftime("%Y-%m-%d %H:%M:%S") if row.updated_at else None,
            }
        )
    return result


def upsert_config(db: Session, key: str, value: Any, *, version: int | None = None) -> SysConfig:
    from app.core import errors as E

    row = db.execute(
        select(SysConfig).where(SysConfig.config_key == key, SysConfig.deleted_at.is_(None))
    ).scalar_one_or_none()
    stored = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)

    if row is None:
        meta = DEFAULTS.get(key, {})
        row = SysConfig(
            config_key=key,
            config_value=encrypt_secret(stored) if meta.get("secret") else stored,
            value_type=meta.get("type", "string"),
            group_name=meta.get("group", "common"),
            is_secret=int(meta.get("secret", 0)),
            description=meta.get("desc"),
            version=1,
        )
        db.add(row)
    else:
        # EDGE-007：乐观锁，避免配置被静默覆盖
        if version is not None and row.version != version:
            raise E.version_conflict()
        row.config_value = encrypt_secret(stored) if row.is_secret else stored
        row.version = (row.version or 1) + 1
    invalidate()
    return row


def ensure_defaults(db: Session) -> int:
    """幂等地补齐内置配置项（初始化脚本使用）。"""
    created = 0
    for key, meta in DEFAULTS.items():
        exists = db.execute(
            select(SysConfig.id).where(SysConfig.config_key == key, SysConfig.deleted_at.is_(None))
        ).scalar_one_or_none()
        if exists:
            continue
        value = json.dumps(meta["value"], ensure_ascii=False) if isinstance(meta["value"], (dict, list)) else str(meta["value"])
        db.add(
            SysConfig(
                config_key=key,
                config_value=encrypt_secret(value) if meta.get("secret") else value,
                value_type=meta["type"],
                group_name=meta["group"],
                is_secret=int(meta.get("secret", 0)),
                description=meta["desc"],
                version=1,
            )
        )
        created += 1
    invalidate()
    return created
