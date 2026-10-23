"""统一错误码与业务异常（对应 NFR-015）。"""

from __future__ import annotations

from typing import Any


class Err:
    """统一错误码表。0 表示成功；其余按 HTTP 状态 + 两位序号编码。"""

    OK = 0

    PARAM_INVALID = 40001
    PARAM_MISSING = 40002
    RANGE_INVALID = 40003
    CAPTCHA_REQUIRED = 40004
    CAPTCHA_INVALID = 40005
    CAPTCHA_EXPIRED = 40006

    AUTH_FAILED = 40101
    TOKEN_INVALID = 40102
    TOKEN_EXPIRED = 40103
    ACCOUNT_DISABLED = 40104

    FORBIDDEN = 40301
    DATA_SCOPE_FORBIDDEN = 40302

    NOT_FOUND = 40401

    CONFLICT = 40901
    VERSION_CONFLICT = 40902
    STATE_CONFLICT = 40903
    DUPLICATE = 40904
    REFERENCED = 40905

    FILE_GONE = 41001

    FILE_TOO_LARGE = 41301
    UNSUPPORTED_MEDIA = 41501

    ACCOUNT_LOCKED = 42301

    TOO_MANY_REQUESTS = 42901

    INTERNAL = 50001

    UPSTREAM_UNAVAILABLE = 50301


class BizError(Exception):
    """业务异常：由全局异常处理器统一转换为响应体。"""

    def __init__(
        self,
        message: str,
        code: int = Err.PARAM_INVALID,
        http_status: int = 400,
        data: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status
        self.data = data


# ---------- 语义化构造函数（供业务层直接抛出） ----------

def param_invalid(message: str = "参数不合法", data: Any = None) -> BizError:
    return BizError(message, Err.PARAM_INVALID, 400, data)


def range_invalid(message: str = "区间参数不合法") -> BizError:
    return BizError(message, Err.RANGE_INVALID, 400)


def auth_failed(message: str = "账号或密码错误") -> BizError:
    return BizError(message, Err.AUTH_FAILED, 401)


def captcha_required(message: str = "请输入验证码") -> BizError:
    return BizError(message, Err.CAPTCHA_REQUIRED, 400)


def captcha_invalid(message: str = "验证码错误，请重新输入") -> BizError:
    return BizError(message, Err.CAPTCHA_INVALID, 400)


def captcha_expired(message: str = "验证码已过期，请重新获取") -> BizError:
    return BizError(message, Err.CAPTCHA_EXPIRED, 400)


def token_expired(message: str = "登录状态已过期，请重新登录") -> BizError:
    return BizError(message, Err.TOKEN_EXPIRED, 401)


def account_disabled(message: str = "账号已被禁用，请联系管理员") -> BizError:
    return BizError(message, Err.ACCOUNT_DISABLED, 401)


def account_locked(minutes: int, message: str | None = None) -> BizError:
    return BizError(message or f"密码错误次数过多，账号已锁定 {minutes} 分钟", Err.ACCOUNT_LOCKED, 423)


def forbidden(message: str = "无权限执行该操作") -> BizError:
    return BizError(message, Err.FORBIDDEN, 403)


def data_scope_forbidden(message: str = "无权访问该数据") -> BizError:
    return BizError(message, Err.DATA_SCOPE_FORBIDDEN, 403)


def not_found(message: str = "数据不存在") -> BizError:
    return BizError(message, Err.NOT_FOUND, 404)


def conflict(message: str = "数据已存在", code: int = Err.CONFLICT) -> BizError:
    return BizError(message, code, 409)


def duplicate(message: str = "数据重复") -> BizError:
    return BizError(message, Err.DUPLICATE, 409)


def version_conflict(message: str = "配置已被他人修改，请刷新后重试") -> BizError:
    return BizError(message, Err.VERSION_CONFLICT, 409)


def state_conflict(message: str = "当前状态不允许该操作") -> BizError:
    return BizError(message, Err.STATE_CONFLICT, 409)


def referenced(message: str = "数据被引用，无法删除") -> BizError:
    return BizError(message, Err.REFERENCED, 409)


def file_too_large(message: str = "文件超过上限，请拆分后重传") -> BizError:
    return BizError(message, Err.FILE_TOO_LARGE, 413)


def unsupported_media(message: str = "不支持的文件格式") -> BizError:
    return BizError(message, Err.UNSUPPORTED_MEDIA, 415)


def file_gone(message: str = "文件已过期被清理，请重新生成") -> BizError:
    return BizError(message, Err.FILE_GONE, 410)


def too_many_requests(message: str = "操作过于频繁，请稍后再试") -> BizError:
    return BizError(message, Err.TOO_MANY_REQUESTS, 429)


def upstream_unavailable(message: str = "上游服务不可用") -> BizError:
    return BizError(message, Err.UPSTREAM_UNAVAILABLE, 503)


def internal(message: str = "系统内部错误") -> BizError:
    return BizError(message, Err.INTERNAL, 500)
