"""路由挂载回归：任何模块漏挂都必须被测出来。

历史问题：`app/api/v1/router.py` 用 `importlib` 按名字动态挂载，模块改名或
循环导入时只打 warning 就 `continue`，接口静默 404。改为显式注册后，
这里再加一条「全部子路由都出现在 app.routes」的断言，防止有人再次改回动态方式。
"""

from __future__ import annotations

from app.api.v1.router import MODULES, api_router
from app.main import app


def test_router_modules_are_explicit() -> None:
    expected = ["auth", "system", "keywords", "collect", "posts", "moderation",
                "analysis", "dashboard", "search", "alerts", "dispatch", "reports", "ai"]
    assert [name for name, _desc, _router in MODULES] == expected


def test_every_sub_route_is_mounted() -> None:
    mounted = {getattr(route, "path", "") for route in app.routes}
    missing = [
        getattr(route, "path", "")
        for route in api_router.routes
        if getattr(route, "path", "") not in mounted
    ]
    assert not missing, f"以下接口未挂载到 app：{missing}"
