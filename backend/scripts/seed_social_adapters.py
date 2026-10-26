"""采集适配器同步脚本（幂等，v1.24）。

用途：
    python scripts/seed_social_adapters.py             # 登记 + 清理占位行 + 同步排期
    python scripts/seed_social_adapters.py --dry-run   # 只查看将执行的动作

动作：
  1. 登记真实适配器行：
     - `weibo`（app.services.adapters.weibo:WeiboAdapter，默认启用）；
     - `wechat_mp`（app.services.adapters.wechat:WeChatAdapter，**默认停用**——搜狗入口
       对频率敏感，需先配 Cookie 并实测后再手动开启）；
     - `zhihu`（app.services.adapters.zhihu:ZhihuAdapter，**默认停用**）；
  2. 已有该行时只补齐 adapter_class，不改动运维侧的启用状态；
  3. 软删除所有「未注册」行——未注册 = 代码里没有对应适配器实现（不在
     `register_all()` 的返回值内），即前端只能看不能跑的占位条目，例如历史预置的
     `xhs_adapter` / `campus_import` / `weibo_adapter` / `tieba_adapter`。
     以代码注册表为唯一口径，不再手工维护占位白名单，后续新增占位行也不会漏；
  4. 把所有未删除行的 cron_expr 对齐到排期唯一口径
     `app/services/adapters/schedule.py`（整点一轮、每 10 分钟一个槽位，互不重叠）；
  5. 打印微信/微博 Cookie 配置状态（脱敏），未配置时给出提示。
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
from app.core.timeutil import now  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import CollectAdapter, YuqingSource  # noqa: E402
from app.services.adapters import register_all  # noqa: E402
from app.services.adapters.schedule import ADAPTER_SCHEDULE  # noqa: E402
from app.services.matcher import invalidate_matcher  # noqa: E402

#: 已实现的社交平台适配器（code, name, class, 是否默认启用）；cron 统一取 ADAPTER_SCHEDULE
REAL_ADAPTERS: list[tuple[str, str, str, bool]] = [
    ("weibo", "微博公开搜索适配器", "app.services.adapters.weibo:WeiboAdapter", True),
    (
        "wechat_mp",
        "微信公众号文章适配器",
        "app.services.adapters.wechat:WeChatAdapter",
        False,
    ),
    (
        "zhihu",
        "知乎问答发现适配器",
        "app.services.adapters.zhihu:ZhihuAdapter",
        False,
    ),
]

#: 新入口需要补的平台字典（与已有平台同源的不要重复登记，避免同一来源出现两行）
SOURCES: list[tuple[str, str, str, float]] = [
    ("zhihu", "知乎", "forum", 1.2),
]

NOTE = "登录态低频抓取公开搜索结果；Cookie 失效会标记 failed，负面过滤由关键词匹配完成"
WECHAT_NOTE = "公开页低频抓取公众号文章与账号；命中验证码即熔断并标记 failed，不做验证码绕过"
ZHIHU_NOTE = "搜索引擎 site: 发现 + 摘要降级；未登录问答页返回 403，不补全正文、不做签名破解"


def register_real(db, dry_run: bool) -> None:
    """登记/补齐真实适配器行（不动运维侧的启用状态）。"""
    for code, name, cls, enabled in REAL_ADAPTERS:
        cron = ADAPTER_SCHEDULE.get(code, "")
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
            if row.adapter_class != cls:
                if not dry_run:
                    row.adapter_class = cls
                print(f"[OK] 适配器已存在：{code}，已更新 adapter_class→{cls}")
            else:
                print(f"[OK] 适配器已存在：{code}，无需变更")


def purge_unregistered(db, dry_run: bool) -> None:
    """软删除所有「未注册」的适配器行（占位条目清退）。

    未注册 = `register_all()` 之外，即前端「立即采集」不可用、只能看不能跑的条目。
    这些行的 adapter_class 指向已不存在的模块，留着只会在采集管理里制造噪音。
    """
    allowed = set(register_all())
    rows = db.execute(
        select(CollectAdapter).where(CollectAdapter.deleted_at.is_(None))
    ).scalars().all()
    removed = 0
    for row in rows:
        if row.code in allowed:
            continue
        if not dry_run:
            row.deleted_at = now()
        removed += 1
        print(f"[OK] 已软删除占位适配器：{row.code}（{row.name}）")
    if not removed:
        print("[OK] 无未注册的占位适配器行，跳过")


def sync_schedule(db, dry_run: bool) -> None:
    """把所有未删除行的 cron 对齐到统一排期（串行错峰，互不重叠）。"""
    rows = db.execute(
        select(CollectAdapter).where(CollectAdapter.deleted_at.is_(None))
    ).scalars().all()
    for row in rows:
        target = ADAPTER_SCHEDULE.get(row.code)
        if not target or row.cron_expr == target:
            continue
        old = row.cron_expr or "手动"
        if not dry_run:
            row.cron_expr = target
        print(f"[OK] 排期同步：{row.code}  {old} → {target}")


def seed(db, dry_run: bool) -> None:
    # 1. 真实适配器登记
    register_real(db, dry_run)

    # 2. 清理占位行（未注册 = 代码里没有实现）
    purge_unregistered(db, dry_run)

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

    # 4. 排期同步（放在最后：先把占位行清掉，避免对将删除的行刷 cron）
    sync_schedule(db, dry_run)

    if not dry_run:
        db.commit()
        invalidate_matcher()
        print("[OK] 已提交并通知运行中服务重载匹配器")


def main() -> None:
    parser = argparse.ArgumentParser(description="采集适配器登记、占位清退与排期同步")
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
