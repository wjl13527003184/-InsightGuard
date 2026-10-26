"""v1.27 内容审核迁移：加字段、建表、补权限、灌变体别名。

幂等脚本，可重复执行：
    python scripts/migrate_moderation.py             # 执行
    python scripts/migrate_moderation.py --dry-run   # 只打印将执行的 DDL/DML

做了什么：
  1. `yuqing_post` 新增 `comments_text` / `moderation_conclusion` / `review_status`
     （MySQL 无 Alembic，这里用 information_schema 探测后 ALTER，已存在则跳过）；
  2. 新建 `moderation_log`（审核流水）与 `monitor_negative_word_alias`（变体/近义/错字）；
  3. 补 `moderation` 菜单与 `moderation:log`、`moderation:review` 权限，并绑定到
     analyst / operator（幂等，复用 init_db 的 seed_permissions / seed_roles）；
  4. 给常见负面词灌一批变体与近义写法，让「曝 光」「揭露」「投述」这类写法当场生效。
"""

from __future__ import annotations

import argparse
import sys

from _bootstrap import bootstrap

bootstrap()

import init_db  # noqa: E402  同目录脚本，复用权限种子逻辑
from sqlalchemy import inspect, select, text  # noqa: E402

from app.core.logging import setup_logging  # noqa: E402
from app.core.timeutil import now  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models import ModerationLog, MonitorNegativeWord, MonitorNegativeWordAlias  # noqa: E402,F401

#: 需要新增到 yuqing_post 的列（名称 → DDL 片段）
NEW_COLUMNS: dict[str, str] = {
    "comments_text": "TEXT NULL COMMENT '评论正文（UGC 独立审核通道）'",
    "moderation_conclusion": (
        "VARCHAR(16) NOT NULL DEFAULT 'pass' COMMENT '审核结论 pass/review/block'"
    ),
    "review_status": (
        "VARCHAR(16) NOT NULL DEFAULT 'none' COMMENT '复核状态 none/pending/confirmed/rejected'"
    ),
}

#: 负面词 → [(写法, 类型)]；词不在库里时自动跳过
ALIAS_SEEDS: dict[str, list[tuple[str, str]]] = {
    "曝光": [("揭露", "synonym"), ("爆料", "synonym"), ("曝料", "synonym"), ("曝出来", "variant")],
    "强制": [("强迫", "synonym"), ("逼迫", "synonym"), ("硬性要求", "synonym"), ("强制消费", "variant")],
    "乱收费": [("乱扣费", "synonym"), ("多收费", "synonym"), ("乱收钱", "synonym"), ("重复收费", "synonym")],
    "难吃": [("难以下咽", "synonym"), ("吃不下去", "synonym"), ("不好吃", "synonym"), ("巨难吃", "variant")],
    "卫生": [("脏乱差", "synonym"), ("不干净", "synonym"), ("脏兮兮", "synonym"), ("卫生差", "variant")],
    "投诉": [("投述", "typo"), ("投宿", "typo"), ("举报", "synonym"), ("反映问题", "synonym")],
    "变质": [("坏了", "synonym"), ("发馊", "synonym"), ("变味", "synonym"), ("馊了", "synonym")],
    "态度差": [("态度恶劣", "synonym"), ("爱答不理", "synonym"), ("凶巴巴", "synonym")],
}


def _existing_columns(table: str) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def ensure_columns(dry_run: bool) -> None:
    columns = _existing_columns("yuqing_post")
    for name, ddl in NEW_COLUMNS.items():
        if name in columns:
            print(f"[OK] 列已存在：yuqing_post.{name}")
            continue
        statement = f"ALTER TABLE yuqing_post ADD COLUMN {name} {ddl}"
        print(f"[DDL] {statement}")
        if not dry_run:
            with engine.begin() as conn:
                conn.execute(text(statement))


def ensure_tables(dry_run: bool) -> None:
    existing = set(inspect(engine).get_table_names())
    for model in (ModerationLog, MonitorNegativeWordAlias):
        table = model.__tablename__
        if table in existing:
            print(f"[OK] 表已存在：{table}")
            continue
        print(f"[DDL] CREATE TABLE {table}")
        if not dry_run:
            Base.metadata.create_all(engine, tables=[model.__table__], checkfirst=True)


def seed_permissions(dry_run: bool) -> None:
    with SessionLocal() as db:
        code_to_id = init_db.seed_permissions(db)
        init_db.seed_roles(db, code_to_id)
        if dry_run:
            db.rollback()
            print("[SKIP] dry-run：权限与角色绑定未提交")
            return
        db.commit()
    print("[OK] 权限与角色绑定已同步（moderation / moderation:log / moderation:review）")


def seed_aliases(dry_run: bool) -> None:
    if MonitorNegativeWordAlias.__tablename__ not in set(inspect(engine).get_table_names()):
        print("[SKIP] 别名表尚未创建（dry-run 不建表），跳过别名灌入")
        return
    with SessionLocal() as db:
        words = {
            row.word: row.id
            for row in db.execute(
                select(MonitorNegativeWord).where(MonitorNegativeWord.deleted_at.is_(None))
            ).scalars()
        }
        added = 0
        for word, aliases in ALIAS_SEEDS.items():
            word_id = words.get(word)
            if word_id is None:
                print(f"[SKIP] 词库中不存在：{word}")
                continue
            exists = {
                row.alias
                for row in db.execute(
                    select(MonitorNegativeWordAlias).where(
                        MonitorNegativeWordAlias.word_id == word_id,
                        MonitorNegativeWordAlias.deleted_at.is_(None),
                    )
                ).scalars()
            }
            for alias, variant_type in aliases:
                if alias in exists:
                    continue
                if not dry_run:
                    db.add(
                        MonitorNegativeWordAlias(
                            word_id=word_id, alias=alias, variant_type=variant_type,
                            is_enabled=1, hit_count=0,
                        )
                    )
                added += 1
                print(f"[OK] 别名词：{word} ← {alias}（{variant_type}）")
        if dry_run:
            db.rollback()
        else:
            db.commit()
    print(f"[DONE] 新增别名 {added} 条；时间 {now():%Y-%m-%d %H:%M:%S}")


def main() -> None:
    parser = argparse.ArgumentParser(description="v1.27 内容审核迁移")
    parser.add_argument("--dry-run", action="store_true", help="只打印将执行的 DDL/DML")
    args = parser.parse_args()

    setup_logging("INFO")
    print(f"数据库：{engine.url.render_as_string(hide_password=True)}")
    ensure_columns(args.dry_run)
    ensure_tables(args.dry_run)
    seed_permissions(args.dry_run)
    seed_aliases(args.dry_run)
    if args.dry_run:
        print("[DRY-RUN] 未做任何修改")
    else:
        print("[DONE] 迁移完成；请重启后端使新路由与规则缓存生效")


if __name__ == "__main__":
    sys.exit(main())
