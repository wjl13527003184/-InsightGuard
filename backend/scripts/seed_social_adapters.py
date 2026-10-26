"""社交平台采集适配器登记脚本（幂等，v1.18）。

用途：
    python scripts/seed_social_adapters.py             # 登记适配器（微信默认停用）
    python scripts/seed_social_adapters.py --dry-run   # 只查看将执行的动作

动作：
  1. 登记真实适配器行：
     - `weibo`（app.services.adapters.weibo:WeiboAdapter，cron `*/60 * * * *`，默认启用）；
     - `wechat_mp`（app.services.adapters.wechat:WeChatAdapter，cron `*/30 * * * *`，
       **默认停用**——搜狗入口对频率敏感，需先配 Cookie 并实测后再手动开启）；
  2. 已有该行时只补齐 adapter_class / cron，不改动运维侧的启用状态；
  3. 软删除 init_db 预置的占位行，避免「采集管理」出现重复条目；
  4. 打印微信/微博 Cookie 配置状态（脱敏），未配置时给出提示。
执行完成后调用 invalidate_matcher() 使运行中服务重新加载匹配器。
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap()

from decimal import Decimal  # noqa: E402

from sqlalchemy import select  # noqa: E402

from app.core.config import settings, validate_runtime_config  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import CollectAdapter, YuqingSource  # noqa: E402
from app.services.matcher import invalidate_matcher  # noqa: E402

#: 已实现的社交平台适配器（code, name, class, cron, 是否默认启用）
REAL_ADAPTERS: list[tuple[str, str, str, str, bool]] = [
    ("weibo", "微博公开搜索适配器", "app.services.adapters.weibo:WeiboAdapter", "*/60 * * * *", True),
    (
        "wechat_mp",
        "微信公众号文章适配器",
        "app.services.adapters.wechat:WeChatAdapter",
        "*/30 * * * *",
        False,
    ),
    (
        "zhihu",
        "知乎问答发现适配器",
        "app.services.adapters.zhihu:ZhihuAdapter",
        "0 */6 * * *",
        False,
    ),
]

#: 新入口需要补的平台字典（与已有平台同源的不要重复登记，避免同一来源出现两行）
SOURCES: list[tuple[str, str, str, float]] = [
    ("zhihu", "知乎", "forum", 1.2),
]

#: 需要清理的历史占位行（init_db 预置，已被真实适配器取代，留着会让「采集管理」出现重复条目）
#: `xhs_adapter` / `campus_import` 保留：小红书尚未实现真实抓取，校园墙由导入任务驱动
LEGACY_PLACEHOLDERS: list[str] = ["weibo_adapter", "tieba_adapter", "wechat_adapter", "weixin_adapter"]

NOTE = "登录态低频抓取公开搜索结果；Cookie 失效会标记 failed，负面过滤由关键词匹配完成"
WECHAT_NOTE = "公开页低频抓取公众号文章与账号；命中验证码即熔断并标记 failed，不做验证码绕过"
ZHIHU_NOTE = "搜索引擎 site: 发现 + 摘要降级；未登录问答页返回 403，不补全正文、不做签名破解"


def seed(db, dry_run: bool) -> None:
    # 1. 真实适配器登记
    for code, name, cls, cron, enabled in REAL_ADAPTERS:
        row = db.execute(
            select(CollectAdapter).where(
                CollectAdapter.code == code, CollectAdapter.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if row is None:
            if not dry_run:
                db.add(
                    CollectAdapter(
                        name=name, code=code, adapter_class=cls, cron_expr=cron,
                        is_enabled=1 if enabled else 0,
                        note=(
                            WECHAT_NOTE if code == "wechat_mp"
                            else ZHIHU_NOTE if code == "zhihu"
                            else NOTE
                        ),
                    )
                )
            state = "启用" if enabled else "停用"
            print(f"[OK] 适配器登记：{code}（{cls}，cron {cron}，默认{state}）")
        else:
            changed = []
            if row.adapter_class != cls:
                if not dry_run:
                    row.adapter_class = cls
                changed.append(f"adapter_class→{cls}")
            if row.cron_expr != cron:
                if not dry_run:
                    row.cron_expr = cron
                changed.append(f"cron→{cron}")
            print(f"[OK] 适配器已存在：{code}" + (f"，已更新 {', '.join(changed)}" if changed else "，无需变更"))

    # 2. 清理占位行
    for legacy in LEGACY_PLACEHOLDERS:
        rows = db.execute(
            select(CollectAdapter).where(
                CollectAdapter.code == legacy, CollectAdapter.deleted_at.is_(None)
            )
        ).scalars().all()
        if not rows:
            print(f"[OK] 占位行 {legacy} 不存在，跳过")
            continue
        from app.core.timeutil import now

        for row in rows:
            if not dry_run:
                row.deleted_at = now()
            print(f"[OK] 已软删除占位适配器：{legacy}({row.name})")

    # 3. 平台字典（新入口若复用已有平台则不重复登记，保证「同源归一类」）
    for code, name, type_, weight in SOURCES:
        row = db.execute(
            select(YuqingSource).where(
                YuqingSource.code == code, YuqingSource.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if row is not None:
            print(f"[OK] 平台字典已存在：{name}({code})")
            continue
        if not dry_run:
            db.add(YuqingSource(
                name=name, code=code, type=type_, weight=Decimal(str(weight)), is_enabled=1,
            ))
        print(f"[OK] 平台字典新增：{name}({code})，权重 {weight}")

    if not dry_run:
        db.commit()
        invalidate_matcher()
        print("[OK] 已提交并通知运行中服务重载匹配器")


def main() -> None:
    parser = argparse.ArgumentParser(description="社交平台采集适配器登记")
    parser.add_argument("--dry-run", action="store_true", help="只打印将执行的动作")
    args = parser.parse_args()

    setup_logging("INFO")
    validate_runtime_config()

    cookie = settings.WEIBO_COOKIE.strip()
    if cookie:
        print(f"[OK] WEIBO_COOKIE 已配置：{cookie[:6]}***（长度 {len(cookie)}）")
    else:
        print("[WARN] 未配置 WEIBO_COOKIE：适配器可登记但采集会告警返回空，"
              "请在 backend/.env 填入浏览器登录后的完整 Cookie")

    wechat_cookie = settings.WECHAT_COOKIE.strip()
    if wechat_cookie:
        print(f"[OK] WECHAT_COOKIE 已配置：{wechat_cookie[:6]}***（长度 {len(wechat_cookie)}）")
    else:
        print("[WARN] 未配置 WECHAT_COOKIE：微信适配器将以游客态采集（结果更少、更易触发验证码）")

    with SessionLocal() as db:
        seed(db, args.dry_run)
    print(f"\n[DONE] 数据库：{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")


if __name__ == "__main__":
    main()
