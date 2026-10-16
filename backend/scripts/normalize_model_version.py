"""回填历史 `model_version`：把旧占位值 `llm` 归一为当前配置的实际模型名。

背景：v1.10 起 LLM 复核成功时 `yuqing_analysis.model_version` 记录真实模型名
（如 `deepseek-flash`），详情页据此写明「分析模型」；v1.10 之前只写占位值 `llm`，
界面无法体现具体模型。

用法：
    python scripts/normalize_model_version.py --dry-run   # 只统计不更新
    python scripts/normalize_model_version.py             # 实际回填

口径说明：
  - 仅更新 `model_version == 'llm'` 的行，`rule` / `rule-fallback` 与已是模型名的行不动；
  - 回填值取当前配置的 `DEEPSEEK_MODEL`（历史记录未逐条留痕，按当前配置推断）；
  - 如需按当时实际判定重算，请在「模型与灵敏度」页执行「批量重算分析」。
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap()

from sqlalchemy import func, select, update  # noqa: E402

from app.core.config import validate_runtime_config  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import YuqingAnalysis  # noqa: E402
from app.services import llm  # noqa: E402


def run(dry_run: bool) -> None:
    target = llm.format_model_version(None)
    with SessionLocal() as db:
        total = db.execute(
            select(func.count()).select_from(YuqingAnalysis).where(YuqingAnalysis.model_version == llm.MODEL_LLM)
        ).scalar_one()
        print(f"待回填：model_version='{llm.MODEL_LLM}' -> '{target}'，共 {total} 条")

        if dry_run:
            print("\n[dry-run] 未执行更新")
            return
        if not total:
            print("\n[OK] 没有需要回填的历史记录")
            return

        db.execute(
            update(YuqingAnalysis)
            .where(YuqingAnalysis.model_version == llm.MODEL_LLM)
            .values(model_version=target)
        )
        db.commit()
        print(f"\n[OK] 已回填 {total} 条分析记录的 model_version 为 '{target}'")


def main() -> None:
    parser = argparse.ArgumentParser(description="回填历史 model_version 占位值")
    parser.add_argument("--dry-run", action="store_true", help="只统计不更新")
    args = parser.parse_args()
    setup_logging("INFO")
    validate_runtime_config()
    run(args.dry_run)


if __name__ == "__main__":
    main()
