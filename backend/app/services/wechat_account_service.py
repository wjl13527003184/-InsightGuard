"""公众号账号信源服务（v1.18）：幂等 upsert `wechat_account`。

为什么单独一层：适配器只做「抓取 + 归一」，不碰数据库（便于离线单测与复用）；
账号落库由本模块统一处理，`collect_service` 在采集结束后调用。

幂等口径：
  - 以 `biz` 为唯一键（搜索结果拿不到 `__biz` 时用 `name:<账号名>` 占位）；
  - 已存在则只覆盖非空字段，避免本次解析失败把上次的真实信息擦掉；
  - 软删除的行在再次发现时恢复（`deleted_at=NULL`），不新建重复行。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.wechat import WechatAccount

logger = get_logger(__name__)

#: 允许被新值覆盖的字段（biz 是唯一键，不参与更新）
_UPDATE_FIELDS = ("name", "alias", "description", "principal", "source_keyword", "last_article_at")
#: 单次 IN 探测的分片大小
_PROBE_CHUNK = 200


def upsert_accounts(db: Session, rows: list[dict[str, Any]]) -> int:
    """批量 upsert 账号信源，返回写入/更新的行数。空 biz 的行直接跳过。"""
    if not rows:
        return 0

    biz_list = [str(row.get("biz") or "").strip() for row in rows]
    biz_list = [biz for biz in biz_list if biz]
    existing: dict[str, WechatAccount] = {}
    for start in range(0, len(biz_list), _PROBE_CHUNK):
        chunk = biz_list[start:start + _PROBE_CHUNK]
        for entity in db.execute(
            select(WechatAccount).where(WechatAccount.biz.in_(chunk))
        ).scalars():
            existing[entity.biz] = entity

    saved = 0
    for row in rows:
        biz = str(row.get("biz") or "").strip()
        if not biz:
            continue
        entity = existing.get(biz)
        if entity is None:
            entity = WechatAccount(biz=biz[:128], name=str(row.get("name") or "")[:128])
            db.add(entity)
            existing[biz] = entity
        if entity.deleted_at is not None:
            entity.deleted_at = None
        for field in _UPDATE_FIELDS:
            value = row.get(field)
            if value:
                setattr(entity, field, value)
        saved += 1

    db.commit()
    logger.info(
        "公众号信源写入完成",
        extra={"accounts": saved, "adapter": "wechat_mp"},
    )
    return saved
