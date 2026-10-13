"""pytest 公共夹具（NFR-017）。"""

from __future__ import annotations

import sys
from pathlib import Path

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
