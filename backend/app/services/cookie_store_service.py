"""采集 Cookie 库服务（v1.32）。

把「采集 Cookie」从 `backend/.env` 的单行长串升级为可视化可维护的库：

  - 一行一个键值（平台 + 键名唯一），值 Fernet 加密落库、接口只回掩码；
  - 支持浏览器复制的 Cookie 串、Chrome 导出的 JSON、带 Domain/Path/Expires 的
    标准格式三种导入写法；
  - 采集侧读取统一走 `cookie_header()`：**库里有的优先，库里没有回落 .env**
    （升级前只写 .env 的部署不需要额外迁移即可继续工作）；
  - 进程内 30s 缓存：采集请求密集时不会每条请求都查一次库，写入后立即失效。

合规边界不变：这里的 Cookie 仍是用户自己在浏览器登录后复制的公开可见登录态，
本服务只做「存储与读取」，不做任何伪造、续期或破解动作。
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret, encrypt_secret, is_masked
from app.core.timeutil import now
from app.db.session import session_scope
from app.models.cookie import CollectCookie

logger = get_logger(__name__)

#: 支持的采集平台（与适配器读取口径一致）
PLATFORMS: dict[str, dict[str, str]] = {
    "baidu": {
        "name": "百度系",
        "envKey": "BAIDU_COOKIE",
        "domainHint": ".baidu.com",
        "description": "百度资讯、贴吧、知乎发现共用一份登录态",
    },
    "weibo": {
        "name": "微博",
        "envKey": "WEIBO_COOKIE",
        "domainHint": ".weibo.com",
        "description": "微博搜索与话题采集需要登录态（SUB 为关键键）",
    },
    "bilibili": {
        "name": "B站",
        "envKey": "BILIBILI_COOKIE",
        "domainHint": ".bilibili.com",
        "description": "B站搜索与评论区采集（SESSDATA 为关键键）",
    },
}

_ENV_ATTR = {"baidu": "BAIDU_COOKIE", "weibo": "WEIBO_COOKIE", "bilibili": "BILIBILI_COOKIE"}

#: Cookie 字符串里的属性名（导入时归到上一条 cookie，而不是当成新 cookie）
_ATTR_NAMES = {
    "domain", "path", "expires", "max-age", "maxage", "secure", "httponly",
    "samesite", "priority", "partitioned",
}
#: 即将过期阈值（天）：列表里标黄
_EXPIRING_SOON_DAYS = 3

_CACHE_TTL_SECONDS = 30
_cache: tuple[float, dict[str, str]] | None = None
_lock = threading.Lock()


# ---------------------------------------------------------------- 读取（采集侧）


def invalidate_cache() -> None:
    """写入后清缓存，让下一轮采集立刻用到新值。"""
    global _cache
    with _lock:
        _cache = None


def _env_cookie(platform: str) -> str:
    attr = _ENV_ATTR.get(platform, "")
    return str(getattr(settings, attr, "") or "").strip() if attr else ""


def _headers_from_db() -> dict[str, str]:
    grouped: dict[str, list[str]] = defaultdict(list)
    with session_scope() as db:
        rows = db.execute(
            select(CollectCookie).where(CollectCookie.deleted_at.is_(None))
        ).scalars().all()
        for row in rows:
            value = decrypt_secret(row.value_cipher)
            if not value:
                continue
            grouped[row.platform_code].append(f"{row.name}={value}")
    return {code: "; ".join(items) for code, items in grouped.items()}


def _cached_headers() -> dict[str, str]:
    global _cache
    now_ts = time.time()
    with _lock:
        if _cache and now_ts - _cache[0] < _CACHE_TTL_SECONDS:
            return _cache[1]
    mapping = _headers_from_db()
    with _lock:
        _cache = (now_ts, mapping)
    return mapping


def cookie_header(platform: str) -> str:
    """采集请求头用的 Cookie 串：库优先，未配置或读库失败时回落 .env。"""
    try:
        value = _cached_headers().get(platform, "")
        if value:
            return value
    except Exception as exc:  # noqa: BLE001 - 采集链路不能因为读库失败而中断
        logger.warning("读取 Cookie 库失败，回落 .env", extra={"platform": platform, "error": str(exc)})
    return _env_cookie(platform)


# ---------------------------------------------------------------- 工具


def mask_value(value: str) -> str:
    """Cookie 值掩码：过短整体遮蔽，较长保留首 2 末 2，长度不再泄露。"""
    text = value or ""
    if not text:
        return ""
    if len(text) <= 8:
        return "****"
    return f"{text[:2]}****{text[-2:]}"


def _parse_expires(raw: Any) -> datetime | None:
    """解析过期时间：秒/毫秒时间戳、ISO 字符串、HTTP 日期。"""
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)) or (isinstance(raw, str) and raw.strip().isdigit()):
        number = float(raw)
        if number > 1e12:  # 毫秒时间戳
            number /= 1000
        if number <= 0:
            return None
        try:
            value = datetime.fromtimestamp(number)
        except (OverflowError, OSError, ValueError):
            return None
        return value if value.year >= 2000 else None
    text = str(raw).strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(text)
        return parsed.replace(tzinfo=None) if parsed else None
    except (TypeError, ValueError):
        return None


def parse_cookie_text(text: str) -> list[dict[str, Any]]:
    """把用户粘贴的内容解析成 cookie 列表。

    支持三种写法：
      1. 浏览器请求头复制：`a=1; b=2`
      2. Chrome 导出 JSON：`[{"name":"a","value":"1","domain":".x.com", ...}]`
      3. 标准属性格式：`a=1; Domain=.x.com; Path=/; Expires=Wed, 09 Jun 2027 10:18:14 GMT`
    """
    raw = (text or "").strip()
    if not raw:
        return []

    # ---- JSON
    if raw[0] in "[{":
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and payload and all(
            isinstance(value, (str, int, float)) for value in payload.values()
        ):
            return [
                {"name": str(key).strip(), "value": str(value), "domain": "", "path": "/", "expiresAt": None}
                for key, value in payload.items()
                if str(key).strip()
            ]
        if isinstance(payload, list):
            items: list[dict[str, Any]] = []
            for entry in payload:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("name") or entry.get("Name") or "").strip()
                if not name:
                    continue
                items.append({
                    "name": name,
                    "value": str(entry.get("value") or entry.get("Value") or ""),
                    "domain": str(entry.get("domain") or entry.get("Domain") or ""),
                    "path": str(entry.get("path") or entry.get("Path") or "/") or "/",
                    "expiresAt": _parse_expires(
                        entry.get("expirationDate") or entry.get("expires") or entry.get("expiry")
                    ),
                })
            if items:
                return items

    # ---- 文本（分号或换行分隔）
    items = []
    for chunk in re.split(r"[;\n\r]+", raw):
        part = chunk.strip()
        if not part or "=" not in part:
            continue
        name, _, value = part.partition("=")
        name = name.strip()
        value = value.strip()
        if not name:
            continue
        lowered = name.lower()
        if lowered in _ATTR_NAMES and items:
            last = items[-1]
            if lowered == "domain":
                last["domain"] = value
            elif lowered == "path":
                last["path"] = value or "/"
            elif lowered in {"expires", "max-age", "maxage"}:
                if lowered == "expires":
                    last["expiresAt"] = _parse_expires(value)
                else:
                    try:
                        last["expiresAt"] = now() + timedelta(seconds=int(value))
                    except (TypeError, ValueError):
                        pass
            continue
        items.append({"name": name, "value": value, "domain": "", "path": "/", "expiresAt": None})
    return items


def _status_of(expires_at: datetime | None) -> str:
    if expires_at is None:
        return "session"
    current = now()
    if expires_at <= current:
        return "expired"
    if expires_at <= current + timedelta(days=_EXPIRING_SOON_DAYS):
        return "soon"
    return "ok"


def to_dict(row: CollectCookie, *, include_value: bool = False) -> dict[str, Any]:
    value = decrypt_secret(row.value_cipher)
    return {
        "id": row.id,
        "platformCode": row.platform_code,
        "name": row.name,
        "value": value if include_value else mask_value(value),
        "valueLength": len(value),
        "domain": row.domain,
        "path": row.path,
        "expiresAt": row.expires_at.strftime("%Y-%m-%d %H:%M:%S") if row.expires_at else None,
        "expiryStatus": _status_of(row.expires_at),
        "source": row.source,
        "updatedAt": row.updated_at.strftime("%Y-%m-%d %H:%M:%S") if row.updated_at else None,
    }


# ---------------------------------------------------------------- 列表 / 增删改


def platform_options() -> list[dict[str, str]]:
    return [{"code": code, **meta} for code, meta in PLATFORMS.items()]


def list_cookies(db: Session, platform: str | None = None) -> dict[str, Any]:
    """列表 + 各平台的 .env 回落状态（让用户看到「库里空但 .env 有值」）。"""
    stmt = select(CollectCookie).where(CollectCookie.deleted_at.is_(None))
    if platform:
        _ensure_platform(platform)
        stmt = stmt.where(CollectCookie.platform_code == platform)
    rows = db.execute(stmt.order_by(CollectCookie.platform_code, CollectCookie.name)).scalars().all()
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        counts[row.platform_code] += 1
    platforms = []
    for code, meta in PLATFORMS.items():
        env_cookie = _env_cookie(code)
        platforms.append({
            "code": code,
            "name": meta["name"],
            "envKey": meta["envKey"],
            "domainHint": meta["domainHint"],
            "description": meta["description"],
            "count": counts.get(code, 0),
            "envConfigured": bool(env_cookie),
            # 库里没有时采集仍可用 .env，这点必须让用户看见，否则会误以为「没配」
            "usingEnvFallback": counts.get(code, 0) == 0 and bool(env_cookie),
        })
    return {"platforms": platforms, "items": [to_dict(row) for row in rows]}


def _ensure_platform(platform: str) -> str:
    code = (platform or "").strip().lower()
    if code not in PLATFORMS:
        raise E.param_invalid(f"平台只能是 {' / '.join(PLATFORMS)}")
    return code


def _clean_name(name: Any) -> str:
    text = str(name or "").strip()
    if not text:
        raise E.param_invalid("Cookie 名称不能为空")
    if len(text) > 128:
        raise E.param_invalid("Cookie 名称不能超过 128 字符")
    if any(ch in text for ch in ";= \t"):
        raise E.param_invalid("Cookie 名称不能包含空格、分号或等号")
    return text


def save_cookie(
    db: Session,
    *,
    platform_code: str,
    name: str,
    value: Any = None,
    domain: str = "",
    path: str = "/",
    expires_at: Any = None,
    cookie_id: int | None = None,
    source: str = "manual",
) -> dict[str, Any]:
    """新增或更新（平台 + 名称唯一）。值留空/仍是掩码时保持原值。"""
    platform = _ensure_platform(platform_code)
    clean_name = _clean_name(name)
    row = db.execute(
        select(CollectCookie).where(
            CollectCookie.platform_code == platform,
            CollectCookie.name == clean_name,
            CollectCookie.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if cookie_id and row is None:
        row = db.get(CollectCookie, cookie_id)
        if row is None or row.deleted_at is not None:
            raise E.not_found("Cookie 不存在")
        if row.platform_code != platform or row.name != clean_name:
            # 改平台或改名时若目标键已存在，直接合并到目标行，避免唯一键冲突
            duplicated = db.execute(
                select(CollectCookie).where(
                    CollectCookie.platform_code == platform,
                    CollectCookie.name == clean_name,
                    CollectCookie.id != row.id,
                    CollectCookie.deleted_at.is_(None),
                )
            ).scalar_one_or_none()
            if duplicated is not None:
                db.delete(duplicated)
                db.flush()

    if row is None:
        row = CollectCookie(platform_code=platform, name=clean_name)
        db.add(row)

    text_value = None if value is None else str(value)
    if text_value is not None and text_value and not is_masked(text_value):
        row.value_cipher = encrypt_secret(text_value.strip())
    elif row.id is None or not row.value_cipher:
        raise E.param_invalid("Cookie 值不能为空")

    row.domain = str(domain or "").strip()[:128]
    row.path = (str(path or "/").strip() or "/")[:64]
    row.expires_at = _parse_expires(expires_at) if expires_at not in (None, "") else None
    row.source = source
    db.commit()
    db.refresh(row)
    invalidate_cache()
    return to_dict(row)


def delete_cookie(db: Session, cookie_id: int) -> None:
    row = db.get(CollectCookie, cookie_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("Cookie 不存在")
    # Cookie 是配置数据：物理删除，避免「删了同名再加」被软删行挡住
    db.delete(row)
    db.commit()
    invalidate_cache()


def clear_cookies(db: Session, platform: str | None = None) -> int:
    conditions = [CollectCookie.deleted_at.is_(None)]
    if platform:
        conditions.append(CollectCookie.platform_code == _ensure_platform(platform))
    result = db.execute(delete(CollectCookie).where(*conditions))
    db.commit()
    invalidate_cache()
    return int(result.rowcount or 0)


# ---------------------------------------------------------------- 导入 / 导出


def import_cookies(
    db: Session, *, platform_code: str, text: str, mode: str = "merge"
) -> dict[str, Any]:
    """批量导入：mode=merge 覆盖同名、replace 先清空该平台。"""
    platform = _ensure_platform(platform_code)
    parsed = parse_cookie_text(text)
    if not parsed:
        raise E.param_invalid("没有解析到任何 Cookie，请检查粘贴内容（形如 BDUSS=xxx; SUB=yyy）")
    removed = clear_cookies(db, platform) if mode == "replace" else 0
    created = 0
    updated = 0
    for item in parsed:
        existed = db.execute(
            select(CollectCookie.id).where(
                CollectCookie.platform_code == platform,
                CollectCookie.name == item["name"],
                CollectCookie.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        save_cookie(
            db,
            platform_code=platform,
            name=item["name"],
            value=item["value"],
            domain=item.get("domain") or "",
            path=item.get("path") or "/",
            expires_at=item.get("expiresAt"),
            source="import",
        )
        if existed:
            updated += 1
        else:
            created += 1
    return {"platformCode": platform, "created": created, "updated": updated, "removed": removed}


def export_text(
    db: Session, *, platform: str | None = None, include_values: bool = False
) -> str:
    """导出为「name=value」文本：默认掩码，勾选后才输出真实值（导出即凭据外泄风险）。"""
    stmt = select(CollectCookie).where(CollectCookie.deleted_at.is_(None))
    if platform:
        stmt = stmt.where(CollectCookie.platform_code == _ensure_platform(platform))
    rows = db.execute(stmt.order_by(CollectCookie.platform_code, CollectCookie.name)).scalars().all()
    lines: list[str] = []
    current = ""
    for row in rows:
        if row.platform_code != current:
            current = row.platform_code
            lines.append(f"# {PLATFORMS.get(current, {}).get('name', current)}")
        raw = decrypt_secret(row.value_cipher)
        value = raw if include_values else mask_value(raw)
        extra = []
        if row.domain:
            extra.append(f"Domain={row.domain}")
        if row.path and row.path != "/":
            extra.append(f"Path={row.path}")
        if row.expires_at:
            extra.append(f"Expires={row.expires_at.strftime('%Y-%m-%d %H:%M:%S')}")
        suffix = f"; {'; '.join(extra)}" if extra else ""
        lines.append(f"{row.name}={value}{suffix}")
    return "\n".join(lines)


def sync_from_env(db: Session) -> dict[str, int]:
    """把 .env 里的 Cookie 迁移进库（幂等：库里该平台已有数据则跳过）。"""
    created: dict[str, int] = {}
    for platform in PLATFORMS:
        raw = _env_cookie(platform)
        if not raw:
            continue
        exists = db.execute(
            select(CollectCookie.id).where(
                CollectCookie.platform_code == platform,
                CollectCookie.deleted_at.is_(None),
            ).limit(1)
        ).scalar_one_or_none()
        if exists:
            continue
        parsed = parse_cookie_text(raw)
        for item in parsed:
            save_cookie(
                db,
                platform_code=platform,
                name=item["name"],
                value=item["value"],
                domain=item.get("domain") or "",
                path=item.get("path") or "/",
                expires_at=item.get("expiresAt"),
                source="env",
            )
        created[platform] = len(parsed)
    return created
