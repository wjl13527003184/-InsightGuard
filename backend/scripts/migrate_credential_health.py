"""采集凭据健康表增量建表（v1.31，幂等可重跑）。

背景：本项目没有 alembic。新表本可由 `init_db.create_all()` 建出来，但演示库与
生产库通常不会重跑初始化脚本，因此单独提供本迁移，便于只做「加一张表」的最小变更。

动作：
  1. 建表 `collect_credential_health`（平台编码唯一，记录 status / message / checked_at）。

用法：
    python scripts/migrate_credential_health.py --dry-run   # 只打印将执行的动作
    python scripts/migrate_credential_health.py             # 实际执行
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap(with_stderr=True)

from sqlalchemy import inspect  # noqa: E402

from app import models  # noqa: E402,F401  导入以注册元数据
from app.core.config import settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import engine  # noqa: E402

TABLE = "collect_credential_health"


def migrate(dry_run: bool) -> None:
    existing = set(inspect(engine).get_table_names())
    if TABLE in existing:
        print(f"[OK] {TABLE} 已存在，跳过")
        return
    if dry_run:
        print(f"[DRY] 将创建表 {TABLE}")
        return
    Base.metadata.tables[TABLE].create(engine)
    print(f"[OK] 已创建表 {TABLE}")


def main() -> None:
    parser = argparse.ArgumentParser(description="采集凭据健康表增量建表（幂等）")
    parser.add_argument("--dry-run", action="store_true", help="只打印将执行的动作")
    args = parser.parse_args()

    setup_logging("INFO")
    migrate(args.dry_run)
    print(f"\n[DONE] 数据库：{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")


if __name__ == "__main__":
    main()
