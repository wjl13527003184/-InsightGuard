"""后台任务的失败原因收敛：落库只写「业务文案 + 错误码」，原始异常只进日志。

背景（审计发现 SEV-001）：导入/分析/报表任务失败时曾直接用 `str(exc)[:500]` 落库，
前端原样展示，导致 `pymysql.err.OperationalError`、`AttributeError` 一类底层信息
暴露给业务用户。这里统一按异常类型映射为可读文案，并附带错误码与 traceId 供排查。
"""

from __future__ import annotations

from app.core.logging import trace_id_ctx

# 错误码 → 排查方向（写进日志，也便于用户报障时口述）
_MAX_LEN = 200


def _classify(exc: BaseException) -> tuple[str, str]:
    module = type(exc).__module__ or ""
    name = type(exc).__name__

    if module.startswith(("pymysql", "sqlalchemy", "MySQLdb", "sqlite3")):
        return "E-TASK-DB", "数据读写异常，请稍后重试"
    if isinstance(exc, (TimeoutError,)) or "Timeout" in name or "Deadline" in name:
        return "E-TASK-TIMEOUT", "任务执行超时，请缩小范围后重试"
    if isinstance(exc, (PermissionError,)) or "Permission" in name:
        return "E-TASK-PERM", "权限不足，任务已中止"
    if isinstance(exc, (ValueError, KeyError, TypeError, AssertionError)):
        return "E-TASK-PARAM", "任务参数或数据格式不符合要求，请检查后重试"
    if isinstance(exc, OSError) or "MemoryError" in name:
        return "E-TASK-IO", "文件写入或资源申请失败，请检查磁盘空间后重试"
    return "E-TASK-UNKNOWN", "任务执行异常，请联系管理员"


def describe_task_error(exc: BaseException, *, kind: str = "任务") -> str:
    """把底层异常转成可展示的业务文案，例如：

    ``报表生成失败：数据读写异常，请稍后重试（错误码 E-TASK-DB，traceId 4f2a…）``
    """
    code, message = _classify(exc)
    text = f"{kind}失败：{message}（错误码 {code}"
    trace_id = trace_id_ctx.get()
    if trace_id and trace_id != "-":
        text += f"，traceId {trace_id}"
    text += "）"
    return text[:_MAX_LEN]
