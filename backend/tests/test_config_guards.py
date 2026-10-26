"""口径一致性与配置自检测试。

对应 AGENTS.md 硬性约束 #2（统计口径唯一）、#3（预警区间）与 #6（密钥不得明文兜底），
以及规约附录 12.3。
"""

from __future__ import annotations

import pytest

from app.core import config
from app.core import constants as C

# ---------------------------------------------------------------- 附录 12.3 口径一致性


def test_dev_placeholder_secret_is_long_enough_for_hmac():
    """占位密钥长度需 >= 32 字节，否则 PyJWT 会持续抛 InsecureKeyLengthWarning。"""
    assert len(config.DEV_SECRET_KEY_PLACEHOLDER.encode("utf-8")) >= 32


def test_negative_level_bands_match_spec_12_3():
    """负面等级分界固定为 0 / 50 / 90（对应 0–49、50–89、90–100）。"""
    assert C.NEGATIVE_LEVEL_MIN_MINOR == 0
    assert C.NEGATIVE_LEVEL_MIN_COMPLAINT == 50
    assert C.NEGATIVE_LEVEL_MIN_CRISIS == 90


def test_alert_tiers_are_monotonic_and_cover_100():
    """AGENTS.md 硬性约束 #3：档位递增、最高档必须覆盖 100。"""
    assert C.ALERT_TIER_LOW_MIN < C.ALERT_TIER_MID_MIN < C.ALERT_TIER_HIGH_MIN
    assert C.ALERT_TIER_HIGH_MIN <= 100


def test_effective_conditions_covers_valid_data_scope():
    """口径函数必须返回「未软删除 ∧ 非误报 ∧ 未被审核冻结」，带时间窗再叠加左闭右开两条。

    v1.27 起有效数据多了「非冻结」一条（block = 对外等同拦截，见 stats 模块说明）。
    """
    from datetime import datetime

    from app.services import stats

    base = stats.effective_conditions()
    assert len(base) == 3

    windowed = stats.effective_conditions(datetime(2026, 1, 1), datetime(2026, 1, 2))
    assert len(windowed) == 5

    wide = stats.effective_conditions(include_false_positive=True)
    assert len(wide) == 2

    everything = stats.effective_conditions(include_false_positive=True, include_blocked=True)
    assert len(everything) == 1


def test_post_service_reexports_same_condition_builders():
    """回归护栏：口径实现只有一份，post_service 的导出必须是同一函数对象。"""
    from app.services import post_service, stats

    assert post_service.effective_conditions is stats.effective_conditions
    assert post_service.valid_conditions is stats.valid_conditions


def test_negative_level_and_alert_tier_share_one_boundary_set():
    """回归护栏：负面等级与预警档必须共用同一组分界。

    历史缺陷是 `dashboard_service` 用 70（中档预警分界）当作「高风险」判据，
    与 `scoring` 的 90 分界不一致，导致同一风险分在列表与看板得到不同等级。
    """
    assert C.NEGATIVE_LEVEL_MIN_COMPLAINT == C.ALERT_TIER_LOW_MIN
    assert C.NEGATIVE_LEVEL_MIN_CRISIS == C.ALERT_TIER_HIGH_MIN


# ---------------------------------------------------------------- 启动期配置自检


def _stub_settings(monkeypatch, **overrides):
    defaults = {
        "APP_ENV": "production",
        "SECRET_KEY": "x" * 48,
        # 强配置占位：用足够长且非字典词的取值，避免被敏感信息扫描器误判
        "DB_PASSWORD": "unit-test-strong-value-0001",
        "DEMO_SEED_PASSWORD": "unit-test-strong-value-0001",
    }
    defaults.update(overrides)
    for key, value in defaults.items():
        monkeypatch.setattr(config.settings, key, value, raising=False)


def test_placeholder_secret_is_rejected_in_production(monkeypatch):
    """AGENTS.md 硬性约束 #6：非 dev 环境沿用占位密钥必须拒绝启动。"""
    _stub_settings(monkeypatch, APP_ENV="production", SECRET_KEY=config.DEV_SECRET_KEY_PLACEHOLDER)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        config.validate_runtime_config()


def test_weak_db_password_is_rejected_in_production(monkeypatch):
    _stub_settings(monkeypatch, APP_ENV="production", DB_PASSWORD="123456")
    with pytest.raises(RuntimeError, match="DB_PASSWORD"):
        config.validate_runtime_config()


def test_short_secret_is_rejected_in_production(monkeypatch):
    # 取值刻意保持 8 位以内：既是「过短」用例，也避免被敏感信息扫描器按 key 名误判
    _stub_settings(monkeypatch, APP_ENV="production", SECRET_KEY="short")
    with pytest.raises(RuntimeError, match="32"):
        config.validate_runtime_config()


def test_dev_environment_only_warns(monkeypatch):
    """dev 环境保留一键启动能力：占位密钥只告警，不阻断。"""
    _stub_settings(monkeypatch, APP_ENV="dev", SECRET_KEY=config.DEV_SECRET_KEY_PLACEHOLDER)
    config.validate_runtime_config()


def test_strong_configuration_passes_in_production(monkeypatch):
    _stub_settings(monkeypatch, APP_ENV="production")
    config.validate_runtime_config()
