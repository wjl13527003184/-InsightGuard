"""结构化日志：JSON 输出 + traceId 贯穿（对应 NFR-016）。

注意：`logging.LogRecord` 保留字段（如 `module`、`msg`、`name`、`args`）不允许通过
`extra` 覆盖，否则 `makeRecord` 会抛 `KeyError`。这里用 `Logger` 包装器自动把冲突键
重命名为 `ctx_*`，业务代码可放心使用语义化字段名。
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime
from typing import Any

# 请求级 traceId，由中间件写入（见 app/main.py）
trace_id_ctx: ContextVar[str] = ContextVar("trace_id", default="-")
_user_ctx: ContextVar[str] = ContextVar("current_user", default="-")

#: LogRecord 自带属性，不能出现在 extra 中
RESERVED_ATTRS: frozenset[str] = frozenset(
    {
        "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
        "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
        "created", "msecs", "relativeCreated", "thread", "threadName",
        "processName", "process", "taskName", "message", "asctime", "extra",
    }
)

CTX_PREFIX = "ctx_"


class JsonFormatter(logging.Formatter):
    """输出单行 JSON，便于采集与检索。"""

    def format(self, record: logging.LogRecord) -> str:  # noqa: A003
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
            "level": record.levelname,
            "logger": record.name,
            "module": record.module,
            "func": record.funcName,
            "line": record.lineno,
            "traceId": trace_id_ctx.get(),
            "user": _user_ctx.get(),
            "msg": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key in RESERVED_ATTRS or key.startswith("_"):
                continue
            if key.startswith(CTX_PREFIX):
                name = key[len(CTX_PREFIX):]
                if name in payload:
                    payload[key] = value          # 与固定字段重名时保留前缀，避免覆盖
                else:
                    payload[name] = value
            else:
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class SafeLogger:
    """标准 logger 的包装器：自动处理 extra 键名冲突。"""

    __slots__ = ("_logger",)

    def __init__(self, logger: logging.Logger) -> None:
        object.__setattr__(self, "_logger", logger)

    # -------------------------------------------------- 内部

    @staticmethod
    def _clean(kwargs: dict[str, Any]) -> dict[str, Any]:
        extra = kwargs.get("extra")
        if not extra:
            return kwargs
        kwargs["extra"] = {
            (CTX_PREFIX + key if key in RESERVED_ATTRS else key): value
            for key, value in extra.items()
        }
        return kwargs

    # -------------------------------------------------- 委托

    def __getattr__(self, item: str) -> Any:
        return getattr(object.__getattribute__(self, "_logger"), item)

    def debug(self, msg: Any, *args: Any, **kwargs: Any) -> None:
        self._logger.debug(msg, *args, **self._clean(kwargs))

    def info(self, msg: Any, *args: Any, **kwargs: Any) -> None:
        self._logger.info(msg, *args, **self._clean(kwargs))

    def warning(self, msg: Any, *args: Any, **kwargs: Any) -> None:
        self._logger.warning(msg, *args, **self._clean(kwargs))

    def error(self, msg: Any, *args: Any, **kwargs: Any) -> None:
        self._logger.error(msg, *args, **self._clean(kwargs))

    def exception(self, msg: Any, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("exc_info", True)
        self._logger.error(msg, *args, **self._clean(kwargs))

    def critical(self, msg: Any, *args: Any, **kwargs: Any) -> None:
        self._logger.critical(msg, *args, **self._clean(kwargs))


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    # 降低三方库噪音
    for noisy in ("uvicorn.access", "sqlalchemy.engine.Engine", "jieba", "apscheduler", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> SafeLogger:
    if not logging.getLogger().handlers:
        setup_logging()
    return SafeLogger(logging.getLogger(name))


def bind_user(username: str | None) -> None:
    _user_ctx.set(username or "-")
