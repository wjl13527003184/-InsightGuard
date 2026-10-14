"""模型配置服务：多模型登记、启停与「当前使用」维护（FR-052 / NFR-008）。

约定：
  - `api_key` 以 Fernet 加密落库（`enc:v1:` 前缀），任何出参只返回掩码；
  - 写接口把「空值」与「掩码值」都视为不修改密钥，避免界面回填的 `sk-1****`
    把真实密钥覆盖掉（与用户手机号/邮箱的处理口径一致）；
  - 启用/禁用与「当前使用」互斥维护：禁用或删除当前模型后自动切换到下一条启用项，
    保证「有启用模型时必有一条当前使用」，无可用模型时保持为空态（FR-051）。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.security import decrypt_secret, encrypt_secret, is_masked, mask_secret
from app.core.timeutil import now
from app.models.system import SysModel

#: 支持的模型类型与默认 API 地址（前端按类型联动填充）
MODEL_TYPES: list[dict[str, str]] = [
    {"value": "deepseek", "label": "DeepSeek", "defaultApiBase": "https://api.deepseek.com"},
    {"value": "openai", "label": "OpenAI", "defaultApiBase": "https://api.openai.com/v1"},
    {
        "value": "qwen",
        "label": "通义千问",
        "defaultApiBase": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    },
    {"value": "ollama", "label": "Ollama（本地部署）", "defaultApiBase": "http://127.0.0.1:11434/v1"},
    {"value": "custom", "label": "自定义（OpenAI 兼容）", "defaultApiBase": ""},
]
_MODEL_TYPE_VALUES = {item["value"] for item in MODEL_TYPES}

MAX_NAME_LENGTH = 64
MAX_API_BASE_LENGTH = 255
MAX_TOKENS_LIMIT = 32768
MAX_TIMEOUT_SECONDS = 600

DEFAULT_TEMPERATURE = Decimal("0.20")
DEFAULT_MAX_TOKENS = 2048
DEFAULT_TOP_P = Decimal("1.00")
DEFAULT_TIMEOUT_SECONDS = 30


def model_types() -> list[dict[str, str]]:
    """模型类型字典（前端下拉与默认地址联动）。"""
    return [dict(item) for item in MODEL_TYPES]


# ---------------------------------------------------------------- 序列化


def model_to_dict(row: SysModel) -> dict[str, Any]:
    plain_key = decrypt_secret(row.api_key or "")
    return {
        "id": row.id,
        "name": row.name,
        "modelType": row.model_type,
        "apiBase": row.api_base,
        "apiKey": mask_secret(plain_key) if plain_key else "",
        "hasApiKey": bool(plain_key),
        "temperature": float(row.temperature or 0),
        "maxTokens": int(row.max_tokens or 0),
        "topP": float(row.top_p or 0),
        "timeoutSeconds": int(row.timeout_seconds or 0),
        "isEnabled": bool(row.is_enabled),
        "isDefault": bool(row.is_default),
        "remark": row.remark,
        "version": row.version,
        "createdAt": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else None,
        "updatedAt": row.updated_at.strftime("%Y-%m-%d %H:%M:%S") if row.updated_at else None,
    }


def list_models(
    db: Session,
    *,
    keyword: str | None = None,
    model_type: str | None = None,
    is_enabled: bool | None = None,
) -> list[dict[str, Any]]:
    stmt = select(SysModel).where(SysModel.deleted_at.is_(None))
    if keyword:
        stmt = stmt.where(SysModel.name.like(f"%{keyword}%"))
    if model_type:
        stmt = stmt.where(SysModel.model_type == model_type)
    if is_enabled is not None:
        stmt = stmt.where(SysModel.is_enabled == (1 if is_enabled else 0))
    rows = db.execute(stmt.order_by(SysModel.is_default.desc(), SysModel.id)).scalars().all()
    return [model_to_dict(row) for row in rows]


# ---------------------------------------------------------------- 校验


def _get(db: Session, model_id: int) -> SysModel:
    row = db.get(SysModel, model_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("模型配置不存在")
    return row


def _clean_name(db: Session, name: Any, *, exclude_id: int | None = None) -> str:
    value = str(name or "").strip()
    if not value:
        raise E.param_invalid("模型名称必填")
    if len(value) > MAX_NAME_LENGTH:
        raise E.param_invalid(f"模型名称不能超过 {MAX_NAME_LENGTH} 字符")
    stmt = select(SysModel.id).where(SysModel.name == value, SysModel.deleted_at.is_(None))
    if exclude_id:
        stmt = stmt.where(SysModel.id != exclude_id)
    if db.execute(stmt).scalar_one_or_none() is not None:
        raise E.duplicate(f"模型名称「{value}」已存在")
    return value


def _clean_type(value: Any) -> str:
    text = str(value or "").strip() or "custom"
    if text not in _MODEL_TYPE_VALUES:
        raise E.param_invalid(f"模型类型只能为 {'/'.join(sorted(_MODEL_TYPE_VALUES))}")
    return text


def _clean_api_base(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if not text.startswith(("http://", "https://")):
        raise E.param_invalid("API 地址必须以 http:// 或 https:// 开头")
    if len(text) > MAX_API_BASE_LENGTH:
        raise E.param_invalid(f"API 地址不能超过 {MAX_API_BASE_LENGTH} 字符")
    return text


def _clean_decimal(
    value: Any, *, low: Decimal, high: Decimal, field: str, default: Decimal
) -> Decimal:
    if value is None or value == "":
        return default
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise E.param_invalid(f"{field}取值非法") from None
    if number < low or number > high:
        raise E.param_invalid(f"{field}需在 {low} ~ {high} 之间")
    return number.quantize(Decimal("0.01"))


def _clean_int(value: Any, *, low: int, high: int, field: str, default: int) -> int:
    if value is None or value == "":
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise E.param_invalid(f"{field}取值非法") from None
    if number < low or number > high:
        raise E.param_invalid(f"{field}需在 {low} ~ {high} 之间")
    return number


def _apply_key(row: SysModel, incoming: Any) -> None:
    """密钥留空或仍是掩码时保持原值。"""
    if incoming is None:
        return
    text = str(incoming).strip()
    if not text or is_masked(text):
        return
    row.api_key = encrypt_secret(text)


# ---------------------------------------------------------------- 当前使用维护


def _clear_default(db: Session, *, exclude_id: int | None = None) -> None:
    stmt = select(SysModel).where(SysModel.deleted_at.is_(None), SysModel.is_default == 1)
    if exclude_id:
        stmt = stmt.where(SysModel.id != exclude_id)
    for other in db.execute(stmt).scalars().all():
        other.is_default = 0
    db.flush()


def _ensure_default(db: Session) -> None:
    """保证「有启用模型时必有一条当前使用」，并清理指向禁用项的脏标记。"""
    current = db.execute(
        select(SysModel).where(SysModel.deleted_at.is_(None), SysModel.is_default == 1)
    ).scalars().first()
    if current is not None and current.is_enabled:
        return
    if current is not None:
        current.is_default = 0
    candidate = db.execute(
        select(SysModel)
        .where(SysModel.deleted_at.is_(None), SysModel.is_enabled == 1)
        .order_by(SysModel.id)
    ).scalars().first()
    if candidate is not None:
        candidate.is_default = 1
    db.flush()


# ---------------------------------------------------------------- 增删改


def create_model(db: Session, payload: dict[str, Any]) -> SysModel:
    row = SysModel(
        name=_clean_name(db, payload.get("name")),
        model_type=_clean_type(payload.get("modelType")),
        api_base=_clean_api_base(payload.get("apiBase")),
        temperature=_clean_decimal(
            payload.get("temperature"), low=Decimal("0"), high=Decimal("2"),
            field="温度", default=DEFAULT_TEMPERATURE,
        ),
        max_tokens=_clean_int(
            payload.get("maxTokens"), low=1, high=MAX_TOKENS_LIMIT,
            field="最大令牌数", default=DEFAULT_MAX_TOKENS,
        ),
        top_p=_clean_decimal(
            payload.get("topP"), low=Decimal("0"), high=Decimal("1"),
            field="Top P", default=DEFAULT_TOP_P,
        ),
        timeout_seconds=_clean_int(
            payload.get("timeoutSeconds"), low=1, high=MAX_TIMEOUT_SECONDS,
            field="超时秒数", default=DEFAULT_TIMEOUT_SECONDS,
        ),
        is_enabled=1 if payload.get("isEnabled", True) else 0,
        is_default=0,
        remark=str(payload.get("remark") or "").strip() or None,
        version=1,
    )
    _apply_key(row, payload.get("apiKey"))
    db.add(row)
    db.flush()

    if payload.get("isDefault") and row.is_enabled:
        _clear_default(db, exclude_id=row.id)
        row.is_default = 1
        # 必须先 flush，否则 _ensure_default 的 SELECT 看不到新行已是「当前使用」，
        # 会把旧的低 id 启用项重新提上来，导致两条都是当前使用
        db.flush()
    _ensure_default(db)
    db.flush()
    return row


def update_model(db: Session, model_id: int, payload: dict[str, Any]) -> SysModel:
    row = _get(db, model_id)
    # EDGE-007：乐观锁，避免并发编辑互相覆盖
    if payload.get("version") is not None and row.version != int(payload["version"]):
        raise E.version_conflict()

    if payload.get("name") is not None:
        row.name = _clean_name(db, payload["name"], exclude_id=row.id)
    if payload.get("modelType") is not None:
        row.model_type = _clean_type(payload["modelType"])
    if "apiBase" in payload:
        row.api_base = _clean_api_base(payload["apiBase"])
    if payload.get("temperature") is not None:
        row.temperature = _clean_decimal(
            payload["temperature"], low=Decimal("0"), high=Decimal("2"),
            field="温度", default=row.temperature,
        )
    if payload.get("maxTokens") is not None:
        row.max_tokens = _clean_int(
            payload["maxTokens"], low=1, high=MAX_TOKENS_LIMIT,
            field="最大令牌数", default=row.max_tokens,
        )
    if payload.get("topP") is not None:
        row.top_p = _clean_decimal(
            payload["topP"], low=Decimal("0"), high=Decimal("1"),
            field="Top P", default=row.top_p,
        )
    if payload.get("timeoutSeconds") is not None:
        row.timeout_seconds = _clean_int(
            payload["timeoutSeconds"], low=1, high=MAX_TIMEOUT_SECONDS,
            field="超时秒数", default=row.timeout_seconds,
        )
    if "remark" in payload:
        row.remark = str(payload["remark"] or "").strip() or None
    _apply_key(row, payload.get("apiKey"))

    want_default = payload.get("isDefault")
    if "isEnabled" in payload and payload["isEnabled"] is not None:
        enabled = bool(payload["isEnabled"])
        if want_default and not enabled:
            raise E.param_invalid("请先启用该模型，再设为当前使用")
        row.is_enabled = 1 if enabled else 0
        if not enabled:
            row.is_default = 0
    if want_default is True:
        if not row.is_enabled:
            raise E.param_invalid("请先启用该模型，再设为当前使用")
        _clear_default(db, exclude_id=row.id)
        row.is_default = 1
    elif want_default is False:
        row.is_default = 0

    row.version = (row.version or 1) + 1
    db.flush()
    # 调用方未显式关闭默认时兜底，避免出现「有启用模型但没有当前使用」
    if want_default is not False:
        _ensure_default(db)
    return row


def set_status(db: Session, model_id: int, is_enabled: bool) -> SysModel:
    row = _get(db, model_id)
    row.is_enabled = 1 if is_enabled else 0
    if not is_enabled:
        row.is_default = 0
    row.version = (row.version or 1) + 1
    db.flush()
    # 启用后可能成为候选默认；禁用后需要把「当前使用」让给其它启用项
    _ensure_default(db)
    return row


def set_default(db: Session, model_id: int) -> SysModel:
    row = _get(db, model_id)
    if not row.is_enabled:
        raise E.param_invalid("请先启用该模型，再设为当前使用")
    _clear_default(db, exclude_id=row.id)
    row.is_default = 1
    row.version = (row.version or 1) + 1
    db.flush()
    return row


def delete_model(db: Session, model_id: int) -> SysModel:
    row = _get(db, model_id)
    row.deleted_at = now()
    row.is_default = 0
    db.flush()
    _ensure_default(db)
    return row
