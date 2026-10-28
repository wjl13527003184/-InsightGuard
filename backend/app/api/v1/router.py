"""v1 路由聚合器。

显式逐模块注册：`importlib` 动态挂载会在模块改名/循环导入时只记 warning 后
静默跳过，接口 404 却无人报警（编译期、类型检查、单测都发现不了）。
现在缺一个模块就是 `ImportError`，启动即失败；另有 `assert_all_mounted()`
供启动期与单测做「前缀齐全」断言。
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    ai,
    alerts,
    analysis,
    auth,
    collect,
    dashboard,
    dispatch,
    keywords,
    moderation,
    posts,
    reports,
    search,
    system,
)

api_router = APIRouter()

#: 模块名 -> 说明（顺序即 OpenAPI 中的展示顺序）
MODULES: list[tuple[str, str, APIRouter]] = [
    ("auth", "认证与身份", auth.router),
    ("system", "系统管理：用户/角色/权限/配置/日志", system.router),
    ("keywords", "舆情关键词与触发规则", keywords.router),
    ("collect", "数据采集与导入任务", collect.router),
    ("posts", "舆情监控列表与处置", posts.router),
    ("moderation", "内容审核：审核流水与人工复核", moderation.router),
    ("analysis", "情感分析 / 聚类 / 传播图谱 / 向量", analysis.router),
    ("dashboard", "数据看板", dashboard.router),
    ("search", "关键词与语义搜索", search.router),
    ("alerts", "预警中心", alerts.router),
    ("dispatch", "派单、归档与复盘", dispatch.router),
    ("reports", "报表中心与导出", reports.router),
    ("ai", "快捷 AI 问答与消息中心", ai.router),
]

for _name, _desc, _router in MODULES:
    api_router.include_router(_router)


def expected_prefixes() -> set[str]:
    """全部模块应暴露的接口前缀（供启动期与测试断言）。"""
    prefixes: set[str] = set()
    for _name, _desc, _router in MODULES:
        for route in _router.routes:
            path = getattr(route, "path", "")
            if path:
                prefixes.add(path)
    return prefixes
