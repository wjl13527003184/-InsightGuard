"""清理模拟演示数据脚本（默认清除 source_type='generate' 的模拟舆情及其衍生数据）。

用法：
    python scripts/clear_demo_data.py                          # 实际执行（只清 source_type='generate'）
    python scripts/clear_demo_data.py --dry-run                # 只统计不删除
    python scripts/clear_demo_data.py --include-sample-import  # 连同 example.com 示例/测试导入一起清
    python scripts/clear_demo_data.py --include-test-artifacts # 连同 pytest 残留（测试主体/测试负面词/测试任务/自动化工单）
    python scripts/clear_demo_data.py --include-sample-import --include-test-artifacts --dry-run

推荐：每次跑完 `pytest` 后执行
    python scripts/clear_demo_data.py --include-sample-import --include-test-artifacts

清理范围（模拟舆情 post 的全部衍生数据）：
  - yuqing_post（source_type='generate'）
  - yuqing_post_term / yuqing_analysis / yuqing_false_positive_pool（按 post_id）
  - alert_record（按 post_id）+ alert_send_log（按 alert_id）
  - dispatch_order（按 post_id）+ dispatch_timeline（按 order_id）
  - yuqing_propagation_node / yuqing_propagation_edge（事件衍生，全清）
  - yuqing_event / yuqing_cluster（事件与聚类，全清，入库时自动重建）
  - yuqing_stat_daily（预聚合，调度器每 5 分钟重新物化）
  - collect_task 中 type='generate' 的任务行（软删除，保留审计痕迹）

注意：
  - 默认只清 `source_type='generate'`；加 `--include-sample-import` 才会额外清掉
    URL 固定为 `https://example.com/...` 的示例/测试导入数据（真实导入与适配器抓取数据保留）。
  - `yuqing_event` / `yuqing_cluster` / `yuqing_propagation_*` / `yuqing_stat_daily`
    为全局表，会被整体清空，剩余舆情的进件衍生数据需重新入库或跑聚类后重建。
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap()

from sqlalchemy import delete, func, or_, select, update  # noqa: E402

from app.core.config import validate_runtime_config  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    AlertRecord,
    AlertSendLog,
    CollectTask,
    DispatchOrder,
    DispatchTimeline,
    MonitorKeywordRule,
    MonitorNegativeWord,
    MonitorSubject,
    MonitorWhitelist,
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

#: pytest 用例创建的关键词资源前缀（`tests/test_api_flow.py` 用「测试主体{时间戳}」/「测试负面{N}」）
TEST_SUBJECT_PREFIX = "测试主体"
TEST_NEGATIVE_PREFIX = "测试负面"
#: pytest 上传的临时导入文件名
TEST_IMPORT_FILES = ("posts.csv", "errors.csv")
#: pytest 批量动作写入的备注特征
TEST_REMARK_PATTERNS = ("%自动化%", "流转至 %")




def _purge_test_artifacts(db, dry_run: bool) -> None:
    """清理 pytest 残留：测试主体/测试负面词及其规则、临时导入任务、自动化备注工单。

    pytest 直接跑在演示库上，每个用例都会创建「测试主体{时间戳}」「测试负面{N}」与
    上传 `posts.csv` / `errors.csv`，跑完不清理会让关键词列表与采集任务被噪音淹没。
    """
    from app.core.timeutil import now

    subject_ids = [
        row[0] for row in db.execute(
            select(MonitorSubject.id).where(
                MonitorSubject.word.like(f"{TEST_SUBJECT_PREFIX}%")
            )
        ).all()
    ]
    word_ids = [
        row[0] for row in db.execute(
            select(MonitorNegativeWord.id).where(
                MonitorNegativeWord.word.like(f"{TEST_NEGATIVE_PREFIX}%")
            )
        ).all()
    ]
    rule_rows = db.execute(
        select(MonitorKeywordRule.id).where(
            or_(
                MonitorKeywordRule.subject_id.in_(subject_ids or [0]),
                MonitorKeywordRule.negative_word_id.in_(word_ids or [0]),
            )
        )
    ).scalars().all()
    order_ids = [
        row[0] for row in db.execute(
            select(DispatchOrder.id).where(
                or_(*[DispatchOrder.remark.like(p) for p in TEST_REMARK_PATTERNS])
            )
        ).all()
    ]
    task_ids = [
        row[0] for row in db.execute(
            select(CollectTask.id).where(
                CollectTask.file_name.in_(TEST_IMPORT_FILES),
                CollectTask.deleted_at.is_(None),
            )
        ).all()
    ]
    whitelist_ids = [
        row[0] for row in db.execute(
            select(MonitorWhitelist.id).where(
                MonitorWhitelist.phrase.like("%测试%"),
                MonitorWhitelist.deleted_at.is_(None),
            )
        ).all()
    ]

    print("\n将清理 pytest 残留：")
    print(f"  测试主体 subject: {len(subject_ids)}")
    print(f"  测试负面词 negative_word: {len(word_ids)}")
    print(f"  关联关键词规则 rules: {len(rule_rows)}")
    print(f"  自动化备注工单 orders: {len(order_ids)}")
    print(f"  临时导入任务 collect_task: {len(task_ids)}")
    print(f"  白名单白条 whitelist: {len(whitelist_ids)}")

    if dry_run:
        return

    db.execute(delete(DispatchTimeline).where(DispatchTimeline.order_id.in_(order_ids or [0])))
    db.execute(delete(DispatchOrder).where(DispatchOrder.id.in_(order_ids or [0])))
    db.execute(delete(MonitorKeywordRule).where(MonitorKeywordRule.id.in_(rule_rows or [0])))
    db.execute(delete(MonitorNegativeWord).where(MonitorNegativeWord.id.in_(word_ids or [0])))
    db.execute(delete(MonitorSubject).where(MonitorSubject.id.in_(subject_ids or [0])))
    if whitelist_ids:
        db.execute(
            update(MonitorWhitelist)
            .where(MonitorWhitelist.id.in_(whitelist_ids))
            .values(deleted_at=now())
        )
    if task_ids:
        db.execute(
            update(CollectTask)
            .where(CollectTask.id.in_(task_ids))
            .values(deleted_at=now())
        )


def run(dry_run: bool, include_sample_import: bool = False,
        include_test_artifacts: bool = False) -> None:
    with SessionLocal() as db:
        generate_ids = [
            row[0]
            for row in db.execute(
                select(YuqingPost.id).where(YuqingPost.source_type == "generate")
            ).all()
        ]
        # 示例/测试导入：URL 固定为 example.com（pytest 夹具与 make_sample_history 产物），非真实来源
        sample_ids: list[int] = []
        if include_sample_import:
            sample_ids = [
                row[0]
                for row in db.execute(
                    select(YuqingPost.id).where(YuqingPost.url.like("https://example.com/%"))
                ).all()
            ]
        # 造数数据的 url 同样是 example.com，统计时按差集口径展示，避免重复计数
        sample_only = sorted(set(sample_ids) - set(generate_ids))
        post_ids = sorted({*generate_ids, *sample_ids})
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

        # 事件/传播/聚类只清「仅被待删舆情引用」的部分，避免误伤仍在库中的真实抓取数据
        event_ids = {
            row[0]
            for row in db.execute(
                select(YuqingPost.event_id).where(
                    YuqingPost.id.in_(post_ids or [0]), YuqingPost.event_id.is_not(None)
                )
            ).all()
        }
        if event_ids:
            kept_events = {
                row[0]
                for row in db.execute(
                    select(YuqingPost.event_id).where(
                        YuqingPost.event_id.in_(event_ids), YuqingPost.id.not_in(post_ids)
                    )
                ).all()
            }
            event_ids -= kept_events

        stats = {
            "模拟舆情 posts(generate)": len(generate_ids),
            "示例导入 posts(example.com)": len(sample_only),
            "待清理 posts 合计": len(post_ids),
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
            "传播节点 nodes": db.execute(
                select(func.count())
                .select_from(YuqingPropagationNode)
                .where(
                    or_(
                        YuqingPropagationNode.post_id.in_(post_ids or [0]),
                        YuqingPropagationNode.event_id.in_(event_ids or [""]),
                    )
                )
            ).scalar_one(),
            "传播边 edges": db.execute(
                select(func.count())
                .select_from(YuqingPropagationEdge)
                .where(YuqingPropagationEdge.event_id.in_(event_ids or [""]))
            ).scalar_one(),
            "事件 events": db.execute(
                select(func.count()).select_from(YuqingEvent).where(YuqingEvent.event_id.in_(event_ids or [""]))
            ).scalar_one(),
            "聚类簇 clusters": db.execute(
                select(func.count()).select_from(YuqingCluster).where(YuqingCluster.event_id.in_(event_ids or [""]))
            ).scalar_one(),
            "预聚合 stat_daily": db.execute(select(func.count()).select_from(YuqingStatDaily)).scalar_one(),
            "模拟任务 collect_task(generate)": db.execute(
                select(func.count()).select_from(CollectTask).where(CollectTask.type == "generate", CollectTask.deleted_at.is_(None))
            ).scalar_one(),
        }
        print("将清理以下数据：")
        for name, count in stats.items():
            print(f"  {name}: {count}")

        if include_test_artifacts:
            _purge_test_artifacts(db, dry_run)

        if dry_run:
            print("\n[dry-run] 未执行删除")
            return
        if not post_ids:
            if include_test_artifacts:
                db.commit()
                print("\n[OK] 没有模拟数据，已清理 pytest 残留")
            else:
                print("\n[OK] 没有模拟数据，无需清理")
            return

        db.execute(delete(YuqingPostTerm).where(YuqingPostTerm.post_id.in_(post_ids)))
        db.execute(delete(YuqingAnalysis).where(YuqingAnalysis.post_id.in_(post_ids)))
        db.execute(delete(YuqingFalsePositivePool).where(YuqingFalsePositivePool.post_id.in_(post_ids)))
        db.execute(delete(AlertSendLog).where(AlertSendLog.alert_id.in_(alert_ids or [0])))
        db.execute(delete(AlertRecord).where(AlertRecord.post_id.in_(post_ids)))
        db.execute(delete(DispatchTimeline).where(DispatchTimeline.order_id.in_(order_ids or [0])))
        db.execute(delete(DispatchOrder).where(DispatchOrder.post_id.in_(post_ids)))
        db.execute(
            delete(YuqingPropagationNode).where(
                or_(
                    YuqingPropagationNode.post_id.in_(post_ids),
                    YuqingPropagationNode.event_id.in_(event_ids or [""]),
                )
            )
        )
        db.execute(delete(YuqingPropagationEdge).where(YuqingPropagationEdge.event_id.in_(event_ids or [""])))
        db.execute(delete(YuqingCluster).where(YuqingCluster.event_id.in_(event_ids or [""])))
        db.execute(delete(YuqingEvent).where(YuqingEvent.event_id.in_(event_ids or [""])))
        # 预聚合为全局物化结果，删除后由调度器按剩余数据重新计算（约 5 分钟）
        db.execute(delete(YuqingStatDaily))
        db.execute(delete(YuqingPost).where(YuqingPost.id.in_(post_ids)))
        db.execute(
            update(CollectTask)
            .where(CollectTask.type == "generate", CollectTask.deleted_at.is_(None))
            .values(deleted_at=__import__("app.core.timeutil", fromlist=["now"]).now())
        )
        db.commit()
        print(
            f"\n[OK] 已清理 {len(post_ids)} 条模拟舆情及其衍生数据"
            f"（generate {len(generate_ids)} 条，示例导入 {len(sample_only)} 条；"
            "真实抓取数据不受影响）"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="清理模拟演示数据")
    parser.add_argument("--dry-run", action="store_true", help="只统计不删除")
    parser.add_argument(
        "--include-sample-import",
        action="store_true",
        help="同时清理 URL 为 example.com 的示例/测试导入数据（默认保留所有导入数据）",
    )
    parser.add_argument(
        "--include-test-artifacts",
        action="store_true",
        help="同时清理 pytest 残留：测试主体/测试负面词及其规则、临时导入任务、自动化备注工单",
    )
    args = parser.parse_args()
    setup_logging("INFO")
    validate_runtime_config()
    run(args.dry_run, args.include_sample_import, args.include_test_artifacts)


if __name__ == "__main__":
    main()
