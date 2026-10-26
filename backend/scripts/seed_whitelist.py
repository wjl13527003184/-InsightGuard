"""白名单同步脚本（幂等，v1.28）。

把 `init_db.WHITELIST`（通用）与 `seed_baiyun_keywords.WHITELIST_EXTRA`（业务语境）
里的短语同步进 `monitor_whitelist`，只补不删——白名单是「哪句话不该算负面」的
运营资产，删除必须走人工确认，不能让脚本顺手清掉。

    python scripts/seed_whitelist.py --dry-run
    python scripts/seed_whitelist.py
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap()

import init_db  # noqa: E402
import seed_baiyun_keywords as extra_seed  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.logging import setup_logging  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import MonitorWhitelist  # noqa: E402
from app.services.matcher import invalidate_matcher  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="同步关键词白名单")
    parser.add_argument("--dry-run", action="store_true", help="只打印将新增的短语")
    args = parser.parse_args()

    setup_logging("INFO")
    items: list[tuple[str, str]] = [
        (item["phrase"], item["reason"]) for item in init_db.WHITELIST
    ] + list(extra_seed.WHITELIST_EXTRA)

    with SessionLocal() as db:
        added = 0
        for phrase, reason in items:
            exists = db.execute(
                select(MonitorWhitelist.id).where(
                    MonitorWhitelist.phrase == phrase, MonitorWhitelist.deleted_at.is_(None)
                )
            ).scalar_one_or_none()
            if exists:
                continue
            if not args.dry_run:
                db.add(MonitorWhitelist(phrase=phrase, reason=reason, is_enabled=1))
            added += 1
            print(f"[OK] 新增白名单：{phrase}（{reason}）")
        if args.dry_run:
            db.rollback()
            print(f"[DRY-RUN] 将新增 {added} 条，未提交")
            return
        db.commit()
        invalidate_matcher()
        print(f"[DONE] 新增 {added} 条白名单，规则缓存已失效")


if __name__ == "__main__":
    main()
