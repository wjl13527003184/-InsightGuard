"""FastAPI 应用入口。

统一响应体 `{code, message, data, traceId}`、统一异常处理、traceId 贯穿（NFR-015/NFR-016）。
"""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException as FastAPIHTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect

from app.core import errors as E
from app.core.config import BACKEND_DIR, settings, validate_runtime_config
from app.core.logging import get_logger, setup_logging, trace_id_ctx
from app.core.response import fail
from app.db.session import check_database, engine

logger = get_logger(__name__)


def _check_state_store_backend() -> None:
    """启动自检：多 worker 配进程内状态时给出明确告警（RISK-001）。

    验证码「一次性」与频率限制都依赖共享状态。单进程部署下内存实现完全正确；
    多 worker 时，A 进程发的验证码在 B 进程必然校验失败，配额也会按进程各算一份。
    这里不强制失败（可能只是本地 `--reload`），但必须在日志里说清楚。
    """
    import os

    from app.core import state

    backend = state.backend_name()
    workers_raw = os.getenv("WEB_CONCURRENCY") or os.getenv("UVICORN_WORKERS") or "1"
    try:
        workers = int(workers_raw)
    except ValueError:
        workers = 1
    if backend == "memory" and workers > 1:
        logger.warning(
            "检测到多 worker 但共享状态为进程内存储：验证码将无法跨进程校验、频率限制按进程各算一份。"
            "请配置 REDIS_URL 或退回单 worker。",
            extra={"workers": workers, "state_backend": backend},
        )
    else:
        logger.info("共享状态自检通过", extra={"workers": workers, "state_backend": backend})


def _verify_schema() -> None:
    """启动自检：表缺失时给出可执行的修复提示，而不是静默失败。"""
    from app import models  # noqa: F401  确保模型已注册
    from app.db.base import Base

    expected = set(Base.metadata.tables.keys())
    existing = set(inspect(engine).get_table_names())
    missing = sorted(expected - existing)
    if missing:
        logger.error(
            "数据库表结构不完整，请先执行 python scripts/init_db.py",
            extra={"missing": missing[:10], "missing_count": len(missing)},
        )
    else:
        logger.info("数据库表结构校验通过", extra={"table_count": len(expected)})


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging("DEBUG" if settings.DEBUG else "INFO")
    validate_runtime_config()
    logger.info(
        "服务启动",
        extra={
            "app": settings.APP_NAME,
            "env": settings.APP_ENV,
            "db": f"{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}",
            "llm_enabled": settings.llm_enabled,
        },
    )
    if check_database():
        _verify_schema()
    else:
        logger.error("数据库连接失败，请检查 MySQL 是否启动及 .env 配置")

    _check_state_store_backend()

    # 后台预热语义向量模型探测：避免首个请求因模型加载/探测而阻塞
    try:
        import threading

        from app.services import embedding_service

        threading.Thread(target=embedding_service.warm_up, name="embedding-warmup", daemon=True).start()
    except Exception as exc:  # noqa: BLE001 - 预热失败不影响主流程
        logger.warning("语义模型预热跳过", extra={"error": str(exc)})

    # 注册真实采集适配器（FR-006 v1.6：B站/贴吧/百度资讯）
    try:
        from app.services.adapters import register_all

        codes = register_all()
        logger.info("采集适配器已注册", extra={"codes": codes})
    except Exception as exc:  # noqa: BLE001 - 注册失败不影响主流程
        logger.warning("采集适配器注册失败", extra={"error": str(exc)})

    # v1.31：采集凭据（第三方 Cookie）健康探测——后台线程延迟首跑，绝不阻塞请求链路
    try:
        from app.services import cookie_health_service

        cookie_health_service.start_probe_thread()
    except Exception as exc:  # noqa: BLE001 - 探测失败不影响主流程
        logger.warning("凭据健康探测启动失败", extra={"error": str(exc)})

    scheduler = None
    try:
        from app.tasks.scheduler import start_scheduler, stop_scheduler

        scheduler = start_scheduler()
    except Exception as exc:  # pragma: no cover - 调度为增强能力
        logger.warning("调度器启动失败，已跳过", extra={"error": str(exc)})

    yield

    if scheduler is not None:
        try:
            from app.tasks.scheduler import stop_scheduler

            stop_scheduler()
        except Exception as exc:  # pragma: no cover - 关闭失败不应阻断进程退出，但必须留痕
            logger.warning("调度器停止失败", extra={"error": str(exc)}, exc_info=True)
    logger.info("服务停止")


app = FastAPI(
    title=settings.APP_NAME,
    description="校园/单位负面舆情分析后台平台（只让负面词入库）",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Trace-Id"],
)


@app.middleware("http")
async def trace_middleware(request: Request, call_next):
    """注入 traceId，记录访问日志与耗时（NFR-016）。"""
    trace_id = request.headers.get("x-trace-id") or uuid.uuid4().hex[:16]
    token = trace_id_ctx.set(trace_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        cost = int((time.perf_counter() - started) * 1000)
        logger.exception(
            "请求异常",
            extra={"method": request.method, "path": request.url.path, "cost_ms": cost},
        )
        raise
    else:
        cost = int((time.perf_counter() - started) * 1000)
        response.headers["X-Trace-Id"] = trace_id
        if request.url.path not in {"/health", "/openapi.json"}:
            logger.info(
                "请求完成",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "cost_ms": cost,
                },
            )
        return response
    finally:
        trace_id_ctx.reset(token)


# ---------------------------------------------------------------- 异常处理


@app.exception_handler(E.BizError)
async def biz_error_handler(request: Request, exc: E.BizError) -> JSONResponse:
    return JSONResponse(status_code=exc.http_status, content=fail(exc.code, exc.message, exc.data))


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {"field": ".".join(str(x) for x in err.get("loc", [])), "reason": err.get("msg", "")}
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=400,
        content=fail(E.Err.PARAM_INVALID, "请求参数校验失败", details),
    )


@app.exception_handler(FastAPIHTTPException)
async def http_exception_handler(request: Request, exc: FastAPIHTTPException) -> JSONResponse:
    code = {
        401: E.Err.TOKEN_INVALID,
        403: E.Err.FORBIDDEN,
        404: E.Err.NOT_FOUND,
        405: E.Err.PARAM_INVALID,
    }.get(exc.status_code, E.Err.INTERNAL)
    return JSONResponse(status_code=exc.status_code, content=fail(code, str(exc.detail)))


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    # NFR-014：数据库等异常统一返回错误码，不抛堆栈
    logger.exception("未处理异常", extra={"path": request.url.path})
    return JSONResponse(status_code=500, content=fail(E.Err.INTERNAL, "系统内部错误，请稍后重试"))


# ---------------------------------------------------------------- 路由与静态资源

from app.api.v1.router import api_router  # noqa: E402  需在异常处理器之后导入

app.include_router(api_router, prefix=settings.API_PREFIX)


@app.get("/health", tags=["基础"], summary="健康检查")
def health() -> dict:
    return {
        "code": 0,
        "message": "ok",
        "data": {
            "app": settings.APP_NAME,
            "version": "1.0.0",
            "database": check_database(),
            "llmEnabled": settings.llm_enabled,
            "time": __import__("app.core.timeutil", fromlist=["now"]).now().strftime("%Y-%m-%d %H:%M:%S"),
        },
        "traceId": trace_id_ctx.get(),
    }


# 前端构建产物托管（生产部署时使用，不存在则忽略）
_frontend_dist = BACKEND_DIR.parent / "frontend" / "dist"
if _frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")
    logger.info("已挂载前端静态资源", extra={"path": str(_frontend_dist)})
