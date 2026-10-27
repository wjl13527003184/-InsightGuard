"""端到端接口测试，覆盖核心验收标准（AC-001 ~ AC-015 抽样）。

前置条件：已执行 `python scripts/init_db.py` 完成建库与种子数据。
运行：`pytest -q`
"""

from __future__ import annotations

import time

import pytest

from tests.conftest import auth, wait_for_task

API = "/api/v1"


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["data"]["database"] is True


def test_login_success_and_me(client, admin_token):
    response = client.get(f"{API}/auth/me", headers=auth(admin_token))
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["username"] == "admin"
    assert "super_admin" in data["roles"]
    assert len(data["menu"]) >= 5
    assert "system:user" in data["permissions"]


def test_login_wrong_password(client):
    response = client.post(f"{API}/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert response.status_code == 401
    assert response.json()["code"] == 40101


def test_refresh_token(client, admin_token):
    login = client.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}).json()
    refresh_token = login["data"]["refreshToken"]
    response = client.post(f"{API}/auth/refresh", json={"refreshToken": refresh_token})
    assert response.status_code == 200
    assert response.json()["data"]["accessToken"]


def test_refresh_returns_rotated_tokens_and_expiry(client, admin_token):
    """v1.31：续期必须同时回新的 refreshToken 与有效期，前端才能做滑动续期。"""
    login = client.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}).json()["data"]
    body = client.post(f"{API}/auth/refresh", json={"refreshToken": login["refreshToken"]}).json()["data"]
    assert body["accessToken"]
    assert body["refreshToken"]
    assert body["expiresIn"] > 0
    assert body["refreshExpiresIn"] >= body["expiresIn"]


def test_refresh_rejects_access_token(client, admin_token):
    """拿访问令牌当刷新令牌用必须被拒，否则等于绕过了「类型」校验。"""
    response = client.post(f"{API}/auth/refresh", json={"refreshToken": admin_token})
    assert response.status_code == 401
    assert response.json()["code"] == 40102


def test_refresh_rejects_garbage(client):
    response = client.post(f"{API}/auth/refresh", json={"refreshToken": "not-a-jwt-token"})
    assert response.status_code == 401


def test_credential_health_list(client, admin_token):
    """v1.31：凭据健康接口只回结论，绝不能把 Cookie 值带出来（NFR-008）。"""
    body = client.get(f"{API}/collect/credentials", headers=auth(admin_token)).json()
    assert body["code"] == 0
    codes = {item["platformCode"] for item in body["data"]}
    assert codes == {"baidu", "weibo", "bilibili"}
    for item in body["data"]:
        assert item["status"] in {"valid", "expired", "risk", "unconfigured", "unknown"}
        assert "BDUSS" not in str(item) and "SUB=" not in str(item)


def test_unauthorized_access(client):
    """AC-006：未携带令牌时拒绝访问。"""
    response = client.get(f"{API}/posts")
    assert response.status_code == 401


def test_viewer_forbidden_on_system(client, viewer_token):
    """AC-006：只读访客访问系统管理返回 403。"""
    response = client.get(f"{API}/system/users", headers=auth(viewer_token))
    assert response.status_code == 403
    assert response.json()["code"] == 40301


def test_viewer_forbidden_on_dispatch(client, viewer_token):
    response = client.post(
        f"{API}/dispatch-orders",
        headers=auth(viewer_token),
        json={"postIds": [1], "dept": "后勤部"},
    )
    assert response.status_code == 403


def test_keyword_flow(client, admin_token):
    headers = auth(admin_token)
    word = f"测试主体{int(time.time())}"
    created = client.post(f"{API}/keywords/subjects", headers=headers, json={"word": word, "ownerDept": "测试部"})
    assert created.status_code == 200, created.text
    subject_id = created.json()["data"]["id"]

    # 重复创建应返回 409
    duplicate = client.post(f"{API}/keywords/subjects", headers=headers, json={"word": word})
    assert duplicate.status_code == 409

    negative = client.post(
        f"{API}/keywords/negative-words", headers=headers, json={"word": f"测试负面{subject_id}", "weight": 1.5}
    )
    assert negative.status_code == 200
    word_id = negative.json()["data"]["id"]

    rule = client.post(
        f"{API}/keywords/rules", headers=headers,
        json={"subjectId": subject_id, "negativeWordId": word_id, "matchWindow": 20},
    )
    assert rule.status_code == 200, rule.text

    # 被规则引用时删除主体词应被拒绝（EDGE-028）
    blocked = client.delete(f"{API}/keywords/subjects/{subject_id}", headers=headers)
    assert blocked.status_code == 409

    rule_id = rule.json()["data"]["id"]
    assert client.delete(f"{API}/keywords/rules/{rule_id}", headers=headers).status_code == 200
    assert client.delete(f"{API}/keywords/negative-words/{word_id}", headers=headers).status_code == 200
    assert client.delete(f"{API}/keywords/subjects/{subject_id}", headers=headers).status_code == 200


def test_import_validation(client, admin_token):
    """EDGE-002：缺少必填列时整体拒绝。"""
    headers = auth(admin_token)
    bad_csv = "标题,作者\n只有标题,匿名\n".encode("utf-8")
    response = client.post(
        f"{API}/posts/import",
        headers=headers,
        files={"file": ("bad.csv", bad_csv, "text/csv")},
        data={"dryRun": "true"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == 40001


def _pick_negative_word(client, headers) -> tuple[int, str]:
    """取一个已启用的负面词；库中没有可用词时新建一个兜底词。"""
    listing = client.get(
        f"{API}/keywords/negative-words", headers=headers, params={"pageSize": 200}
    )
    assert listing.status_code == 200, listing.text
    for item in listing.json()["data"]["items"]:
        word = str(item.get("word") or "")
        if item.get("isEnabled") and len(word) >= 2 and word.isalpha():
            return int(item["id"]), word
    created = client.post(
        f"{API}/keywords/negative-words", headers=headers, json={"word": "差劲", "weight": 1.5}
    )
    assert created.status_code == 200, created.text
    return int(created.json()["data"]["id"]), "差劲"


def test_import_negative_only(client, admin_token):
    """AC-001：正负混合导入时只入库命中「主体词 + 负面词」的记录。

    用例自带主体词与组合规则，不再依赖 `init_db.py` 预置的固定主体词——
    演示库的主题词可被 `seed_baiyun_keywords.py` 切换停用，硬编码「深大」样本
    会随主题切换而失效（ERR-002）。
    """
    headers = auth(admin_token)
    nonce = f"{time.time_ns() % 10**10}"
    subject_word = f"测试主体{nonce}"
    word_id, negative_word = _pick_negative_word(client, headers)

    subject = client.post(
        f"{API}/keywords/subjects", headers=headers, json={"word": subject_word, "ownerDept": "测试部"}
    )
    assert subject.status_code == 200, subject.text
    subject_id = int(subject.json()["data"]["id"])
    rule = client.post(
        f"{API}/keywords/rules",
        headers=headers,
        json={"subjectId": subject_id, "negativeWordId": word_id, "matchWindow": 30},
    )
    assert rule.status_code == 200, rule.text
    rule_id = int(rule.json()["data"]["id"])

    csv_content = (
        "标题,内容,作者,平台,链接,发布时间,点赞,评论,转发\n"
        f"负面反馈{nonce},{subject_word}食堂{negative_word}，希望改善（{nonce}）,匿名同学,校园墙,https://example.com/a{nonce},2026-10-10 09:00:00,120,30,5\n"
        f"正向反馈{nonce},{subject_word}食堂环境很好，价格实惠（{nonce}）,热心同学,校园墙,https://example.com/b{nonce},2026-10-10 10:00:00,50,5,1\n"
        f"否定表达{nonce},{subject_word}食堂并不{negative_word}（{nonce}）,路人,贴吧,https://example.com/c{nonce},2026-10-10 11:00:00,10,1,0\n"
        f"无关主体{nonce},邻校食堂{negative_word}（{nonce}）,旁观者,贴吧,https://example.com/d{nonce},2026-10-10 12:00:00,5,0,0\n"
    ).encode("utf-8")
    try:
        response = client.post(
            f"{API}/posts/import",
            headers=headers,
            files={"file": ("posts.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200, response.text
        task = response.json()["data"]
        assert task["type"] == "import"
        assert task["total"] >= 4

        detail = client.get(f"{API}/collect/tasks/{task['id']}", headers=headers).json()["data"]
        assert detail["status"] in {"success", "partial"}
        # 仅「主体词 + 负面词」同行命中的 1 条应入库；无负面词 / 无主体词 / 否定表达均不入库
        assert detail["success"] >= 1, detail
        assert detail["unmatched"] >= 2, detail

        # EDGE-005：重复导入同一份文件应被内容指纹拦截，不产生重复数据
        second = client.post(
            f"{API}/posts/import",
            headers=headers,
            files={"file": ("posts.csv", csv_content, "text/csv")},
        ).json()["data"]
        assert second["duplicated"] >= 1, second
    finally:
        client.delete(f"{API}/keywords/rules/{rule_id}", headers=headers)
        client.delete(f"{API}/keywords/subjects/{subject_id}", headers=headers)


def test_import_error_detail(client, admin_token):
    """EDGE-004：字段超长 / 非法链接 / 时间格式异常记录行级错误。"""
    headers = auth(admin_token)
    long_title = "深" * 600
    csv_content = (
        "标题,内容,作者,平台,链接,发布时间\n"
        f"{long_title},深大食堂难吃,匿名,校园墙,https://example.com/x,2026-10-10 09:00:00\n"
        "正常标题,深大食堂太贵了,匿名,校园墙,not-a-url,2026-10-10 09:00:00\n"
        "另一条,深大食堂卫生有问题,匿名,校园墙,https://example.com/y,不是时间\n"
    ).encode("utf-8")
    response = client.post(
        f"{API}/posts/import", headers=headers, files={"file": ("errors.csv", csv_content, "text/csv")}
    )
    assert response.status_code == 200
    task_id = response.json()["data"]["id"]
    detail = client.get(f"{API}/collect/tasks/{task_id}", headers=headers).json()["data"]
    assert detail["failed"] == 3
    columns = {item["column"] for item in detail["errorDetail"]}
    assert {"title", "url", "publish_time"}.issubset(columns)


def test_generate_and_list_posts(client, admin_token):
    """AC-002：生成数据后列表可见分析结果。"""
    headers = auth(admin_token)
    response = client.post(
        f"{API}/posts/generate", headers=headers,
        json={"count": 60, "daySpan": 7, "negativeRatio": 0.8, "synchronous": True},
    )
    assert response.status_code == 200, response.text
    task = response.json()["data"]
    assert task["status"] == "success", task
    assert task["success"] >= 10, task
    assert task["alerts"] >= 0, task

    listing = client.get(f"{API}/posts", headers=headers, params={"pageSize": 5, "sort": "risk_desc"})
    assert listing.status_code == 200
    data = listing.json()["data"]
    assert data["total"] > 0
    assert len(data["items"]) <= 5
    first = data["items"][0]
    for field in ("riskScore", "negativeLevel", "emotionLevel", "negativeSummary", "modelVersion"):
        assert field in first


def test_cursor_pagination(client, admin_token):
    headers = auth(admin_token)
    page1 = client.get(f"{API}/posts", headers=headers, params={"pageSize": 5, "sort": "risk_desc", "cursor": ""}).json()["data"]
    if not page1.get("cursor"):
        pytest.skip("数据量不足以触发游标分页")
    page2 = client.get(
        f"{API}/posts", headers=headers, params={"pageSize": 5, "sort": "risk_desc", "cursor": page1["cursor"]}
    ).json()["data"]
    assert page2["items"]
    assert page1["items"][0]["id"] != page2["items"][0]["id"]


def test_post_detail_and_propagation(client, admin_token):
    headers = auth(admin_token)
    post_id = client.get(f"{API}/posts", headers=headers, params={"pageSize": 1}).json()["data"]["items"][0]["id"]
    detail = client.get(f"{API}/posts/{post_id}", headers=headers).json()["data"]
    assert detail["id"] == post_id
    assert "orders" in detail and "alerts" in detail
    if not detail.get("analysisMissing"):
        # 详情抽屉依赖这些字段渲染五维得分与处置建议
        assert "riskDimensions" in detail
        assert "dispatchSuggestion" in detail

    propagation = client.get(f"{API}/posts/{post_id}/propagation", headers=headers)
    assert propagation.status_code == 200
    payload = propagation.json()["data"]
    assert "nodes" in payload and "platformDistribution" in payload


def test_false_positive_flow(client, admin_token):
    """AC-007：标记误报后不计入统计，可撤销。"""
    headers = auth(admin_token)
    post_id = client.get(f"{API}/posts", headers=headers, params={"pageSize": 1}).json()["data"]["items"][0]["id"]

    marked = client.put(f"{API}/posts/{post_id}/false-positive", headers=headers, json={"reason": "自动测试"})
    assert marked.status_code == 200, marked.text

    detail = client.get(f"{API}/posts/{post_id}", headers=headers).json()["data"]
    assert detail["isFalsePositive"] is True

    revoked = client.delete(f"{API}/posts/{post_id}/false-positive", headers=headers)
    assert revoked.status_code == 200
    detail = client.get(f"{API}/posts/{post_id}", headers=headers).json()["data"]
    assert detail["isFalsePositive"] is False


def test_soft_delete_and_restore(client, admin_token):
    headers = auth(admin_token)
    post_id = client.get(f"{API}/posts", headers=headers, params={"pageSize": 1}).json()["data"]["items"][0]["id"]
    assert client.delete(f"{API}/posts/{post_id}", headers=headers).status_code == 200
    assert client.get(f"{API}/posts/{post_id}", headers=headers).status_code == 404

    recycle = client.get(f"{API}/posts/recycle", headers=headers).json()["data"]
    assert any(item["id"] == post_id for item in recycle["items"])
    assert client.post(f"{API}/posts/{post_id}/restore", headers=headers).status_code == 200
    assert client.get(f"{API}/posts/{post_id}", headers=headers).status_code == 200


def test_dispatch_flow(client, admin_token, operator_token):
    """AC-005：派单 -> 接单 -> 回复 -> 归档，时间线与操作日志齐全。"""
    headers = auth(admin_token)
    post_id = client.get(f"{API}/posts", headers=headers, params={"pageSize": 1}).json()["data"]["items"][0]["id"]

    created = client.post(
        f"{API}/dispatch-orders", headers=headers,
        json={"postIds": [post_id], "dept": "后勤部", "priority": "high", "remark": "自动化测试派单"},
    )
    assert created.status_code == 200, created.text
    body = created.json()["data"]
    if not body["orderIds"]:
        # 已存在进行中的工单，退化为通过舆情状态接口流转
        orders = client.get(f"{API}/dispatch-orders", headers=headers, params={"keyword": None}).json()["data"]["items"]
        order_id = next(item["id"] for item in orders if item["postId"] == post_id)
    else:
        order_id = body["orderIds"][0]

    for status in ("accepted", "processing", "replied"):
        response = client.put(
            f"{API}/dispatch-orders/{order_id}/status",
            headers=auth(operator_token),
            json={"status": status, "remark": f"流转至 {status}"},
        )
        assert response.status_code == 200, response.text

    archived = client.post(f"{API}/dispatch-orders/{order_id}/archive", headers=auth(operator_token))
    assert archived.status_code == 200, archived.text

    timeline = client.get(f"{API}/dispatch-orders/{order_id}/timeline", headers=auth(operator_token)).json()["data"]
    actions = [item["action"] for item in timeline]
    assert "create" in actions
    assert any(action.startswith("update:") for action in actions)
    assert "archive" in actions

    logs = client.get(
        f"{API}/system/logs", headers=headers, params={"module": "dispatch", "pageSize": 20}
    ).json()["data"]
    assert logs["total"] >= 1
    assert logs["items"][0]["operatorName"]


def test_alert_rules_validation(client, admin_token):
    """EDGE-009：相邻档位必须连续、仅最高档闭区间，且最高档需覆盖 100 分。"""
    headers = auth(admin_token)
    rules = client.get(f"{API}/alerts/rules", headers=headers).json()["data"]
    assert len(rules) >= 3

    # 中间存在空档 -> 拒绝
    broken = [
        {"level": "low", "minScore": 0, "maxScore": 40, "channels": ["message"]},
        {"level": "mid", "minScore": 50, "maxScore": 90, "channels": ["sms"]},
        {"level": "high", "minScore": 90, "maxScore": 100, "maxInclusive": True, "channels": ["email"]},
    ]
    assert client.put(f"{API}/alerts/rules", headers=headers, json={"items": broken}).status_code == 400

    # 最高档未闭区间 -> 拒绝（100 分将无法触发）
    open_top = [
        {"level": "low", "minScore": 50, "maxScore": 70, "channels": ["message"]},
        {"level": "mid", "minScore": 70, "maxScore": 90, "channels": ["sms"]},
        {"level": "high", "minScore": 90, "maxScore": 100, "maxInclusive": False, "channels": ["email"]},
    ]
    assert client.put(f"{API}/alerts/rules", headers=headers, json={"items": open_top}).status_code == 400

    # 说明书默认口径：50-70 站内信+邮件 / 70-90 短信 / 90-100 电话+短信+邮件（允许 50 分以下不预警）
    spec_rules = [
        {"level": "low", "minScore": 50, "maxScore": 70, "channels": ["message", "email"], "silenceMinutes": 30},
        {"level": "mid", "minScore": 70, "maxScore": 90, "channels": ["sms"], "silenceMinutes": 30},
        {"level": "high", "minScore": 90, "maxScore": 100, "maxInclusive": True,
         "channels": ["phone", "sms", "email"], "silenceMinutes": 30},
    ]
    ok_response = client.put(f"{API}/alerts/rules", headers=headers, json={"items": spec_rules})
    assert ok_response.status_code == 200, ok_response.text
    assert {item["level"] for item in ok_response.json()["data"]} == {"low", "mid", "high"}


def test_alerts_list_and_notifications(client, admin_token):
    headers = auth(admin_token)
    listing = client.get(f"{API}/alerts", headers=headers, params={"pageSize": 10}).json()["data"]
    if not listing["items"]:
        pytest.skip("当前没有预警记录，跳过通知记录校验")
    # 必须挑一条尚未确认的记录：确认接口对重复确认返回 409，
    # 若固定取 items[0]，第二次运行（或单独运行本用例）就会因数据状态而假失败。
    alert = next((item for item in listing["items"] if item.get("status") in {"pending", "acking"}), None)
    if alert is None:
        pytest.skip("当前 10 条预警均已被确认，无可用的确认流程校验样本")
    notifications = client.get(f"{API}/alerts/{alert['id']}/notifications", headers=headers)
    assert notifications.status_code == 200
    channels = {item["channel"] for item in notifications.json()["data"]}
    assert channels.issubset({"message", "email", "sms", "phone"})

    acked = client.put(
        f"{API}/alerts/{alert['id']}/ack", headers=auth(admin_token), json={"status": "acked", "remark": "测试确认"}
    )
    assert acked.status_code == 200


def test_dashboard_endpoints(client, admin_token):
    """AC-004：看板各接口可用且返回结构完整。"""
    headers = auth(admin_token)
    overview = client.get(f"{API}/dashboard/overview", headers=headers, params={"days": 7})
    assert overview.status_code == 200
    data = overview.json()["data"]
    assert {"cards", "emotionIndex", "hotRanking", "recentPosts", "levelDistribution"} <= set(data)

    trend = client.get(f"{API}/dashboard/trend", headers=headers, params={"days": 7}).json()["data"]
    assert len(trend["dates"]) == 7
    assert trend["series"]

    assert client.get(f"{API}/dashboard/emotion-index", headers=headers).status_code == 200
    assert client.get(f"{API}/dashboard/kpi", headers=headers, params={"days": 7}).status_code == 200
    assert client.get(f"{API}/dashboard/platforms", headers=headers).status_code == 200
    assert client.get(f"{API}/dashboard/meta", headers=headers).status_code == 200


def test_avg_risk_score_same_scope_in_dashboard_and_kpi(client, admin_token):
    """AGENTS.md 硬性约束 #2（口径唯一）：同名指标「平均风险分」在看板与 KPI 必须同口径。

    `emotion-index` 默认窗口为今日 [00:00, 次日 00:00)，与 `kpi?days=1` 的窗口完全一致；
    只要两处对「未软删除 ∧ 非误报」的处理出现任何分歧，本断言就会失败。
    """
    headers = auth(admin_token)
    emotion = client.get(f"{API}/dashboard/emotion-index", headers=headers).json()["data"]
    kpi = client.get(f"{API}/dashboard/kpi", headers=headers, params={"days": 1}).json()["data"]
    assert emotion["avgRiskScore"] == pytest.approx(kpi["averageRiskScore"], abs=0.01)


def test_search_keyword_and_semantic(client, admin_token):
    """AC-011：关键词检索与语义检索均可用。"""
    headers = auth(admin_token)
    keyword = client.get(f"{API}/search", headers=headers, params={"q": "食堂 难吃", "mode": "keyword"})
    assert keyword.status_code == 200
    payload = keyword.json()["data"]
    assert payload["mode"] == "keyword"
    assert "terms" in payload

    semantic = client.get(f"{API}/search", headers=headers, params={"q": "食堂卫生问题", "mode": "semantic"})
    assert semantic.status_code == 200
    body = semantic.json()["data"]
    assert body["model"]
    assert body["note"]

    stats = client.get(f"{API}/search/index-stats", headers=headers).json()["data"]
    assert stats["totalPosts"] >= 0


def test_analysis_endpoints(client, analyst_token):
    headers = auth(analyst_token)
    assert client.get(f"{API}/analysis/status", headers=headers).status_code == 200
    summary = client.get(f"{API}/analysis/emotion/summary", headers=headers, params={"days": 7})
    assert summary.status_code == 200
    assert "distribution" in summary.json()["data"]
    assert client.get(f"{API}/analysis/overview", headers=headers, params={"days": 7}).status_code == 200
    assert client.get(f"{API}/analysis/embedding/status", headers=headers).status_code == 200


def test_cluster_task(client, analyst_token):
    """AC-009：聚类异步任务返回 taskId，可轮询到结果或明确的样本不足提示。"""
    headers = auth(analyst_token)
    response = client.post(
        f"{API}/analysis/cluster/run", headers=headers, json={"minSample": 10}
    )
    assert response.status_code == 200, response.text
    task_id = response.json()["data"]["id"]

    task = wait_for_task(client, f"{API}/analysis/tasks/{task_id}", headers)
    status = task["status"]
    assert status in {"success", "failed"}, task
    if status == "failed":
        assert "样本不足" in (task.get("errorMsg") or "")
    else:
        clusters = client.get(f"{API}/clusters", headers=headers, params={"days": 30}).json()["data"]
        assert clusters["items"]


def test_report_generation(client, analyst_token):
    """AC-012：生成 CSV 报表并可下载。"""
    headers = auth(analyst_token)
    created = client.post(
        f"{API}/reports",
        headers=headers,
        json={"type": "weekly", "fileFormat": "csv", "postLimit": 50},
    )
    assert created.status_code == 200, created.text
    task_id = created.json()["data"]["id"]

    task = wait_for_task(client, f"{API}/reports/{task_id}", headers)
    assert task["status"] == "success", task

    download = client.get(f"{API}/reports/{task_id}/download", headers=headers)
    assert download.status_code == 200
    assert len(download.content) > 0


def test_report_pdf_chinese_font(client, admin_token):
    """R-17：PDF 报表生成成功（中文字体已注册）。"""
    headers = auth(admin_token)
    created = client.post(
        f"{API}/reports", headers=headers, json={"type": "daily", "fileFormat": "pdf", "postLimit": 20}
    )
    assert created.status_code == 200
    task_id = created.json()["data"]["id"]
    task = wait_for_task(client, f"{API}/reports/{task_id}", headers)
    assert task.get("status") == "success", task
    assert task.get("fileSize", 0) > 0


def test_ai_ask_fallback(client, admin_token):
    """AC-015：LLM 不可用时返回规则化统计摘要而非报错。"""
    headers = auth(admin_token)
    response = client.post(f"{API}/ai/ask", headers=headers, json={"template": "daily"})
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["answer"]
    # 规则侧为 rule / rule-fallback；LLM 成功时记录真实模型名（如 deepseek-flash）
    assert data["modelVersion"] not in {"", "llm"}


def test_configs_secret_masked(client, admin_token):
    """AC-013：密钥类配置在接口返回中掩码。"""
    headers = auth(admin_token)
    updated = client.put(
        f"{API}/system/configs", headers=headers,
        json={"items": [{"configKey": "sms_api_key", "configValue": "my-secret-key-123456"}]},
    )
    assert updated.status_code == 200, updated.text

    configs = client.get(f"{API}/system/configs", headers=headers, params={"group": "sms"}).json()["data"]
    item = next(row for row in configs if row["configKey"] == "sms_api_key")
    assert item["isSecret"] is True
    assert "my-secret" not in str(item["configValue"])
    assert "*" in str(item["configValue"])

    logs = client.get(f"{API}/system/logs", headers=headers, params={"module": "system", "pageSize": 5}).json()["data"]
    assert "my-secret-key-123456" not in str(logs["items"])


def test_version_conflict(client, admin_token):
    """EDGE-007：乐观锁冲突返回 40902。"""
    headers = auth(admin_token)
    configs = client.get(f"{API}/system/configs", headers=headers, params={"group": "common"}).json()["data"]
    target = configs[0]
    first = client.put(
        f"{API}/system/configs", headers=headers,
        json={"items": [{"configKey": target["configKey"], "configValue": target["configValue"],
                         "version": target["version"]}]},
    )
    assert first.status_code == 200
    stale = client.put(
        f"{API}/system/configs", headers=headers,
        json={"items": [{"configKey": target["configKey"], "configValue": "x", "version": target["version"]}]},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == 40902


def test_batch_action_returns_per_item_result(client, admin_token):
    """EDGE-008：批量操作返回逐条结果，部分失败不影响其余记录。"""
    headers = auth(admin_token)
    items = client.get(f"{API}/posts", headers=headers, params={"pageSize": 5}).json()["data"]["items"]
    assert items, "需要先有舆情数据"
    ids = [item["id"] for item in items]

    response = client.post(
        f"{API}/posts/batch", headers=headers,
        json={"action": "ignore", "ids": ids, "payload": {"remark": "自动化批量忽略"}},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    # 契约：每条都有结论（成功或带原因失败），不会静默丢弃
    assert len(data["successIds"]) + len(data["failedItems"]) == len(ids)
    for failed in data["failedItems"]:
        assert failed["reason"]


def test_batch_marks_non_existent_id(client, admin_token):
    """EDGE-008：不存在的 ID 单条失败并给出可读原因。"""
    headers = auth(admin_token)
    response = client.post(
        f"{API}/posts/batch", headers=headers,
        json={"action": "ignore", "ids": [999999999], "payload": {}},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["failedItems"] and "不存在" in data["failedItems"][0]["reason"]


def test_operation_log_recorded(client, admin_token):
    """AC-005 / FR-041：操作日志记录操作人、模块与结果。"""
    headers = auth(admin_token)
    logs = client.get(f"{API}/system/logs", headers=headers, params={"pageSize": 5}).json()["data"]
    assert logs["total"] > 0
    assert logs["items"][0]["operatorName"]
    assert logs["items"][0]["module"]
