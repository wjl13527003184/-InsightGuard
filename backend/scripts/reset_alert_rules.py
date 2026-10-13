"""运维工具：把预警分级规则恢复为说明书默认口径。

默认口径（对应规约附录 12.3）：
    50-70  低档  站内信 + 邮件
    70-90  中档  短信
    90-100 高档  电话 + 短信 + 邮件（闭区间）
50 分以下仅入库与看板展示，不触发预警。

用法：`python scripts/reset_alert_rules.py`
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
except (AttributeError, ValueError):  # pragma: no cover
    pass

from app.db.session import SessionLocal  # noqa: E402
from app.services import alert_service  # noqa: E402

DEFAULT_RULES = [
    {
        "level": "low", "levelName": "低档预警", "minScore": 50, "maxScore": 70,
        "maxInclusive": False, "channels": ["message", "email"],
        "silenceMinutes": 30, "upgradeNotify": True, "color": "#E6A23C", "isEnabled": True,
    },
    {
        "level": "mid", "levelName": "中档预警", "minScore": 70, "maxScore": 90,
        "maxInclusive": False, "channels": ["sms"],
        "silenceMinutes": 30, "upgradeNotify": True, "color": "#F56C6C", "isEnabled": True,
    },
    {
        "level": "high", "levelName": "高档预警", "minScore": 90, "maxScore": 100,
        "maxInclusive": True, "channels": ["phone", "sms", "email"],
        "silenceMinutes": 30, "upgradeNotify": True, "color": "#C0302B", "isEnabled": True,
    },
]


def main() -> None:
    with SessionLocal() as db:
        alert_service.update_rules(db, DEFAULT_RULES)
        db.commit()
        rows = alert_service.rules_as_dicts(db)
    print("[OK] 预警分级规则已恢复为默认口径：")
    for row in rows:
        channels = " + ".join(row["channels"])
        upper = row["maxScore"] if row["maxInclusive"] else f"<{row['maxScore']}"
        print(
            f"     {row['minScore']} ≤ 风险分 {upper}  {row['levelName']}"
            f"（静默 {row['silenceMinutes']} 分钟）-> {channels}"
        )


if __name__ == "__main__":
    main()
