"""微博 Cookie 有效性探测（v1.12，只读、无副作用）。

用途：适配器落地前先确认 backend/.env 的 WEIBO_COOKIE 是否有效，避免白写解析逻辑。

    python scripts/probe_weibo_cookie.py
    python scripts/probe_weibo_cookie.py --keyword 广东白云学院

判读：
    card-wrap > 0 且卡片数 > 0   → Cookie 有效，可走 s.weibo.com 网页搜索结果
    login_wall=True              → Cookie 已失效，需重新导出
    风控提示                     → 降低频率或稍后重试
注意：脚本不打印 Cookie 明文，只打印指纹与长度。
"""

from __future__ import annotations

import argparse

from _bootstrap import bootstrap

bootstrap()

import requests  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services.adapters.weibo import PC_UA, parse_search_page  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="微博 Cookie 有效性探测")
    parser.add_argument("--keyword", default=settings.COLLECT_KEYWORD, help="探测关键词")
    args = parser.parse_args()

    cookie = settings.WEIBO_COOKIE.strip()
    if not cookie:
        raise SystemExit("未配置 WEIBO_COOKIE，请先在 backend/.env 填写")
    print(f"cookie 指纹：{cookie[:6]}***（长度 {len(cookie)}）")
    print(f"[CHECK] SUB={'SUB=' in cookie} SUBP={'SUBP=' in cookie}")

    session = requests.Session()
    session.headers.update({
        "User-Agent": PC_UA,
        "Referer": "https://weibo.com/",
        "Cookie": cookie,
    })
    resp = session.get(
        "https://s.weibo.com/weibo",
        params={"q": args.keyword, "Refer": "g", "page": 1},
        timeout=20,
        allow_redirects=False,
    )
    resp.encoding = "utf-8"
    html = resp.text or ""
    cards = parse_search_page(html)
    login_wall = not cards and ("passport.weibo.com" in html or "登录/注册" in html)
    print(f"[WEB] status={resp.status_code} card_wrap={html.count('card-wrap')} "
          f"parsed={len(cards)} login_wall={login_wall}")
    if cards:
        first = cards[0]
        print(f"[SAMPLE] author={first['author']} time={first['publish_time']} "
              f"likes={first['likes']} comments={first['comments']} shares={first['shares']}")
        print(f"[SAMPLE] content={first['content'][:80]}")


if __name__ == "__main__":
    main()
