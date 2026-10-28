"""权限码缓存：每请求少一次三表 join，且变更后能立即生效。

背景：`_load_permission_codes` 原先每个请求都查「用户 + 角色 + 权限」，
超级管理员还要把整张权限表捞出来（`CurrentUser.has()` 本来就短路，
这次查询纯属浪费）。
"""

from __future__ import annotations

from app.core import deps


class _Result:
    def __init__(self, rows: list[str]) -> None:
        self._rows = rows

    def scalars(self) -> _Result:
        return self

    def all(self) -> list[str]:
        return list(self._rows)


class _FakeDb:
    """只统计 `execute` 次数，用来断言"命中缓存时没有查库"。"""

    def __init__(self, rows: list[str]) -> None:
        self._rows = rows
        self.calls = 0

    def execute(self, _stmt) -> _Result:
        self.calls += 1
        return _Result(self._rows)


def test_permission_codes_are_cached() -> None:
    deps.invalidate_permission_cache()
    db = _FakeDb(["monitor:list", "dashboard:view"])

    first = deps._load_permission_codes(db, 42, ["analyst"])
    second = deps._load_permission_codes(db, 42, ["analyst"])

    assert first == second == {"monitor:list", "dashboard:view"}
    assert db.calls == 1, "第二次命中缓存，不应再查库"


def test_invalidate_forces_reload() -> None:
    deps.invalidate_permission_cache()
    db = _FakeDb(["monitor:list"])

    deps._load_permission_codes(db, 43, ["analyst"])
    deps.invalidate_permission_cache(43)
    deps._load_permission_codes(db, 43, ["analyst"])

    assert db.calls == 2


def test_super_admin_shares_one_cache_entry() -> None:
    """超管仍返回全量权限码（`/auth/me` 契约），但所有超管共用一份缓存。"""
    deps.invalidate_permission_cache()
    db = _FakeDb(["system:user", "monitor:list"])

    first = deps._load_permission_codes(db, 1, ["super_admin"])
    second = deps._load_permission_codes(db, 2, ["super_admin"])

    assert first == second == {"system:user", "monitor:list"}
    assert db.calls == 1, "第二个超管应命中同一份全量权限缓存"
    assert deps.CurrentUser(
        id=1, username="admin", nickname="admin", dept=None,
        roles=["super_admin"], permissions=first,
    ).has("任意权限码")
