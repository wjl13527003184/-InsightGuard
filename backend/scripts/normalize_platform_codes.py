"""运维工具：把存量数据里误写入 `platform_code` 的中文平台名归一到字典编码。

背景：`collect_service.build_rows` 的平台归一化分支曾是空操作，导入文件里写
中文名（如「校园墙」）会被原样存成 `platform_code`，导致按来源平台筛选失效、
来源分布出现重复项。

处理范围（规约 5.3 中带 `platform_code` 的三张表）：
    yuqing_post               归一 platform_code，并同步重算 dedup_hash（指纹含平台编码）
    yuqing_propagation_node   归一 platform_code
    yuqing_stat_daily         归一 platform_code（预聚合表，同维度冲突时删除脏行，可重新预聚合）

无法按中文名匹配到编码的值保持原样并打印，交由人工确认。脚本可重复执行（幂等）。

用法：`python scripts/normalize_platform_codes.py [--dry-run]`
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

from sqlalchemy import select  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402
from app.models.post import YuqingEvent, YuqingPost, YuqingPropagationNode, YuqingSource  # noqa: E402
from app.models.task import YuqingStatDaily  # noqa: E402
from app.services import event_service  # noqa: E402


def main(dry_run: bool = False) -> None:
    with SessionLocal() as db:
        code_to_name = dict(
            db.execute(
                select(YuqingSource.code, YuqingSource.name).where(YuqingSource.deleted_at.is_(None))
            ).all()
        )
        name_to_code = {name: code for code, name in code_to_name.items()}
        if not code_to_name:
            print("[SKIP] 平台字典为空，无法归一")
            return

        # ---- 舆情主表：platform_code + dedup_hash ----
        fixed_posts = skipped_hash = unknown = 0
        touched_events: set[str] = set()
        for post in db.execute(select(YuqingPost)).scalars().all():
            if post.platform_code in code_to_name:
                continue
            target = name_to_code.get(post.platform_code)
            if target is None:
                unknown += 1
                print(f"[WARN] 无法识别的平台值，保持原样：post #{post.id} platform_code={post.platform_code!r}")
                continue
            new_hash = event_service.compute_dedup_hash(target, post.author, post.title, post.content)
            clash = db.execute(
                select(YuqingPost.id).where(
                    YuqingPost.dedup_hash == new_hash, YuqingPost.id != post.id
                )
            ).scalar_one_or_none()
            if clash is not None:
                skipped_hash += 1
                print(f"[WARN] 归一后的内容指纹与舆情 #{clash} 重复，跳过：post #{post.id}")
                continue
            post.platform_code = target
            post.dedup_hash = new_hash
            if post.event_id:
                touched_events.add(post.event_id)
            fixed_posts += 1

        # ---- 传播节点 ----
        fixed_nodes = 0
        for node in db.execute(select(YuqingPropagationNode)).scalars().all():
            if node.platform_code is None or node.platform_code in code_to_name:
                continue
            target = name_to_code.get(node.platform_code)
            if target is None:
                continue
            node.platform_code = target
            fixed_nodes += 1

        # ---- 预聚合表（同维度已有规范编码行时删除脏行，避免唯一键冲突） ----
        fixed_stats = dropped_stats = 0
        for row in db.execute(select(YuqingStatDaily)).scalars().all():
            if row.platform_code in code_to_name:
                continue
            target = name_to_code.get(row.platform_code)
            if target is None:
                continue
            clash = db.execute(
                select(YuqingStatDaily.id).where(
                    YuqingStatDaily.stat_date == row.stat_date,
                    YuqingStatDaily.platform_code == target,
                    YuqingStatDaily.subject_id == row.subject_id,
                    YuqingStatDaily.negative_level == row.negative_level,
                    YuqingStatDaily.emotion_level == row.emotion_level,
                    YuqingStatDaily.id != row.id,
                )
            ).scalar_one_or_none()
            if clash is not None:
                db.delete(row)
                dropped_stats += 1
                continue
            row.platform_code = target
            fixed_stats += 1

        # ---- 受影响事件的平台数重算（口径与 event_service.upsert_event 一致） ----
        fixed_events = 0
        for event_id in touched_events:
            event = db.execute(
                select(YuqingEvent).where(YuqingEvent.event_id == event_id, YuqingEvent.deleted_at.is_(None))
            ).scalar_one_or_none()
            if event is None:
                continue
            platforms = db.execute(
                select(YuqingPost.platform_code).where(
                    YuqingPost.event_id == event_id, YuqingPost.deleted_at.is_(None)
                )
            ).scalars().all()
            event.platform_count = max(1, len(set(platforms)))
            fixed_events += 1

        summary = (
            f"舆情 {fixed_posts} 条（涉及事件 {fixed_events} 个）、"
            f"传播节点 {fixed_nodes} 条、预聚合 {fixed_stats} 行（删除冲突 {dropped_stats} 行）"
        )
        if dry_run:
            db.rollback()
            print(f"[DRY-RUN] 待归一：{summary}")
            print("[DRY-RUN] 未写入任何数据")
        else:
            db.commit()
            print(f"[OK] 归一完成：{summary}")
            if fixed_stats or dropped_stats:
                # 预聚合行被删除/改写后直接重建，避免看板与报表读旧口径
                from app.services import dashboard_service

                result = dashboard_service.materialize_stats(db, days=30)
                db.commit()
                print(f"[OK] 预聚合已重建：{result}")
        if unknown or skipped_hash:
            print(f"[NOTE] 未处理：无法识别的平台值 {unknown} 条、指纹冲突 {skipped_hash} 条")


if __name__ == "__main__":
    main(dry_run="--dry-run" in sys.argv)
