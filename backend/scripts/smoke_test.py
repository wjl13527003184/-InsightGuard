"""端到端冒烟验证：真实启动服务并依次调用关键接口（T-20）。

用法：`python scripts/smoke_test.py`（需已完成 init_db.py 且 MySQL 可用）
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import httpx
from _bootstrap import bootstrap

BACKEND_DIR = bootstrap()

BASE = "http://127.0.0.1:8000"
API = f"{BASE}/api/v1"

STEPS: list[tuple[str, str, str]] = [
    ("GET", "/health", "健康检查"),
    ("GET", "/api/v1/auth/me", "当前用户与菜单树"),
    ("GET", "/api/v1/dashboard/overview?days=7", "看板总览"),
    ("GET", "/api/v1/dashboard/trend?days=7", "趋势折线"),
    ("GET", "/api/v1/posts?pageSize=5&sort=risk_desc", "舆情列表"),
    ("GET", "/api/v1/posts/filter-options", "筛选元数据"),
    ("GET", "/api/v1/keywords/matcher/status", "匹配引擎状态"),
    ("GET", "/api/v1/keywords/stats?days=7", "关键词命中统计"),
    ("GET", "/api/v1/alerts/rules", "分级预警规则"),
    ("GET", "/api/v1/alerts/overview?days=7", "预警概览"),
    ("GET", "/api/v1/analysis/status", "分析链路状态"),
    ("GET", "/api/v1/analysis/overview?days=7", "分析总览"),
    ("GET", "/api/v1/analysis/embedding/status", "向量化状态"),
    ("GET", "/api/v1/clusters?days=30", "话题簇列表"),
    ("GET", "/api/v1/search?q=%E9%A3%9F%E5%A0%82%20%E9%9A%BE%E5%90%83&mode=keyword", "关键词检索"),
    ("GET", "/api/v1/search?q=%E9%A3%9F%E5%A0%82%E5%8D%AB%E7%94%9F&mode=semantic", "语义检索"),
    ("GET", "/api/v1/search/index-stats", "索引覆盖"),
    ("GET", "/api/v1/reports/types", "报表类型"),
    ("GET", "/api/v1/system/status", "系统状态"),
    ("GET", "/api/v1/system/logs?pageSize=3", "操作日志"),
    ("GET", "/api/v1/ai/templates", "AI 提问模板"),
    ("GET", "/api/v1/messages/unread-count", "未读消息数"),
]


def wait_ready(client: httpx.Client, timeout: float = 45.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            response = client.get(f"{BASE}/health", timeout=3)
            if response.status_code == 200 and response.json().get("code") == 0:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


def main() -> int:
    log_path = BACKEND_DIR / "_server_smoke.log"
    log_file = open(log_path, "w", encoding="utf-8")  # noqa: SIM115 - 进程生命周期内持有
    # v1.20：脚本无法识别图形验证码，故仅在「由本脚本自启的临时服务」上关闭验证码；
    # 日常运行的服务保持默认开启，生产安全口径不受影响。
    env = dict(os.environ)
    env.setdefault("CAPTCHA_ENABLED", "false")
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(BACKEND_DIR),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        env=env,
    )
    failures: list[str] = []
    try:
        with httpx.Client(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
            if not wait_ready(client):
                print("[FAIL] 服务未能在 45 秒内就绪，请检查数据库与端口占用")
                return 1
            print("[OK]   服务已就绪:", BASE)

            login = client.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"})
            login_body = login.json()
            if login_body.get("code") != 0:
                print(f"[FAIL] 登录失败 HTTP {login.status_code} {login_body.get('message')}")
                print("       若连到的是已在运行且启用验证码的服务，请临时设置 CAPTCHA_ENABLED=false 后重跑；")
                print("       由本脚本自启的临时服务默认关闭验证码。")
                failures.append(f"登录 -> {login_body.get('message')}")
                return 1
            token = login_body["data"]["accessToken"]
            headers = {"Authorization": f"Bearer {token}"}

            for method, url, label in STEPS:
                started = time.perf_counter()
                try:
                    response = client.request(method, BASE + url, headers=headers)
                    cost = (time.perf_counter() - started) * 1000
                    body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
                    hint = ""
                    if isinstance(body.get("data"), dict) and "total" in body["data"]:
                        hint = f" total={body['data']['total']}"
                    if response.status_code == 200 and body.get("code") == 0:
                        print(f"[OK]   {label:<20} {cost:8.1f}ms {url}{hint}")
                    else:
                        failures.append(f"{label} -> HTTP {response.status_code} {body.get('message')}")
                        print(f"[FAIL] {label:<20} {cost:8.1f}ms HTTP {response.status_code} {body.get('message')}")
                except Exception as exc:  # noqa: BLE001
                    cost = (time.perf_counter() - started) * 1000
                    failures.append(f"{label} -> {exc}")
                    print(f"[FAIL] {label:<20} {cost:8.1f}ms {exc}")

            # 前端构建产物托管
            try:
                page = client.get(f"{BASE}/index.html")
                if page.status_code == 200 and "舆情分析后台平台" in page.text:
                    print(f"[OK]   前端静态资源托管     /index.html length={len(page.text)}")
                else:
                    failures.append("前端静态资源未正确托管")
                    print(f"[FAIL] 前端静态资源托管     HTTP {page.status_code}")
            except Exception as exc:  # noqa: BLE001
                failures.append(f"前端静态资源 -> {exc}")
                print(f"[FAIL] 前端静态资源托管     {exc}")

            # 数据统计
            posts = client.get(f"{API}/posts", headers=headers, params={"pageSize": 1}).json()["data"]
            alerts = client.get(f"{API}/alerts", headers=headers, params={"pageSize": 1}).json()["data"]
            reports = client.get(f"{API}/reports", headers=headers, params={"pageSize": 1}).json()["data"]
            print(
                f"\n数据概览：舆情 {posts['total']} 条 / 预警 {alerts['total']} 条 / 报表任务 {reports['total']} 个"
            )
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover
            process.kill()
        log_file.close()

    slow = [line for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if "语义" in line or "embedding" in line.lower()]
    if slow:
        print("\n服务端与语义模型相关的日志：")
        for line in slow[-6:]:
            print("  ", line[:220])

    if failures:
        print(f"\n[FAIL] 冒烟验证未通过，共 {len(failures)} 项失败：")
        for item in failures:
            print("  -", item)
        return 1
    print(f"\n[OK] 冒烟验证全部通过（{len(STEPS) + 1} 项）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
