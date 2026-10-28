"""微信适配器增量 DDL（v1.18，幂等可重跑）。

背景：本项目没有 alembic，`init_db.create_all()` 只建**缺失的表**，不会给存量表加列。
所以 `yuqing_post.content_type` 必须由本脚本显式 ALTER。

动作：
  1. `yuqing_post` 增加 `content_type VARCHAR(16) NOT NULL DEFAULT 'post'`（存量行自动取 post）；
  2. 创建 `wechat_account` 表（账号信源清单，非舆情条目）。

用法：
    python scripts/migrate_wechat_fields.py --dry-run   # 只打印将执行的 DDL
    python scripts/migrate_wechat_fields.py             # 实际执行
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap(with_stderr=True)

from sqlalchemy import inspect, text  # noqa: E402

import app.models  # noqa: E402,F401  导入以注册元数据
from app.core.config import settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import engine  # noqa: E402

DDL_CONTENT_TYPE = (
    "ALTER TABLE yuqing_post ADD COLUMN content_type VARCHAR(16) NOT NULL "
    "DEFAULT 'post' COMMENT '内容形态：post/article/video'"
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
        if column_exists(conn, "yuqing_post", "content_type"):
            print("[OK] yuqing_post.content_type 已存在，跳过")
        elif dry_run:
            print(f"[DRY] {DDL_CONTENT_TYPE}")
        else:
            conn.execute(text(DDL_CONTENT_TYPE))
            print("[OK] 已新增 yuqing_post.content_type（存量行默认 post）")

    existing = set(inspect(engine).get_table_names())
    if "wechat_account" in existing:
        print("[OK] wechat_account 表已存在，跳过")
        return
    if dry_run:
        print("[DRY] CREATE TABLE wechat_account (...)")
        return
    Base.metadata.create_all(engine, tables=[Base.metadata.tables["wechat_account"]])
    print("[OK] 已创建 wechat_account 表")


def main() -> None:
    parser = argparse.ArgumentParser(description="微信适配器增量 DDL（幂等）")
    parser.add_argument("--dry-run", action="store_true", help="只打印将执行的 DDL")
    args = parser.parse_args()

    setup_logging("INFO")
    migrate(args.dry_run)
    print(f"\n[DONE] 数据库：{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")


if __name__ == "__main__":
    main()
