"""采集适配器指标列增量 DDL（v1.21，幂等可重跑）。

背景：本项目没有 alembic，`init_db.create_all()` 只建**缺失的表**，不会给存量表加列，
因此 `collect_adapter.last_metrics_json` 必须由本脚本显式 ALTER。

动作：
  1. `collect_adapter` 增加 `last_metrics_json JSON NULL`（最近一轮采集的运行指标快照）。

用法：
    python scripts/migrate_collect_metrics.py --dry-run   # 只打印将执行的 DDL
    python scripts/migrate_collect_metrics.py             # 实际执行
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap(with_stderr=True)

from sqlalchemy import text  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.session import engine  # noqa: E402

DDL_METRICS = (
    "ALTER TABLE collect_adapter ADD COLUMN last_metrics_json JSON NULL "
    "COMMENT '最近一轮采集指标快照（v1.21）'"
)


def column_exists(conn, table: str, column: str) -> bool:
    return bool(
        conn.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = :schema AND TABLE_NAME = :table AND COLUMN_NAME = :column"
            ),
            {"schema": settings.DB_NAME, "table": table, "column": column},
        ).scalar()
    )


def migrate(dry_run: bool) -> None:
    with engine.begin() as conn:
        if column_exists(conn, "collect_adapter", "last_metrics_json"):
            print("[OK] collect_adapter.last_metrics_json 已存在，跳过")
            return
        if dry_run:
            print(f"[DRY] {DDL_METRICS}")
            return
        conn.execute(text(DDL_METRICS))
        print("[OK] 已新增 collect_adapter.last_metrics_json")


def main() -> None:
    parser = argparse.ArgumentParser(description="采集适配器指标列增量 DDL（幂等）")
    parser.add_argument("--dry-run", action="store_true", help="只打印将执行的 DDL")
    args = parser.parse_args()

    setup_logging("INFO")
    migrate(args.dry_run)
    print(f"\n[DONE] 数据库：{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")


if __name__ == "__main__":
    main()
