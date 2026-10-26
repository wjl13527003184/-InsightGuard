"""对「只跑过规则、没做语义复核」的存量舆情补跑 LLM 复核（v1.28）。

背景：批量入库有 LLM 额度（`INGEST_LLM_MAX_PER_TASK`，默认 5 条/任务），额度用完的
条目 `model_version` 为 `rule`，它们的负面判定**只有关键词**，于是「最豪华宿舍曝光啦」
这种褒义宣传会停在「轻微抱怨」，而「曝光/投诉」本来就语境依赖。

    python scripts/rerun_analysis.py --dry-run       # 先看有多少条
    python scripts/rerun_analysis.py --limit 20      # 补跑最近 20 条
    python scripts/rerun_analysis.py                 # 全部

只处理 `rule` / `rule-fallback` 的条目；已由 LLM 复核过的不重复花钱。
"""
from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap()

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import YuqingAnalysis, YuqingPost  # noqa: E402
from app.services import analysis_service, post_service  # noqa: E402

RULE_ONLY = ("rule", "rule-fallback")


def main() -> None:
    parser = argparse.ArgumentParser(description="给规则判定的存量舆情补跑 LLM 语义复核")
    parser.add_argument("--dry-run", action="store_true", help="只统计，不调用 LLM")
    parser.add_argument("--limit", type=int, default=0, help="只处理最近 N 条（0 = 全部）")
    args = parser.parse_args()

    setup_logging("INFO")
    if not settings.llm_enabled:
        print("[SKIP] 未配置 DEEPSEEK_API_KEY，无法做语义复核")
        return

    with SessionLocal() as db:
        stmt = (
            select(YuqingPost.id)
            .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
            .where(
                YuqingPost.deleted_at.is_(None),
                YuqingAnalysis.model_version.in_(RULE_ONLY),
            )
            .order_by(YuqingPost.id.desc())
        )
        if args.limit > 0:
            stmt = stmt.limit(args.limit)
        post_ids = db.execute(stmt).scalars().all()
        print(f"待补跑语义复核：{len(post_ids)} 条")

        if args.dry_run:
            for post_id in post_ids:
                post = db.get(YuqingPost, post_id)
                print(f"  #{post_id} {(post.title or '')[:40]}")
            print("[DRY-RUN] 未调用模型")
            return

        changed = 0
        for post_id in post_ids:
            before = db.execute(
                select(YuqingAnalysis).where(YuqingAnalysis.post_id == post_id)
            ).scalar_one()
            before_negative = not analysis_service.is_non_negative(before)
            payload = post_service.reanalyze(db, post_id, use_llm=True)
            after_negative = bool(payload.get("isNegative", True))
            if before_negative != after_negative:
                changed += 1
            post = db.get(YuqingPost, post_id)
            print(
                f"  #{post_id} 风险 {before.risk_score}→{payload.get('riskScore')} | "
                f"{before.negative_level}→{payload.get('negativeLevel')} | "
                f"非负面 {not before_negative}→{not after_negative} | "
                f"模型 {payload.get('modelVersion')} | {(post.title or '')[:28]}"
            )
        db.commit()
        print(f"[DONE] 处理 {len(post_ids)} 条，语义结论翻转 {changed} 条")


if __name__ == "__main__":
    main()
