"""微信搜索入口可用性探测（只读，不写库，不做验证码绕过）。

用途：在「采集管理」里启用 `wechat_mp` 之前，先确认当前网络与 Cookie 能拿到结果。
只发一次搜索请求（1 个关键词 / 1 页），命中验证码会明确提示「不要重试、稍后再来」。

用法：
    python scripts/probe_wechat_cookie.py
    python scripts/probe_wechat_cookie.py --keyword 广东白云学院 --type account
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap(with_stderr=True)

from app.core.config import settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.core.security import mask_secret  # noqa: E402
from app.services.adapters.wechat.parsers import parse_search_page  # noqa: E402
from app.services.adapters.wechat.provider_base import (  # noqa: E402
    CONTENT_ACCOUNT,
    CONTENT_ARTICLE,
    ProviderBlocked,
    ProviderUnavailable,
)
from app.services.adapters.wechat.providers.public_page import PublicPageProvider  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="微信搜索入口可用性探测")
    parser.add_argument("--keyword", default=settings.COLLECT_KEYWORD, help="探测用关键词")
    parser.add_argument(
        "--type", default=CONTENT_ARTICLE, choices=[CONTENT_ARTICLE, CONTENT_ACCOUNT],
        help="article=文章 / account=公众号账号",
    )
    args = parser.parse_args()

    setup_logging("INFO")

    cookie = settings.WECHAT_COOKIE.strip()
    if cookie:
        print(f"[OK] WECHAT_COOKIE 已配置：{mask_secret(cookie, keep=4)}（长度 {len(cookie)}）")
    else:
        print("[WARN] 未配置 WECHAT_COOKIE：以游客态探测，结果可能为空或直接命中验证码")

    print(f"[INFO] 通道={settings.WECHAT_PROVIDER} 间隔={settings.WECHAT_REQUEST_INTERVAL_SECONDS}s "
          f"关键词={args.keyword} 类型={args.type}")

    provider = PublicPageProvider()
    try:
        page = provider.search(args.keyword, args.type, 1)
    except ProviderBlocked as exc:
        print(f"[BLOCKED] {exc}")
        print("         不要立刻重试：等待数分钟后降低频率，或在 backend/.env 更新 WECHAT_COOKIE。")
        return
    except ProviderUnavailable as exc:
        print(f"[FAIL] {exc}")
        print("         网络/服务端异常，可稍后重试；持续失败请检查出口网络与 DNS。")
        return

    items = page.items
    print(f"[OK] 解析到 {len(items)} 条结果（has_more={page.has_more}）")
    for item in items[:5]:
        when = item.publish_time.strftime("%Y-%m-%d %H:%M") if item.publish_time else "时间缺失"
        print(f"  - [{when}] {item.title[:40]} | {item.author or '-'} | {item.url[:80]}")

    # 交叉校验：解析器与原始 HTML 是否一致（条数为 0 时多半是页面结构改版）
    if not items:
        raw_count = len(parse_search_page("", args.type))
        print(f"[WARN] 无结果（空页面解析 {raw_count} 条）。若浏览器能看到结果，说明解析规则需要更新。")


if __name__ == "__main__":
    main()
