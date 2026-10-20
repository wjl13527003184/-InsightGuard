"""后台任务失败原因收敛（SEV-001）：落库文案不得携带底层异常细节。"""

from app.core.logging import trace_id_ctx
from app.services.task_error import describe_task_error


class _DbError(Exception):
    """伪 pymysql 异常：模块名决定分类结果。"""


_DbError.__module__ = "pymysql.err"


def test_db_error_is_masked_with_code():
    text = describe_task_error(_DbError("(1045, Access denied for user 'root')"), kind="报表生成")

    assert text.startswith("报表生成失败：")
    assert "E-TASK-DB" in text
    # 原始异常细节不得出现在给用户看的文案里
    assert "1045" not in text
    assert "Access denied" not in text
    assert "pymysql" not in text


def test_timeout_error_maps_to_timeout_code():
    text = describe_task_error(TimeoutError("deadline exceeded"), kind="向量化")
    assert "E-TASK-TIMEOUT" in text
    assert "deadline" not in text


def test_value_error_maps_to_param_code():
    text = describe_task_error(ValueError("bad range"), kind="数据导入")
    assert "E-TASK-PARAM" in text
    assert "bad range" not in text


def test_unknown_error_falls_back_to_generic_code():
    text = describe_task_error(RuntimeError("boom"), kind="模拟造数")
    assert "E-TASK-UNKNOWN" in text
    assert "boom" not in text


def test_trace_id_is_appended_when_present():
    token = trace_id_ctx.set("trace-abc123")
    try:
        text = describe_task_error(RuntimeError("boom"), kind="报表生成")
    finally:
        trace_id_ctx.reset(token)
    assert "trace-abc123" in text


def test_message_length_is_bounded():
    text = describe_task_error(RuntimeError("x" * 5000), kind="报表生成")
    assert len(text) <= 200
