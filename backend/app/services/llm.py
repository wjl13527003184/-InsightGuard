"""LLM 增强层：DeepSeek 调用、超时重试、熔断与降级。

对应 FR-016 / NFR-012 / EDGE-015：
  - 未配置 API Key 或熔断打开 -> `available()` 为 False，业务层直接走规则兜底；
  - 超时 10s、最多重试 2 次、退避；
  - 返回内容必须能被 JSON 解析，否则视为失败并降级；
  - 任何失败都不阻塞入库链路。
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

MODEL_RULE = "rule"
MODEL_RULE_FALLBACK = "rule-fallback"
MODEL_LLM = "llm"

#: `yuqing_analysis.model_version` 列宽（VARCHAR(32)），模型名超出即截断
MODEL_VERSION_MAX_LENGTH = 32
#: 规则侧取值：非这两个值即代表 LLM 复核成功（此时存的是真实模型名）
RULE_MODEL_VERSIONS = frozenset({MODEL_RULE, MODEL_RULE_FALLBACK})

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


def format_model_version(model: str | None) -> str:
    """把 LLM 实际调用的模型名写入 `model_version`（详情页据此写明「用的哪个模型」）。

    例：`deepseek-flash`。模型名缺失时回落默认配置，超长按列宽截断。
    """
    name = (model or settings.DEEPSEEK_MODEL or MODEL_LLM).strip()
    return name[:MODEL_VERSION_MAX_LENGTH] or MODEL_LLM


def is_llm_version(version: str | None) -> bool:
    """判断 `model_version` 是否代表 LLM 复核成功（非 rule / rule-fallback 即为具体模型名）。"""
    return bool(version) and version not in RULE_MODEL_VERSIONS


@dataclass
class LLMResult:
    ok: bool
    content: str = ""
    error: str | None = None
    model: str = settings.DEEPSEEK_MODEL
    cost_ms: int = 0
    degraded: bool = False


class _CircuitBreaker:
    """轻量熔断器：连续失败达到阈值后打开一段时间，避免持续拖慢请求。"""

    def __init__(self, threshold: int, open_seconds: int) -> None:
        self.threshold = threshold
        self.open_seconds = open_seconds
        self.failures = 0
        self.opened_until = 0.0
        self._lock = threading.Lock()

    @property
    def is_open(self) -> bool:
        with self._lock:
            if self.opened_until and time.time() < self.opened_until:
                return True
            if self.opened_until and time.time() >= self.opened_until:
                self.opened_until = 0.0
                self.failures = 0
            return False

    def record_success(self) -> None:
        with self._lock:
            self.failures = 0
            self.opened_until = 0.0

    def record_failure(self) -> None:
        with self._lock:
            self.failures += 1
            if self.failures >= self.threshold:
                self.opened_until = time.time() + self.open_seconds
                logger.warning(
                    "LLM 熔断器已打开",
                    extra={"failures": self.failures, "open_seconds": self.open_seconds},
                )

    def state(self) -> str:
        return "open" if self.is_open else "closed"


_breaker = _CircuitBreaker(settings.LLM_CIRCUIT_FAIL_THRESHOLD, settings.LLM_CIRCUIT_OPEN_SECONDS)
_client: httpx.Client | None = None
_client_lock = threading.Lock()


def _get_client() -> httpx.Client:
    global _client
    with _client_lock:
        if _client is None:
            _client = httpx.Client(
                base_url=settings.DEEPSEEK_BASE_URL.rstrip("/"),
                timeout=settings.LLM_TIMEOUT_SECONDS,
                headers={"Content-Type": "application/json"},
            )
        return _client


def llm_status() -> dict[str, Any]:
    return {
        "enabled": settings.llm_enabled,
        "model": settings.DEEPSEEK_MODEL,
        "circuit": _breaker.state(),
        "timeoutSeconds": settings.LLM_TIMEOUT_SECONDS,
        "message": "AI 增强已启用" if settings.llm_enabled else "AI 增强未启用（当前为规则模式）",
    }


def available() -> bool:
    return settings.llm_enabled and not _breaker.is_open


def chat(
    prompt: str,
    *,
    system: str | None = None,
    json_mode: bool = False,
    temperature: float = 0.2,
) -> LLMResult:
    """同步调用 DeepSeek；失败返回 `ok=False` 且 `degraded=True`。"""
    if not settings.llm_enabled:
        return LLMResult(ok=False, error="未配置 DEEPSEEK_API_KEY", degraded=True)
    if _breaker.is_open:
        return LLMResult(ok=False, error="LLM 熔断中，暂时降级", degraded=True)

    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    payload: dict[str, Any] = {
        "model": settings.DEEPSEEK_MODEL,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    started = time.perf_counter()
    last_error = ""
    for attempt in range(settings.LLM_MAX_RETRY + 1):
        try:
            response = _get_client().post(
                "/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}"},
            )
            if response.status_code == 429:
                last_error = "上游限流（429）"
                time.sleep(0.5 * (attempt + 1))
                continue
            if response.status_code >= 500:
                last_error = f"上游错误（{response.status_code}）"
                time.sleep(0.5 * (attempt + 1))
                continue
            response.raise_for_status()
            data = response.json()
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "") or ""
            _breaker.record_success()
            return LLMResult(
                ok=True,
                content=content.strip(),
                model=data.get("model", settings.DEEPSEEK_MODEL),
                cost_ms=int((time.perf_counter() - started) * 1000),
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_error = f"网络异常：{exc.__class__.__name__}"
        except Exception as exc:  # noqa: BLE001 - 任何异常都要降级
            last_error = f"调用异常：{exc}"

    _breaker.record_failure()
    logger.warning("LLM 调用失败已降级", extra={"error": last_error, "attempts": settings.LLM_MAX_RETRY + 1})
    return LLMResult(
        ok=False,
        error=last_error,
        cost_ms=int((time.perf_counter() - started) * 1000),
        degraded=True,
    )


def _extract_json(content: str) -> dict[str, Any] | None:
    """把模型输出解析为 JSON 对象；解析失败返回 None（调用方按降级处理）。"""
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        match = _JSON_BLOCK.search(content)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass
    logger.warning("LLM 返回内容无法解析为 JSON，已降级", extra={"preview": content[:120]})
    return None


def chat_json_with_model(
    prompt: str, *, system: str | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    """要求模型返回 JSON 对象，并回传实际调用的模型名。

    返回 `(解析结果, 模型名)`；解析失败时为 `(None, None)`，调用方据此标注 `rule-fallback`。
    """
    result = chat(prompt, system=system, json_mode=True, temperature=0.1)
    if not result.ok or not result.content:
        return None, None
    data = _extract_json(result.content)
    if data is None:
        return None, None
    return data, result.model or settings.DEEPSEEK_MODEL


def chat_json(prompt: str, *, system: str | None = None) -> dict[str, Any] | None:
    """要求模型返回 JSON 对象；解析失败即视为降级（EDGE-015）。"""
    data, _ = chat_json_with_model(prompt, system=system)
    return data
