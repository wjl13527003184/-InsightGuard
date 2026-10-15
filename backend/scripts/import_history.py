"""导入历史舆情 Excel 并输出验证摘要（入库数 / 过滤数 / 预警数 / 风险分布）。

用法：
    python scripts/import_history.py --file data/baiyun_history_sample.xlsx
    python scripts/import_history.py --file data/baiyun_history_sample.xlsx --dry-run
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

from sqlalchemy import func, select  # noqa: E402

from app.core.config import validate_runtime_config  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import AlertRecord, YuqingAnalysis, YuqingPost  # noqa: E402
from app.services import collect_service  # noqa: E402
from app.services.matcher import invalidate_matcher  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="导入历史舆情 Excel")
    parser.add_argument("--file", required=True, help="Excel / CSV 文件路径")
    parser.add_argument("--dry-run", action="store_true", help="仅校验不入库")
    args = parser.parse_args()

    file_path = Path(args.file)
    if not file_path.is_absolute():
        file_path = BACKEND_DIR / file_path
    if not file_path.exists():
        print(f"[FAIL] 文件不存在：{file_path}")
        sys.exit(1)

    setup_logging("INFO")
    validate_runtime_config()
    invalidate_matcher()

    with SessionLocal() as db:
        task = collect_service.create_import_task(
            db,
            file_bytes=file_path.read_bytes(),
            file_name=file_path.name,
            field_mapping=None,
            operator_id=None,
            dry_run=args.dry_run,
        )
        info = collect_service.task_to_dict(task)
        if not args.dry_run:
            db.refresh(task)
            info = collect_service.task_to_dict(task)

    print("\n========== 导入结果 ==========")
    print(f"任务 ID      : {info['id']}")
    print(f"状态         : {info['status']}")
    print(f"总行数       : {info['total']}")
    print(f"入库成功     : {info['success']}")
    print(f"未命中过滤   : {info['unmatched']}（含正面行与噪声行，符合预期）")
    print(f"重复/失败    : dup={info['duplicated']} failed={info['failed']}")
    print(f"触发预警     : {info['alerts']}")
    for err in info["errorDetail"][:5]:
        print(f"  行错误 row={err['row']} col={err['column']} reason={err['reason']}")

    if not args.dry_run and info["success"]:
        with SessionLocal() as db:
            post_ids = select(YuqingPost.id).where(YuqingPost.source_type == "import")
            levels = db.execute(
                select(YuqingAnalysis.negative_level, func.count())
                .where(YuqingAnalysis.post_id.in_(post_ids))
                .group_by(YuqingAnalysis.negative_level)
            ).all()
            alerts = db.execute(
                select(AlertRecord.level, func.count())
                .where(AlertRecord.post_id.in_(post_ids))
                .group_by(AlertRecord.level)
            ).all()
            top = db.execute(
                select(YuqingAnalysis.risk_score, YuqingAnalysis.negative_summary)
                .where(YuqingAnalysis.post_id.in_(post_ids))
                .order_by(YuqingAnalysis.risk_score.desc())
                .limit(5)
            ).all()

        print("\n========== 打分验证（本次导入） ==========")
        print("负面等级分布：", dict(levels))
        print("预警分级分布：", dict(alerts))
        print("风险分 Top5：")
        for score, summary in top:
            print(f"  {score:>3} 分 | {(summary or '')[:50]}")


if __name__ == "__main__":
    main()
