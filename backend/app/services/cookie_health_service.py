"""采集凭据（第三方站点 Cookie）健康探测（v1.31）。

## 为什么只能「探测」不能「自动续期」

百度 / 微博 / B站 的登录态 Cookie 由浏览器登录会话产生，服务端**没有**可调用的
续期接口；想拿到新 Cookie 必须人工登录浏览器再复制。伪造登录态、破解签名、
模拟登录流程都属于规格「非目标」第 1 条明确禁止的动作，因此这里只做：

  1. 定期用**一次**轻量请求验证 Cookie 是否还能拿到数据；
  2. 结果落 `collect_credential_health`，采集管理页按要求红/黄/绿展示；
  3. 失效时在 message 里给出「去 backend/.env 更新 XXX_COOKIE」的可执行指引。

## 触发方式

- 后台线程：启动后延迟 `COOKIE_PROBE_DELAY_SECONDS` 首跑，之后每
  `COOKIE_PROBE_INTERVAL_MINUTES` 分钟一轮（默认 6 小时，检查 3 个站点共 3 次请求）。
- 手动：采集管理页「重新检测」按钮 → `POST /collect/credentials/probe`。
- 采集回写：适配器报告 `cookieExpired` 时直接标记 expired（`mark_from_collect`），
  不必等下一轮探测。

## 状态口径

| status | 含义 | 页面表现 |
| --- | --- | --- |
| `valid` | 带 Cookie 能正常拿到数据 | 绿 |
| `expired` | 被重定向登录页 / 未登录响应 | 红（需更新 .env） |
| `risk` | 命中风控验证页，Cookie 多半仍有效 | 黄（降低频率） |
| `unconfigured` | `.env` 未配置该 Cookie | 灰 |
| `unknown` | 探测异常或页面结构无法判定 | 灰 |
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import requests
from sqlalchemy import select

from app.core.config import settings
from app.core.logging import get_logger
from app.core.timeutil import now
from app.db.session import session_scope
from app.services import cookie_store_service as cookie_store

logger = get_logger(__name__)

STATUS_VALID = "valid"
STATUS_EXPIRED = "expired"
STATUS_RISK = "risk"
STATUS_UNCONFIGURED = "unconfigured"
STATUS_UNKNOWN = "unknown"

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_REDIRECTS = frozenset({301, 302, 303, 307, 308})

#: 判定为「登录态失效」的页面特征
_LOGIN_TOKENS = ("passport", "/login", "请先登录", "登录/注册", "扫码登录")
#: 判定为「命中风控」的页面特征（Cookie 可能仍有效，只是被限流）
_RISK_TOKENS = ("百度安全验证", "请输入验证码", "访问过于频繁", "频繁访问", "环境异常")


def _probe_baidu(cookie: str, http: requests.Session) -> tuple[str, str]:
    """百度系（资讯/贴吧/知乎发现共用）：能返回正常搜索结果页即视为有效。"""
    resp = http.get(
        "https://www.baidu.com/s",
        params={"wd": "校园舆情"},
        headers={"User-Agent": _UA, "Cookie": cookie, "Accept-Language": "zh-CN,zh;q=0.9"},
        timeout=10,
        allow_redirects=False,
    )
    location = str(resp.headers.get("Location") or "").lower()
    if resp.status_code in _REDIRECTS and any(token in location for token in _LOGIN_TOKENS):
        return STATUS_EXPIRED, "请求被重定向到百度登录页，Cookie 已失效"
    if resp.status_code != 200:
        return STATUS_UNKNOWN, f"百度返回 HTTP {resp.status_code}，无法判定"
    body = resp.text or ""
    if any(token in body for token in _RISK_TOKENS):
        return STATUS_RISK, "百度返回安全验证页（Cookie 可能仍有效，建议降低频率后重试）"
    if len(body) < 20_000:
        return STATUS_EXPIRED, "搜索结果页异常缩小，疑似未登录状态"
    return STATUS_VALID, "百度搜索结果可正常获取"


def _probe_weibo(cookie: str, http: requests.Session) -> tuple[str, str]:
    """微博：搜索页能出结果卡片才算有效（未登录会跳 passport / 返回 432）。"""
    resp = http.get(
        "https://s.weibo.com/weibo",
        params={"q": "校园"},
        headers={
            "User-Agent": _UA,
            "Cookie": cookie,
            "Referer": "https://weibo.com/",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
        timeout=10,
        allow_redirects=False,
    )
    location = str(resp.headers.get("Location") or "").lower()
    if resp.status_code in _REDIRECTS and any(token in location for token in _LOGIN_TOKENS):
        return STATUS_EXPIRED, "微博搜索被重定向到登录页，Cookie 已失效"
    if resp.status_code == 432:
        return STATUS_EXPIRED, "微博返回 432（未登录或 Cookie 已失效）"
    if resp.status_code != 200:
        return STATUS_UNKNOWN, f"微博返回 HTTP {resp.status_code}，无法判定"
    body = resp.text or ""
    if any(token in body for token in _LOGIN_TOKENS):
        return STATUS_EXPIRED, "微博搜索页回落为登录页，Cookie 已失效"
    if any(token in body for token in _RISK_TOKENS):
        return STATUS_RISK, "微博返回验证页（Cookie 可能仍有效，建议降低频率）"
    if "card-wrap" in body:
        return STATUS_VALID, "微博搜索结果可正常获取"
    return STATUS_UNKNOWN, "未解析到结果卡片（可能关键词无结果）"


def _probe_bilibili(cookie: str, http: requests.Session) -> tuple[str, str]:
    """B站：官方 nav 接口直接给 isLogin，是最干净的判定。"""
    resp = http.get(
        "https://api.bilibili.com/x/web-interface/nav",
        headers={"User-Agent": _UA, "Cookie": cookie, "Referer": "https://www.bilibili.com/"},
        timeout=10,
    )
    if resp.status_code != 200:
        return STATUS_UNKNOWN, f"B站接口返回 HTTP {resp.status_code}，无法判定"
    try:
        payload = resp.json()
    except ValueError:
        return STATUS_UNKNOWN, "B站接口返回非 JSON"
    code = payload.get("code")
    data = payload.get("data") or {}
    if code == 0 and data.get("isLogin"):
        return STATUS_VALID, "B站登录态有效"
    if code in {-101, -111}:
        return STATUS_EXPIRED, "B站返回未登录（Cookie 已失效）"
    if code == -412:
        return STATUS_RISK, "B站接口命中风控（请求被拦截）"
    return STATUS_UNKNOWN, f"B站接口返回 code={code}，无法判定"


@dataclass(frozen=True)
class CredentialSpec:
    code: str
    name: str
    setting: str
    env_key: str
    probe: Callable[[str, requests.Session], tuple[str, str]]


#: 需要人工维护 Cookie 的平台（顺序即页面展示顺序）
SPECS: tuple[CredentialSpec, ...] = (
    CredentialSpec("baidu", "百度系（资讯 / 贴吧 / 知乎发现）", "BAIDU_COOKIE", "BAIDU_COOKIE", _probe_baidu),
    CredentialSpec("weibo", "微博", "WEIBO_COOKIE", "WEIBO_COOKIE", _probe_weibo),
    CredentialSpec("bilibili", "B站", "BILIBILI_COOKIE", "BILIBILI_COOKIE", _probe_bilibili),
)

_SPEC_BY_CODE = {spec.code: spec for spec in SPECS}

_thread_lock = threading.Lock()
_thread_started = False


def _new_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": _UA, "Accept-Language": "zh-CN,zh;q=0.9"})
    return session


def _cookie_of(spec: CredentialSpec) -> str:
    """探测用的 Cookie：与采集同源（Cookie 库优先，库里没有回落 .env）。"""
    return cookie_store.cookie_header(spec.code)


def probe_platform(
    code: str, *, http: requests.Session | None = None
) -> dict[str, Any]:
    """探测单个平台（不落库，便于单测）；返回结果字典，永不抛异常。"""
    spec = _SPEC_BY_CODE.get(code)
    if spec is None:
        raise KeyError(f"未知凭据平台：{code}")
    cookie = _cookie_of(spec)
    if not cookie:
        return {
            "platformCode": code,
            "name": spec.name,
            "envKey": spec.env_key,
            "configured": False,
            "status": STATUS_UNCONFIGURED,
            "message": f"未配置 {spec.env_key}（backend/.env）",
            "latencyMs": 0,
            "checkedAt": None,
        }

    session = http or _new_session()
    started = time.perf_counter()
    try:
        status, message = spec.probe(cookie, session)
    except Exception as exc:  # noqa: BLE001 - 探测失败不能让后台线程或接口 500
        status, message = STATUS_UNKNOWN, f"探测失败：{type(exc).__name__}"
    latency = int((time.perf_counter() - started) * 1000)
    return {
        "platformCode": code,
        "name": spec.name,
        "envKey": spec.env_key,
        "configured": True,
        "status": status,
        "message": message,
        "latencyMs": latency,
        "checkedAt": now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _persist(results: list[dict[str, Any]], source: str) -> None:
    from app.models.credential import CollectCredentialHealth

    with session_scope() as db:
        for item in results:
            row = db.execute(
                select(CollectCredentialHealth).where(
                    CollectCredentialHealth.platform_code == item["platformCode"],
                    CollectCredentialHealth.deleted_at.is_(None),
                )
            ).scalar_one_or_none()
            if row is None:
                row = CollectCredentialHealth(platform_code=item["platformCode"])
                db.add(row)
            row.status = item["status"]
            row.message = (item["message"] or "")[:255]
            row.latency_ms = item["latencyMs"]
            row.source = source
            row.checked_at = now() if item["configured"] else None


def probe_all(*, source: str = "auto", http: requests.Session | None = None) -> list[dict[str, Any]]:
    """串行探测全部平台并落库；单个平台失败不影响其它平台。"""
    session = http or _new_session()
    results = [probe_platform(spec.code, http=session) for spec in SPECS]
    try:
        _persist(results, source)
    except Exception as exc:  # noqa: BLE001 - 落库失败只告警，探测结果仍返回给调用方
        logger.warning("凭据健康结果落库失败", extra={"error": str(exc)})
    for item in results:
        if item["status"] in {STATUS_EXPIRED, STATUS_RISK, STATUS_UNKNOWN}:
            logger.warning(
                "采集凭据状态异常",
                extra={
                    "platform": item["platformCode"],
                    "status": item["status"],
                    "message": item["message"],
                },
            )
    return results


def list_health() -> list[dict[str, Any]]:
    """返回全部平台的状态（未探测过的给 unknown），供采集管理页展示。"""
    from app.models.credential import CollectCredentialHealth

    with session_scope() as db:
        rows = db.execute(
            select(CollectCredentialHealth).where(CollectCredentialHealth.deleted_at.is_(None))
        ).scalars().all()
    by_code = {row.platform_code: row for row in rows}
    result: list[dict[str, Any]] = []
    for spec in SPECS:
        row = by_code.get(spec.code)
        configured = bool(_cookie_of(spec))
        result.append({
            "platformCode": spec.code,
            "name": spec.name,
            "envKey": spec.env_key,
            "configured": configured,
            "status": row.status if row else (STATUS_UNKNOWN if configured else STATUS_UNCONFIGURED),
            "message": row.message if row else ("等待首次探测" if configured else f"未配置 {spec.env_key}"),
            "latencyMs": row.latency_ms if row else 0,
            "source": row.source if row else None,
            "checkedAt": row.checked_at.strftime("%Y-%m-%d %H:%M:%S")
            if row and row.checked_at else None,
        })
    return result


def mark_from_collect(code: str, message: str) -> None:
    """采集过程中发现 Cookie 失效时回写，避免要等到下一轮定时探测才变红。"""
    from app.models.credential import CollectCredentialHealth

    try:
        with session_scope() as db:
            row = db.execute(
                select(CollectCredentialHealth).where(
                    CollectCredentialHealth.platform_code == code,
                    CollectCredentialHealth.deleted_at.is_(None),
                )
            ).scalar_one_or_none()
            if row is None:
                row = CollectCredentialHealth(platform_code=code)
                db.add(row)
            row.status = STATUS_EXPIRED
            row.message = message[:255]
            row.source = "collect"
            row.checked_at = now()
    except Exception as exc:  # noqa: BLE001 - 回写失败不影响采集结果
        logger.warning("采集侧凭据状态回写失败", extra={"platform": code, "error": str(exc)})


def _loop() -> None:  # pragma: no cover - 后台线程，单测直接调用 probe_all
    time.sleep(max(0, int(settings.COOKIE_PROBE_DELAY_SECONDS)))
    while True:
        try:
            probe_all(source="auto")
        except Exception as exc:  # noqa: BLE001
            logger.warning("凭据健康探测异常", extra={"error": str(exc)})
        time.sleep(max(60, int(settings.COOKIE_PROBE_INTERVAL_MINUTES) * 60))


def start_probe_thread() -> None:
    """启动后台探测线程（幂等；COOKIE_PROBE_ENABLED=false 时不起线程）。"""
    global _thread_started
    if not settings.COOKIE_PROBE_ENABLED:
        logger.info("凭据健康探测已关闭（COOKIE_PROBE_ENABLED=false）")
        return
    with _thread_lock:
        if _thread_started:
            return
        _thread_started = True
    threading.Thread(target=_loop, name="cookie-health-probe", daemon=True).start()
