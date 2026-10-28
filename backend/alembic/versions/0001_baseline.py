"""baseline：v1.34 既有 schema

Revision ID: 0001_baseline
Revises: 无
Create Date: 2026-10-28

背景：v1.33 之前，表结构由 `scripts/init_db.py` 的全量 `create_all()` 加 17 个
手写 `migrate_*` 脚本维护（`requirements.txt` 声明了 alembic 但从未落地），
现网与代码的 schema 漂移无法自动发现。

本 revision 的作用是**建立版本基线**：
- 已有库：`python -m alembic stamp 0001_baseline`（只写版本号，不动表）；
- 全新库：`python -m alembic upgrade head`（按当前模型元数据建表，checkfirst 保证幂等）。

此后任何表结构变更都必须新增 revision（`alembic revision -m "..."`），
`create_all()` 只保留在 `init_db.py` 的「一键演示环境」路径中。
"""

from __future__ import annotations

import app.models  # noqa: F401  导入以注册全部表元数据
from alembic import op
from app.db.base import Base

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """以当前模型元数据建表；已存在的表与索引不会被重建。"""
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    """基线不回滚：自动 drop 全部业务表的风险远大于收益，需要时人工处理。"""
    return None
