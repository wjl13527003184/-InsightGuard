"""采集适配器注册入口（FR-006 v1.6）。

在应用启动时调用 register_all()，把已实现的真实适配器注册进
collect_service._ADAPTERS；之后可通过
POST /api/v1/collect/adapters/{code}/run 触发抓取。
"""

from __future__ import annotations


def register_all() -> list[str]:
    """注册全部真实适配器，返回注册码列表。幂等（重复注册覆盖）。"""
    from app.services import collect_service
    from app.services.adapters.baidu_news import BaiduNewsAdapter
    from app.services.adapters.bilibili import BilibiliAdapter
    from app.services.adapters.tieba import TiebaAdapter
    from app.services.adapters.wechat import WeChatAdapter
    from app.services.adapters.weibo import WeiboAdapter
    from app.services.adapters.zhihu import ZhihuAdapter

    registered: list[str] = []
    for adapter in (
        BilibiliAdapter(),
        TiebaAdapter(),
        BaiduNewsAdapter(),
        WeiboAdapter(),
        WeChatAdapter(),
        ZhihuAdapter(),
    ):
        collect_service.register_adapter(adapter)
        registered.append(adapter.code)
    return registered
