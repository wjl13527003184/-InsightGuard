"""pytest 公共夹具（NFR-017）。

**测试库隔离**（v1.33）：用例只跑在独立测试库上，绝不写入业务库。

此前 `conftest` 直接复用业务库，跑一次测试就在演示库里写入报表任务/报表文件/舆情，
既让断言依赖历史数据，也使测试无法进 CI（审计报告 TEST-001）。

隔离方式：
1. 在导入 `app.main` **之前**把 `settings.DB_NAME` 切到 `<业务库名>_test`
   （可用环境变量 `TEST_DB_NAME` 覆盖）；`app.db.session` 的引擎因此建在测试库上。
2. 会话开始时复用 `scripts/init_db.py` 的初始化逻辑建库、建表、写种子——
   测试库的权限树/角色/关键词与真实种子同源，不会漂移。
3. 任何情况下只允许操作「库名含 test 且不等于业务库」的数据库，否则直接中止。
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:  # Windows 控制台编码兜底
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
except (AttributeError, ValueError):  # pragma: no cover
    pass

from app.core.config import settings  # noqa: E402  仅读配置，不创建引擎

#: 业务库名（.env 中的 DB_NAME），仅用于校验，测试全程不会连接它
BUSINESS_DB_NAME = (settings.DB_NAME or "").strip()
#: 测试库名：默认在业务库名后加 `_test`，可用环境变量覆盖
TEST_DB_NAME = (os.getenv("TEST_DB_NAME") or f"{BUSINESS_DB_NAME}_test").strip()

if "test" not in TEST_DB_NAME.lower() or TEST_DB_NAME == BUSINESS_DB_NAME:
    raise RuntimeError(
        f"测试库名不安全（TEST_DB_NAME={TEST_DB_NAME!r}）：必须含 'test' 且不同于业务库 "
        f"{BUSINESS_DB_NAME!r}。用例会在该库上 drop/create 全部表。"
    )

# 必须在导入 app.main 之前切换：导入时才会用 settings.database_url 创建引擎
settings.DB_NAME = TEST_DB_NAME

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402  引擎此时指向测试库

# 与 scripts/init_db.py 共用同一处配置定义，避免口令在源码中多处重复
DEFAULT_PASSWORD = settings.DEMO_SEED_PASSWORD


@pytest.fixture(scope="session", autouse=True)
def _prepare_test_database() -> Any:
    """建库 + 建表 + 写种子（仅测试库）；复用生产初始化脚本，避免种子漂移。"""
    scripts_dir = BACKEND_DIR / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))

    import init_db  # noqa: PLC0415 - 必须在 settings.DB_NAME 切换之后导入

    print(f"[pytest] 使用独立测试库 {settings.DB_NAME!r}（业务库 {BUSINESS_DB_NAME!r} 不受影响）")
    init_db.init_schema_and_seed(drop=True)
    yield


@pytest.fixture(scope="session", autouse=True)
def _captcha_disabled() -> Any:
    """自动化用例默认关闭图形验证码。

    PNG 里的答案无法被用例可靠读取（也不应为此开后门接口），因此登录类用例统一豁免；
    验证码本身的行为由 `tests/test_captcha.py` 用 fixture 显式开启后覆盖。
    """
    previous = settings.CAPTCHA_ENABLED
    settings.CAPTCHA_ENABLED = False
    yield
    settings.CAPTCHA_ENABLED = previous


@pytest.fixture(scope="session")
def client(_prepare_test_database: Any) -> TestClient:
    return TestClient(app)


def _login(client: TestClient, username: str) -> str:
    response = client.post(
        "/api/v1/auth/login", json={"username": username, "password": DEFAULT_PASSWORD}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["code"] == 0, payload
    return payload["data"]["accessToken"]


@pytest.fixture(scope="session")
def admin_token(client: TestClient) -> str:
    return _login(client, "admin")


@pytest.fixture(scope="session")
def analyst_token(client: TestClient) -> str:
    return _login(client, "analyst")


@pytest.fixture(scope="session")
def operator_token(client: TestClient) -> str:
    return _login(client, "operator")


@pytest.fixture(scope="session")
def viewer_token(client: TestClient) -> str:
    return _login(client, "viewer")


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


#: 异步任务轮询的默认截止时间（秒）。CPU 密集任务在线程池排队时需要更宽的窗口，
#: 固定次数轮询在慢机上极易误判为「未达终态」（ERR-003）。
TASK_TIMEOUT_SECONDS = 90.0


def wait_for_task(
    client: TestClient,
    url: str,
    headers: dict[str, str],
    timeout: float = TASK_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """轮询异步任务直到进入终态；超时返回最后一次快照，由调用方断言。

    采用「截止时间 + 指数退避」而非固定次数，避免长任务占满线程池时轮询窗口被耗尽。
    """
    deadline = time.monotonic() + timeout
    interval = 0.5
    task: dict[str, Any] = {}
    while True:
        response = client.get(url, headers=headers)
        assert response.status_code == 200, response.text
        task = response.json()["data"]
        if task.get("status") in {"success", "failed"}:
            return task
        if time.monotonic() >= deadline:
            return task
        time.sleep(interval)
        interval = min(interval * 1.5, 3.0)
