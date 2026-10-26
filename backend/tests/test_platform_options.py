"""来源平台口径的单元测试（不依赖数据库）。

v1.26：「来源平台」筛选项改为**数据驱动**——只列库里真实有数据的平台
（`dashboard_service.filterable_platforms`），不再维护「哪些平台可采集」的白名单。
这里锁住一件容易回归的事：造数不得产出检索链路拿不到的平台（校园墙、
官方渠道），否则下拉里会出现一个只能靠造数维持的标签，正是本次要修的问题。
"""

from __future__ import annotations

from app.services.collect_service import PLATFORM_CYCLE


def test_generate_cycle_excludes_platforms_without_collector():
    # campus_wall（校园墙）只能人工导入、official（官方渠道）无任何入口
    assert "campus_wall" not in PLATFORM_CYCLE
    assert "official" not in PLATFORM_CYCLE


def test_generate_cycle_has_no_duplicates():
    assert PLATFORM_CYCLE, "造数平台轮转表不能为空"
    assert len(PLATFORM_CYCLE) == len(set(PLATFORM_CYCLE))


def test_import_falls_back_to_import_code():
    """未登记的平台值统一归入 `import`，保证字典裁剪不会让导入数据出现野编码。"""
    from app.services.ingest_parser import normalize_platform

    # platform_map 是「编码 → 中文名」（与 `_load_platform_map` 同向）
    platform_map = {"weibo": "微博", "campus_wall": "校园墙"}
    assert normalize_platform("微博", platform_map) == "weibo"
    assert normalize_platform("weibo", platform_map) == "weibo"
    assert normalize_platform("某不知名论坛", platform_map) == "import"
