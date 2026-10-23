"""pytest 公共夹具（NFR-017）。"""

from __future__ import annotations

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

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.main import app  # noqa: E402

# 与 scripts/init_db.py 共用同一处配置定义，避免口令在源码中多处重复
DEFAULT_PASSWORD = settings.DEMO_SEED_PASSWORD

# 用例直接跑在 app 配置的库上（未启用独立测试库），会真实写入报表任务与报表文件。
# 这里显式提示，避免把「跑一遍测试」误当成零副作用操作（见审计报告 TEST-001）。
if "test" not in (settings.DB_NAME or "").lower():  # pragma: no cover - 仅提示，不参与断言
    print(
        f"[pytest] 注意：当前连接业务库 {settings.DB_NAME!r}，用例会写入真实数据"
        "（报表任务、报表文件、舆情记录等）"
    )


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
def client() -> TestClient:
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
