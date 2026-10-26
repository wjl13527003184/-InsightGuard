"""来源平台可达性口径的单元测试（不依赖数据库）。

v1.24/v1.25：「来源平台」筛选只保留可能有数据的平台，因此可达集合必须覆盖
所有采集适配器与百度结果归一映射——漏一个就会出现「明明采到了却筛不到」；
反之把校园墙这类永远采不到的平台漏进下拉，就是本次要修的问题。
"""

from __future__ import annotations

from app.core.constants import SEARCH_REACHABLE_PLATFORMS


def test_reachable_platforms_cover_url_platform_map():
    from app.services.adapters.baidu_news import URL_PLATFORM_MAP

    produced = {code for _domain, code in URL_PLATFORM_MAP} | {"baidu_news"}
    missing = produced - SEARCH_REACHABLE_PLATFORMS
    assert not missing, f"百度结果归一产出的平台未纳入可达集合：{sorted(missing)}"


def test_reachable_platforms_cover_adapter_platform_codes():
    from app.services import collect_service
    from app.services.adapters import register_all

    register_all()
    # 适配器编码与落库的 platform_code 不一定同名（微信适配器是 wechat_mp、
    # 落库平台是 weixin），此处按实际映射折算后再比对。
    adapter_platform = {"wechat_mp": "weixin"}
    produced = {
        adapter_platform.get(adapter.code, adapter.code)
        for adapter in collect_service._ADAPTERS.values()
    }
    missing = produced - SEARCH_REACHABLE_PLATFORMS
    assert not missing, f"适配器产出的平台未纳入可达集合：{sorted(missing)}"


def test_unreachable_platforms_are_excluded():
    # 校园墙（无采集入口，只能人工导入）与官方渠道（无任何适配器/归一映射）
    assert "campus_wall" not in SEARCH_REACHABLE_PLATFORMS
    assert "official" not in SEARCH_REACHABLE_PLATFORMS


def test_generate_platform_cycle_uses_reachable_platforms():
    from app.services.collect_service import PLATFORM_CYCLE

    assert set(PLATFORM_CYCLE) <= SEARCH_REACHABLE_PLATFORMS, (
        "造数会产出检索不可达的平台，导致筛选下拉出现永久为空的选项"
    )
    assert len(PLATFORM_CYCLE) == len(set(PLATFORM_CYCLE))
