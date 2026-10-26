"""v1 路由聚合器。

按模块拆分文件，统一挂载到 `/api/v1`；模块缺失时跳过并记录警告，
保证工程在增量开发过程中始终可启动。
"""

from __future__ import annotations

import importlib

from fastapi import APIRouter

from app.core.logging import get_logger

logger = get_logger(__name__)

api_router = APIRouter()

#: 模块名 -> 说明（顺序即 OpenAPI 中的展示顺序）
MODULES: list[tuple[str, str]] = [
    ("auth", "认证与身份"),
    ("system", "系统管理：用户/角色/权限/配置/日志"),
    ("keywords", "舆情关键词与触发规则"),
    ("collect", "数据采集与导入任务"),
    ("posts", "舆情监控列表与处置"),
    ("moderation", "内容审核：审核流水与人工复核"),
    ("analysis", "情感分析 / 聚类 / 传播图谱 / 向量"),
    ("dashboard", "数据看板"),
    ("search", "关键词与语义搜索"),
    ("alerts", "预警中心"),
    ("dispatch", "派单、归档与复盘"),
    ("reports", "报表中心与导出"),
    ("ai", "快捷 AI 问答与消息中心"),
]

for _name, _desc in MODULES:
    try:
        _module = importlib.import_module(f"app.api.v1.{_name}")
    except ModuleNotFoundError as exc:
        logger.warning("路由模块尚未实现，已跳过", extra={"module": _name, "reason": str(exc)})
        continue
    _router: APIRouter = getattr(_module, "router", None)  # type: ignore[assignment]
    if _router is None:
        logger.warning("路由模块缺少 router 对象，已跳过", extra={"module": _name})
        continue
    api_router.include_router(_router)
    logger.debug("已挂载路由模块", extra={"module": _name, "desc": _desc})
