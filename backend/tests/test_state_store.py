"""共享状态存储：验证码与频率限制的底座（RISK-001）。

改造前这些状态直接放在 `captcha_service` 的模块字典里，多 worker 部署时
「A 进程发的验证码 B 进程校验必然失败」。抽出接口后：
- 默认仍是进程内实现（行为不变，零依赖）；
- 配置 `REDIS_URL` 即切换后端（Redis 未安装/连不上会降级并告警）。
"""

from __future__ import annotations

import time

import pytest

from app.core import state


@pytest.fixture(autouse=True)
def _fresh_store(monkeypatch):
    monkeypatch.setattr(state.settings, "REDIS_URL", "")
    state.reset_store()
    yield
    state.reset_store()


def test_memory_get_set_pop() -> None:
    store = state.get_store()

    store.set("k1", "v1", 30)
    assert store.get("k1") == "v1"
    assert store.ttl("k1") > 0

    assert store.pop("k1") == "v1"
    assert store.get("k1") is None, "pop 之后必须取不到（一次性语义）"
    assert store.pop("k1") is None


def test_memory_expiry() -> None:
    store = state.get_store()

    store.set("k2", "v2", 0.05)
    time.sleep(0.12)

    assert store.get("k2") is None
    assert store.ttl("k2") == -1


def test_memory_window_limit() -> None:
    store = state.get_store()

    for index in range(3):
        allowed, count = store.window_hit("ip:1.2.3.4", limit=3, window_seconds=60)
        assert allowed, f"第 {index + 1} 次应放行"
        assert count == index + 1

    allowed, count = store.window_hit("ip:1.2.3.4", limit=3, window_seconds=60)
    assert not allowed, "超过上限必须拦截"
    assert count == 3

    # 另一个 key 互不影响
    allowed, _ = store.window_hit("ip:5.6.7.8", limit=3, window_seconds=60)
    assert allowed


def test_memory_window_slides() -> None:
    store = state.get_store()

    store.window_hit("acct:a", limit=1, window_seconds=0.05)
    allowed, _ = store.window_hit("acct:a", limit=1, window_seconds=0.05)
    assert not allowed

    time.sleep(0.12)
    allowed, _ = store.window_hit("acct:a", limit=1, window_seconds=0.05)
    assert allowed, "窗口滑过后应重新放行"


def test_count_prefix_counts_only_alive_keys() -> None:
    store = state.get_store()

    store.set("captcha:a", "x", 30)
    store.set("captcha:b", "y", 30)
    store.set("other:c", "z", 30)
    store.set("captcha:gone", "w", 0.02)
    time.sleep(0.08)

    assert store.count_prefix("captcha:") == 2


def test_default_backend_is_memory() -> None:
    assert state.backend_name() == "memory"
    assert state.backend_name() == "memory", "单例应被复用，不应每次重建"


def test_reset_store_rebuilds(monkeypatch) -> None:
    first = state.get_store()
    first.set("k3", "v3", 30)

    state.reset_store()

    second = state.get_store()
    assert second is not first
    assert second.get("k3") is None, "重建后不应看到旧实例的数据"
