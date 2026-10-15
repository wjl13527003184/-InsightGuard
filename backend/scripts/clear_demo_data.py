"""清理模拟演示数据脚本（默认清除 source_type='generate' 的模拟舆情及其衍生数据）。

用法：
    python scripts/clear_demo_data.py            # 实际执行
    python scripts/clear_demo_data.py --dry-run  # 只统计不删除

清理范围（模拟舆情 post 的全部衍生数据）：
  - yuqing_post（source_type='generate'）
  - yuqing_post_term / yuqing_analysis / yuqing_false_positive_pool（按 post_id）
  - alert_record（按 post_id）+ alert_send_log（按 alert_id）
  - dispatch_order（按 post_id）+ dispatch_timeline（按 order_id）
  - yuqing_propagation_node / yuqing_propagation_edge（事件衍生，全清）
  - yuqing_event / yuqing_cluster（事件与聚类，全清，入库时自动重建）
  - yuqing_stat_daily（预聚合，调度器每 5 分钟重新物化）
  - collect_task 中 type='generate' 的任务行（软删除，保留审计痕迹）

注意：source_type='import' 的 Excel 导入数据不会被删除。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
except (AttributeError, ValueError):  # pragma: no cover
    pass

from sqlalchemy import delete, func, select, update  # noqa: E402

from app.core.config import validate_runtime_config  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    AlertRecord,
    AlertSendLog,
    CollectTask,
    DispatchOrder,
    DispatchTimeline,
    YuqingAnalysis,
    YuqingCluster,
    YuqingEvent,
    YuqingFalsePositivePool,
    YuqingPost,
    YuqingPostTerm,
    YuqingPropagationEdge,
    YuqingPropagationNode,
    YuqingStatDaily,
)


def run(dry_run: bool) -> None:
    with SessionLocal() as db:
        post_ids = [
            row[0]
            for row in db.execute(
                select(YuqingPost.id).where(YuqingPost.source_type == "generate")
            ).all()
        ]
        order_ids = [
            row[0]
            for row in db.execute(
                select(DispatchOrder.id).where(DispatchOrder.post_id.in_(post_ids or [0]))
            ).all()
        ]
        alert_ids = [
            row[0]
            for row in db.execute(
                select(AlertRecord.id).where(AlertRecord.post_id.in_(post_ids or [0]))
            ).all()
        ]

        stats = {
            "模拟舆情 posts": len(post_ids),
            "分析结果 analysis": db.execute(
                select(func.count()).select_from(YuqingAnalysis).where(YuqingAnalysis.post_id.in_(post_ids or [0]))
            ).scalar_one(),
            "倒排词 terms": db.execute(
                select(func.count()).select_from(YuqingPostTerm).where(YuqingPostTerm.post_id.in_(post_ids or [0]))
            ).scalar_one(),
            "误报池 fp_pool": db.execute(
                select(func.count()).select_from(YuqingFalsePositivePool).where(YuqingFalsePositivePool.post_id.in_(post_ids or [0]))
            ).scalar_one(),
            "预警记录 alerts": len(alert_ids),
            "发送日志 send_logs": db.execute(
                select(func.count()).select_from(AlertSendLog).where(AlertSendLog.alert_id.in_(alert_ids or [0]))
            ).scalar_one(),
            "派单工单 orders": len(order_ids),
            "工单时间线 timeline": db.execute(
                select(func.count()).select_from(DispatchTimeline).where(DispatchTimeline.order_id.in_(order_ids or [0]))
            ).scalar_one(),
            "传播节点 nodes": db.execute(select(func.count()).select_from(YuqingPropagationNode)).scalar_one(),
            "传播边 edges": db.execute(select(func.count()).select_from(YuqingPropagationEdge)).scalar_one(),
            "事件 events": db.execute(select(func.count()).select_from(YuqingEvent)).scalar_one(),
            "聚类簇 clusters": db.execute(select(func.count()).select_from(YuqingCluster)).scalar_one(),
            "预聚合 stat_daily": db.execute(select(func.count()).select_from(YuqingStatDaily)).scalar_one(),
            "模拟任务 collect_task(generate)": db.execute(
                select(func.count()).select_from(CollectTask).where(CollectTask.type == "generate", CollectTask.deleted_at.is_(None))
            ).scalar_one(),
        }
        print("将清理以下数据：")
        for name, count in stats.items():
            print(f"  {name}: {count}")

        if dry_run:
            print("\n[dry-run] 未执行删除")
            return
        if not post_ids:
            print("\n[OK] 没有模拟数据，无需清理")
            return

        db.execute(delete(YuqingPostTerm).where(YuqingPostTerm.post_id.in_(post_ids)))
        db.execute(delete(YuqingAnalysis).where(YuqingAnalysis.post_id.in_(post_ids)))
        db.execute(delete(YuqingFalsePositivePool).where(YuqingFalsePositivePool.post_id.in_(post_ids)))
        db.execute(delete(AlertSendLog).where(AlertSendLog.alert_id.in_(alert_ids or [0])))
        db.execute(delete(AlertRecord).where(AlertRecord.post_id.in_(post_ids)))
        db.execute(delete(DispatchTimeline).where(DispatchTimeline.order_id.in_(order_ids or [0])))
        db.execute(delete(DispatchOrder).where(DispatchOrder.post_id.in_(post_ids)))
        db.execute(delete(YuqingPropagationNode))
        db.execute(delete(YuqingPropagationEdge))
        db.execute(delete(YuqingCluster))
        db.execute(delete(YuqingEvent))
        db.execute(delete(YuqingStatDaily))
        db.execute(delete(YuqingPost).where(YuqingPost.id.in_(post_ids)))
        db.execute(
            update(CollectTask)
            .where(CollectTask.type == "generate", CollectTask.deleted_at.is_(None))
            .values(deleted_at=__import__("app.core.timeutil", fromlist=["now"]).now())
        )
        db.commit()
        print(f"\n[OK] 已清理 {len(post_ids)} 条模拟舆情及其衍生数据（导入数据不受影响）")


def main() -> None:
    parser = argparse.ArgumentParser(description="清理模拟演示数据")
    parser.add_argument("--dry-run", action="store_true", help="只统计不删除")
    args = parser.parse_args()
    setup_logging("INFO")
    validate_runtime_config()
    run(args.dry_run)


if __name__ == "__main__":
    main()
