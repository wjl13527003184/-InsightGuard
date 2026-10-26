"""采集适配器串行排期（v1.24）：唯一口径来源，所有种子脚本都从这里取 cron。

所有平台共用同一出口 IP，因此按「整点一轮、每 10 分钟一个槽位」串行错开，
任一时刻只有一个平台在抓：

    :00  baidu_news   百度资讯（资讯面最广，整点先跑）
    :10  weibo        微博（登录态 Cookie，负载体量最大，单独一个槽位）
    :20  bilibili     B站
    :30  tieba        贴吧
    :40  zhihu        知乎（默认停用）
    :50  wechat_mp    微信公众号（默认停用，搜狗入口对频率最敏感）

约束：
  - 相位必须是巡检间隔（`collect_service.PATROL_MINUTES`，默认 5 分钟）的整数倍，
    否则槽位会落在两次巡检之间被跳过；
  - 到期判定按「槽位」而非「距上次运行时长」（见 `collect_service._adapter_is_due`），
    所以这里的 `M * * * *` 是真正落在第 M 分钟，不会逐轮漂移；
  - 单轮采集约 1~3 分钟（含 LLM 抽样复核），10 分钟间隔足够；
  - `COLLECT_MAX_CONCURRENCY=1` 再兜一层串行，`COLLECT_STARTUP_JITTER_SECONDS`
    只用于同一槽位内的启动抖动，不改变平台间先后顺序。

需要让微博半小时一轮时，把 weibo 改成 `10-59/30 * * * *`（:10 / :40），
并把 zhihu 顺延到 `45 * * * *`。
"""

from __future__ import annotations

#: 适配器编码 → 调度表达式（cron 五段式，仅使用分钟字段）
ADAPTER_SCHEDULE: dict[str, str] = {
    "baidu_news": "0 * * * *",
    "weibo": "10 * * * *",
    "bilibili": "20 * * * *",
    "tieba": "30 * * * *",
    "zhihu": "40 * * * *",
    "wechat_mp": "50 * * * *",
}


def cron_for(code: str, default: str = "") -> str:
    """取某个适配器的统一 cron；未排期的编码返回 `default`（空串表示手动触发）。"""
    return ADAPTER_SCHEDULE.get(code, default)
