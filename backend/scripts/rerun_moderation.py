"""对存量舆情重新跑一遍内容审核（v1.27，幂等）。

用途：审核规则/词表/变体别名更新后，把已经入库的历史数据按**当前规则**重新判定，
       避免「老数据用老规则、新数据用新规则」的口径分裂。

    python scripts/rerun_moderation.py --dry-run     # 先看会怎么变，不动库
    python scripts/rerun_moderation.py               # 执行
    python scripts/rerun_moderation.py --limit 100   # 只处理最近 100 条

做什么：
  1. 用当前规则重新匹配「标题 / 正文 / 评论」三通道（含归一化与变体）；
  2. 结合已有语义复核结论（`isNegative`）重新判定 pass / review / block；
  3. 写回 `moderation_conclusion` / `review_status`；
  4. 结论有变化或该条尚无流水时，补一条 `moderation_log`（reason 前缀「重新审核」）；
  5. 新判为 block / review 的，撤回其已发出的预警（未复核内容不应继续对外挂着），
     并对 block 清理倒排索引（冻结内容不再被检索命中）。

不做什么：不重新调用 LLM、不重算风险分、不改事件聚合（事件是增量累计的，
回溯重算成本高且会让历史看板跳变），因此 `block` 只影响统计口径与检索。
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap()

from sqlalchemy import delete, func, select  # noqa: E402

from app.core.logging import setup_logging  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import ModerationLog, YuqingAnalysis, YuqingPost, YuqingPostTerm  # noqa: E402
from app.services import alert_service, moderation_service, search_service  # noqa: E402
from app.services.matcher import KeywordMatcher  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="对存量舆情重新执行内容审核")
    parser.add_argument("--dry-run", action="store_true", help="只打印结论变化，不写库")
    parser.add_argument("--limit", type=int, default=0, help="只处理最近 N 条（0 = 全部）")
    args = parser.parse_args()

    setup_logging("INFO")
    with SessionLocal() as db:
        matcher = KeywordMatcher.build(db)
        rule_version = matcher.fingerprint()

        stmt = select(YuqingPost).where(YuqingPost.deleted_at.is_(None)).order_by(YuqingPost.id.desc())
        if args.limit > 0:
            stmt = stmt.limit(args.limit)
        posts = db.execute(stmt).scalars().all()

        summary = {
            "total": len(posts), "pass": 0, "review": 0, "block": 0,
            "changed": 0, "logs": 0, "unfrozen": 0,
        }
        changes: list[str] = []

        for post in posts:
            analysis = db.execute(
                select(YuqingAnalysis).where(YuqingAnalysis.post_id == post.id)
            ).scalar_one_or_none()
            if analysis is None:
                continue

            llm_negative = bool((analysis.risk_dimension_json or {}).get("isNegative", True))
            match = matcher.match(post.title, post.content, post.comments_text)
            decision = moderation_service.evaluate(match, llm_negative=llm_negative, db=db)

            old_conclusion = post.moderation_conclusion or "pass"
            old_review = post.review_status or "none"
            new_review = (
                moderation_service.REVIEW_PENDING
                if decision.needs_human
                else moderation_service.REVIEW_NONE
            )
            summary[decision.conclusion] += 1
            changed = old_conclusion != decision.conclusion or old_review != new_review
            if changed:
                summary["changed"] += 1
                changes.append(
                    f"  #{post.id} {old_conclusion}/{old_review} → "
                    f"{decision.conclusion}/{new_review} | 权重 {decision.weight:.2f} | "
                    f"命中 {','.join(match.matched_words) or '无'} | {(post.title or '')[:26]}"
                )

            log_count = db.execute(
                select(func.count()).select_from(ModerationLog).where(ModerationLog.post_id == post.id)
            ).scalar_one()

            if args.dry_run:
                continue

            post.moderation_conclusion = decision.conclusion
            post.review_status = new_review

            if decision.conclusion == moderation_service.BLOCK:
                # 冻结：撤掉已发出的预警 + 清倒排，避免继续被检索到
                alert_service.revoke_by_post(db, post.id, "内容审核判定为冻结拦截（重新审核）")
                db.execute(delete(YuqingPostTerm).where(YuqingPostTerm.post_id == post.id))
            elif decision.conclusion == moderation_service.REVIEW and changed:
                alert_service.revoke_by_post(db, post.id, "内容审核挂起待复核（重新审核）")
            if old_conclusion == moderation_service.BLOCK and decision.conclusion != moderation_service.BLOCK:
                # 解冻：之前冻结时清掉的倒排要补回来，否则搜索永远搜不到这条
                summary["unfrozen"] += 1

            if changed or log_count == 0:
                moderation_service.record(
                    db,
                    post=post,
                    match=match,
                    decision=decision,
                    title=post.title,
                    content=post.content,
                    comments=post.comments_text,
                    risk_score=analysis.risk_score,
                    llm_model=analysis.model_version,
                    rule_version=rule_version,
                ).reason = f"重新审核：{decision.reason}"[:250]
                summary["logs"] += 1

        if not args.dry_run:
            db.flush()
            if summary["unfrozen"]:
                # 为解冻条目（以及任何缺倒排的历史数据）补写分词表
                rebuilt = search_service.rebuild_index(db, limit=500)
                print(f"倒排补写：{rebuilt}")
            db.commit()

        print(f"规则指纹：{rule_version}")
        if changes:
            print("结论变化：")
            print("\n".join(changes))
        print(
            "汇总："
            f"总数 {summary['total']} / pass {summary['pass']} / review {summary['review']} / "
            f"block {summary['block']} / 变化 {summary['changed']} / 新增流水 {summary['logs']}"
        )
        if args.dry_run:
            print("[DRY-RUN] 未做任何修改")
        else:
            print("[DONE] 已提交；请刷新「内容审核」页查看待复核队列")


if __name__ == "__main__":
    main()
