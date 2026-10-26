"""采集适配器排期与到期判定的单元测试（不依赖数据库）。

对应 v1.24「串行排期」：槽位必须落在固定分钟上且互不重叠，到期判定由
「距上次运行 ≥ 间隔」改为「本槽位还没跑过」，避免巡检延迟造成逐轮漂移。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.services import collect_service
from app.services.adapters.schedule import ADAPTER_SCHEDULE


@dataclass
class _Row:
    """最小化的适配器行替身：只提供到期判定用到的字段。"""

    code: str = "weibo"
    cron_expr: str | None = "10 * * * *"
    is_enabled: int = 1
    last_run_at: datetime | None = None
    last_status: str = "success"


def _due(monkeypatch, row: _Row, at: str) -> bool:
    monkeypatch.setattr(collect_service, "now", lambda: datetime.fromisoformat(at))
    monkeypatch.setitem(collect_service._ADAPTERS, row.code, object())
    return collect_service._adapter_is_due(row)


# ---------------------------------------------------------------- 表达式解析


def test_cron_plan_parses_hourly_slot():
    assert collect_service._cron_plan("10 * * * *") == (60, 10)


def test_cron_plan_parses_every_n_minutes_as_aligned():
    # `*/30` 对齐整点/半点（相位 0），而不是「距上次运行 30 分钟」
    assert collect_service._cron_plan("*/30 * * * *") == (30, 0)


def test_cron_plan_parses_ranged_step():
    assert collect_service._cron_plan("10-59/30 * * * *") == (30, 10)
    assert collect_service._cron_plan("0/30 * * * *") == (30, 0)


def test_cron_plan_falls_back_when_interval_not_dividing_hour():
    # 45 分钟无法整除 60，槽位会出现 45 + 15 的错位，退化为间隔口径
    assert collect_service._cron_plan("*/45 * * * *") == (45, None)


def test_cron_plan_falls_back_on_empty_or_unknown():
    assert collect_service._cron_plan("") == (60, None)
    assert collect_service._cron_plan(None) == (60, None)
    assert collect_service._cron_plan("* * * * *") == (60, None)


# ---------------------------------------------------------------- 槽位判定


def test_due_on_own_slot_even_after_late_run(monkeypatch):
    # 上一轮因巡检延迟落在 10:12，11:10 的槽位仍要跑（不漂移到 11:15）
    row = _Row(last_run_at=datetime(2026, 10, 26, 10, 12))
    assert _due(monkeypatch, row, "2026-10-26T11:10:00") is True


def test_not_due_before_slot(monkeypatch):
    row = _Row(last_run_at=datetime(2026, 10, 26, 10, 12))
    assert _due(monkeypatch, row, "2026-10-26T11:05:00") is False


def test_not_due_twice_in_same_slot(monkeypatch):
    row = _Row(last_run_at=datetime(2026, 10, 26, 11, 12))
    assert _due(monkeypatch, row, "2026-10-26T11:15:00") is False


def test_due_when_slot_was_missed(monkeypatch):
    # 巡检错过 11:10，11:35 仍应补跑该槽位
    row = _Row(last_run_at=datetime(2026, 10, 26, 10, 12))
    assert _due(monkeypatch, row, "2026-10-26T11:35:00") is True


def test_every_n_minutes_stays_interval_based(monkeypatch):
    row = _Row(cron_expr="*/45 * * * *", last_run_at=datetime(2026, 10, 26, 10, 0))
    assert _due(monkeypatch, row, "2026-10-26T10:44:00") is False
    assert _due(monkeypatch, row, "2026-10-26T10:45:00") is True


def test_first_run_is_immediate(monkeypatch):
    row = _Row(last_run_at=None)
    assert _due(monkeypatch, row, "2026-10-26T11:03:00") is True


def test_disabled_or_unregistered_adapter_never_due(monkeypatch):
    disabled = _Row(is_enabled=0, last_run_at=None)
    assert _due(monkeypatch, disabled, "2026-10-26T11:10:00") is False

    unregistered = _Row(code="xhs_adapter", last_run_at=None)
    monkeypatch.setattr(collect_service, "now", lambda: datetime(2026, 10, 26, 11, 10))
    collect_service._ADAPTERS.pop("xhs_adapter", None)
    assert collect_service._adapter_is_due(unregistered) is False


def test_running_adapter_blocks_rerun_until_timeout(monkeypatch):
    fresh = _Row(last_status="running", last_run_at=datetime(2026, 10, 26, 11, 9))
    assert _due(monkeypatch, fresh, "2026-10-26T11:10:00") is False

    stale = _Row(
        last_status="running",
        last_run_at=datetime(2026, 10, 26, 9, 0),
    )
    assert _due(monkeypatch, stale, "2026-10-26T11:10:00") is True


# ---------------------------------------------------------------- 排期表自身约束


def test_schedule_slots_align_with_patrol_and_do_not_overlap():
    """相位必须是巡检间隔的整数倍，且同一小时内各平台槽位互不重叠。"""
    phases: list[int] = []
    for code, expr in ADAPTER_SCHEDULE.items():
        interval, phase = collect_service._cron_plan(expr)
        assert phase is not None, f"{code} 的排期无法解析出固定槽位：{expr}"
        assert phase % collect_service.PATROL_MINUTES == 0, f"{code} 的槽位不在巡检点上"
        assert interval * 60 > 0
        phases.extend(range(phase, 60, interval))
    assert len(set(phases)) == len(phases), "存在两个平台落在同一分钟槽位"


def test_schedule_only_covers_registered_adapters():
    """排期表里不应残留已清退的占位编码。"""
    from app.services.adapters import register_all

    assert set(ADAPTER_SCHEDULE) == set(register_all())
