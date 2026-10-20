"""运维工具：将进程重启等原因滞留的 queued/running 任务标记为失败。

用法：
    python scripts/fix_stuck_tasks.py            # 处理超过 30 分钟的任务
    python scripts/fix_stuck_tasks.py --minutes 0  # 立即处理全部滞留任务
"""

from __future__ import annotations

import argparse
from datetime import timedelta

from _bootstrap import bootstrap

bootstrap()

from sqlalchemy import select  # noqa: E402

from app.core.timeutil import now  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.task import AnalysisTask, CollectTask, ReportTask  # noqa: E402

MODELS = (("采集任务", CollectTask), ("分析任务", AnalysisTask), ("报表任务", ReportTask))


def main() -> None:
    parser = argparse.ArgumentParser(description="清理滞留任务")
    parser.add_argument(
        "--minutes",
        type=int,
        default=30,
        help="超过该分钟数仍未完成即视为滞留；0 表示不设时间门槛（立即清理全部 queued/running）",
    )
    args = parser.parse_args()
    if args.minutes < 0:
        parser.error("--minutes 不能为负数")

    deadline = now() - timedelta(minutes=max(0, args.minutes))
    total = 0
    with SessionLocal() as db:
        for label, model in MODELS:
            rows = db.execute(
                select(model).where(
                    model.status.in_(["queued", "running"]),
                    model.deleted_at.is_(None),
                    model.created_at < deadline,
                )
            ).scalars().all()
            for row in rows:
                row.status = "failed"
                if args.minutes > 0:
                    row.error_msg = f"任务滞留超过 {args.minutes} 分钟，已由运维工具标记为失败"
                else:
                    # --minutes 0 是「立即清理」模式，写「滞留超过 0 分钟」会误导使用者
                    row.error_msg = "任务长时间未完成（可能因进程重启中断），已由运维工具标记为失败"
                row.finished_at = now()
            if rows:
                print(f"{label}：处理 {len(rows)} 条")
            total += len(rows)
        db.commit()
    print(f"[OK] 共处理 {total} 条滞留任务")


if __name__ == "__main__":
    main()
