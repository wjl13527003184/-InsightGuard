"""Cookie 库增量建表与 .env 迁移（v1.32，幂等可重跑）。

动作：
  1. 建表 `collect_cookie`（平台 + 键名唯一，值 Fernet 加密）；
  2. `--sync-env` 时把 `backend/.env` 里已有的 BAIDU_COOKIE / WEIBO_COOKIE /
     BILIBILI_COOKIE 拆成键值导入（该平台库里已有数据则跳过，不覆盖人工维护的内容）。

用法：
    python scripts/migrate_cookie_store.py --dry-run
    python scripts/migrate_cookie_store.py            # 建表
    python scripts/migrate_cookie_store.py --sync-env # 建表 + 从 .env 导入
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
from app.db.session import engine, session_scope  # noqa: E402
from app.services import cookie_store_service  # noqa: E402

TABLE = "collect_cookie"


def migrate(dry_run: bool, sync_env: bool) -> None:
    existing = set(inspect(engine).get_table_names())
    if TABLE in existing:
        print(f"[OK] {TABLE} 已存在，跳过建表")
    elif dry_run:
        print(f"[DRY] 将创建表 {TABLE}")
        return
    else:
        Base.metadata.tables[TABLE].create(engine)
        print(f"[OK] 已创建表 {TABLE}")

    if not sync_env:
        return
    if dry_run:
        print("[DRY] 将从 .env 导入 Cookie（库里已有数据的平台会跳过）")
        return
    with session_scope() as db:
        created = cookie_store_service.sync_from_env(db)
    if not created:
        print("[OK] .env 无可导入内容（或对应平台已在库中维护）")
    for platform, count in created.items():
        print(f"[OK] 已从 .env 导入 {platform}: {count} 条")


def main() -> None:
    parser = argparse.ArgumentParser(description="Cookie 库增量建表与 .env 迁移（幂等）")
    parser.add_argument("--dry-run", action="store_true", help="只打印将执行的动作")
    parser.add_argument("--sync-env", action="store_true", help="同时把 .env 中的 Cookie 导入库")
    args = parser.parse_args()

    setup_logging("INFO")
    migrate(args.dry_run, args.sync_env)
    print(f"\n[DONE] 数据库：{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")


if __name__ == "__main__":
    main()
