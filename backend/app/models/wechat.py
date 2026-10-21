"""微信信源域模型（v1.18）：公众号账号清单。

设计口径：
  - 公众号账号**不是舆情内容**（无负面词、无发布时间），落 `yuqing_post` 会被
    「主体词 + 负面词」规则全部过滤，且污染负面舆情统计，因此单独建表；
  - 本表是「定向采集信源清单」：由搜一搜/公众号搜索发现，后续可作为
    `params_json.accounts` 指定只抓这些号的近期文章；
  - `biz` 为公众号唯一标识（`__biz`），按其幂等 upsert。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, SmallInteger, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, EntityMixin


class WechatAccount(EntityMixin, Base):
    """公众号账号（信源清单，非舆情条目）。"""

    __tablename__ = "wechat_account"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    biz: Mapped[str] = mapped_column(String(128), nullable=False, comment="公众号唯一标识 __biz")
    name: Mapped[str] = mapped_column(String(128), nullable=False, default="", comment="公众号名称")
    alias: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="微信号")
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="功能介绍")
    principal: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="认证主体")
    source_keyword: Mapped[str | None] = mapped_column(
        String(128), nullable=True, comment="发现该账号的搜索词"
    )
    last_article_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="最近发文时间（搜索页可见的近似值）"
    )
    is_enabled: Mapped[int] = mapped_column(
        SmallInteger, default=1, server_default=text("1"), nullable=False, comment="是否启用定向采集"
    )

    __table_args__ = (UniqueConstraint("biz", name="uk_wechat_account_biz"),)
