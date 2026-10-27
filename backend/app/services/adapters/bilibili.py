"""B站公开搜索适配器：web 搜索接口 + WBI 签名（FR-006 v1.6）。

接口：GET https://api.bilibili.com/x/web-interface/wbi/search/type?search_type=video
需要 WBI 签名（w_rid/wts），签名密钥来自 nav 接口（无需登录），本地缓存 1 天。
未登录只能拿到第一页左右的结果且数据可能受限，可在 .env 配置 BILIBILI_COOKIE 提升。
"""

from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

from app.core.config import settings
from app.core.logging import get_logger
from app.services import cookie_store_service as cookie_store
from app.services.adapters.base import BaseAdapter, clean_html

logger = get_logger(__name__)

# WBI 混淆表（B站公开约定，来源社区逆向，长期稳定）
_MIXIN_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
    33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40, 61,
    26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36,
    20, 34, 44, 52,
]

SEARCH_URL = "https://api.bilibili.com/x/web-interface/wbi/search/type"
NAV_URL = "https://api.bilibili.com/x/web-interface/nav"
VIEW_URL = "https://api.bilibili.com/x/web-interface/view"
#: 评论区（wbi 版，与搜索同一套签名算法，官方公开接口）
REPLY_URL = "https://api.bilibili.com/x/v2/reply/wbi/main"
WBI_KEY_TTL = 86400
#: 从 arcurl 里取 BV 号（详情接口只需要 bvid）
_BV_RE = re.compile(r"/video/(BV[0-9A-Za-z]{10})")
#: 实测搜索结果里的 arcurl 用的是 av 号，view 接口同样接受 aid
_AV_RE = re.compile(r"/video/av(\d+)")


class BilibiliAdapter(BaseAdapter):
    code = "bilibili"
    name = "B站"

    _wbi_key: tuple[str, str] | None = None
    _wbi_key_at: float = 0.0

    def __init__(self) -> None:
        super().__init__()
        self.session.headers.update({
            "Referer": "https://search.bilibili.com/",
            "Origin": "https://search.bilibili.com",
        })
        # v1.32：Cookie 以可视化 Cookie 库为准，库里没有才回落 .env
        bili_cookie = cookie_store.cookie_header("bilibili")
        if bili_cookie:
            self.session.headers["Cookie"] = bili_cookie

    # ---------------------------------------------------------------- WBI 签名

    def _ensure_buvid(self) -> None:
        """无 Cookie 时先申请游客 buvid3（finger/spi），否则搜索接口返回风控空响应（v_voucher）。"""
        if cookie_store.cookie_header("bilibili") or self.session.cookies.get("buvid3"):
            return
        try:
            payload = self.fetch_json(
                "https://api.bilibili.com/x/frontend/finger/spi", timeout=10, attempts=1
            )
            data = (payload or {}).get("data") or {}
            if data.get("b_3"):
                self.session.cookies.set("buvid3", data["b_3"], domain=".bilibili.com")
            if data.get("b_4"):
                self.session.cookies.set("buvid4", data["b_4"], domain=".bilibili.com")
        except Exception as exc:  # noqa: BLE001 - 拿不到 buvid 时仍可尝试请求
            self.warn("获取游客 buvid 失败", error=str(exc))

    def _get_wbi_key(self) -> tuple[str, str]:
        now = time.time()
        if self._wbi_key and now - self._wbi_key_at < WBI_KEY_TTL:
            return self._wbi_key
        payload = self.fetch_json(NAV_URL, timeout=10)
        if payload is None:
            raise RuntimeError("获取 WBI 密钥失败（nav 接口请求失败）")
        data = payload.get("data") or {}
        img = data.get("wbi_img") or {}
        # 未登录时 nav 返回 code=-101，但 wbi_img.img_url/sub_url 仍然可用；
        # 密钥即图片文件名（去掉扩展名）
        img_key = str(img.get("img_url", "")).rsplit("/", 1)[-1].split(".")[0]
        sub_key = str(img.get("sub_url", "")).rsplit("/", 1)[-1].split(".")[0]
        if not img_key or not sub_key:
            raise RuntimeError("获取 WBI 密钥失败（nav 接口未返回 wbi_img）")
        BilibiliAdapter._wbi_key = (img_key, sub_key)
        BilibiliAdapter._wbi_key_at = now
        return self._wbi_key

    @staticmethod
    def _sign(params: dict[str, Any], img_key: str, sub_key: str) -> dict[str, Any]:
        key = "".join((img_key + sub_key)[i] for i in _MIXIN_TAB)[:32]
        signed = {**params, "wts": int(time.time())}
        signed = {
            k: "".join(ch for ch in str(v) if ch not in "!'()*")
            for k, v in sorted(signed.items())
        }
        query = urlencode(signed)
        signed["w_rid"] = hashlib.md5((query + key).encode("utf-8")).hexdigest()
        return signed

    # ---------------------------------------------------------------- 抓取

    def fetch(self, params: dict[str, Any] | None = None) -> list:
        if not self.start_run(params):
            return []
        pages = self.max_pages(params)
        posts: list = []
        seen: set[str] = set()
        queries = self.limited_queries(params)
        self.metrics.queries = len(queries)
        self._ensure_buvid()
        try:
            img_key, sub_key = self._get_wbi_key()
        except Exception as exc:  # noqa: BLE001
            self.warn("B站 WBI 密钥获取失败，本次返回空结果", error=str(exc))
            return posts

        for keyword in queries:
            for page in range(1, pages + 1):
                if not self.can_continue():
                    break
                query = {
                    "search_type": "video",
                    "keyword": keyword,
                    "order": "pubdate",  # 按发布时间倒序，便于增量
                    "page": page,
                }
                data = self.fetch_json(
                    SEARCH_URL, params=self._sign(query, img_key, sub_key), timeout=10
                )
                if data is None:
                    break
                self.metrics.pages += 1

                if data.get("code") != 0:
                    # -412 风控：熔断本轮并进入冷却；其余异常只留痕
                    if data.get("code") == -412:
                        self.mark_blocked(
                            "B站风控（-412）", keyword=keyword, page=page,
                            msg=data.get("message"),
                        )
                    else:
                        self.warn(
                            "B站搜索返回异常", keyword=keyword, page=page,
                            code=data.get("code"), msg=data.get("message"),
                        )
                    break

                data_inner = data.get("data") or {}
                result = data_inner.get("result") or []
                if not result and data_inner.get("v_voucher"):
                    self.mark_blocked(
                        "B站风控拦截（v_voucher）：未登录状态搜索被限流，"
                        "请在 .env 配置 BILIBILI_COOKIE（需含 SESSDATA）后重试",
                        keyword=keyword,
                    )
                    break
                for item in result:
                    bvid = str(item.get("bvid") or item.get("arcurl") or "")
                    if bvid and bvid in seen:
                        continue
                    if bvid:
                        seen.add(bvid)
                    pubdate = item.get("pubdate")
                    posts.append(self.make_post(
                        title=item.get("title", ""),
                        content=f"{item.get('title', '')} {item.get('description', '')}",
                        author=item.get("author"),
                        platform_code=self.code,
                        url=item.get("arcurl"),
                        publish_time=(
                            datetime.fromtimestamp(int(pubdate), tz=timezone.utc).replace(tzinfo=None)
                            if pubdate else None
                        ),
                        comments=item.get("review"),
                        likes=item.get("like"),
                        shares=item.get("video_review"),
                    ))
                self.metrics.fetched = len(posts)
            if not self.can_continue():
                break

        # v1.23 评论区入口：把高赞评论并入正文（platform_code 仍是 bilibili）
        if posts and settings.COLLECT_BILIBILI_COMMENTS_ENABLED and self.can_continue():
            self._attach_comments(posts, img_key, sub_key)

        logger.info(
            "B站抓取完成",
            extra={
                "adapter": self.code,
                "queries": len(queries),
                "fetched": len(posts),
                "metrics": self.metrics.as_dict(),
            },
        )
        return posts

    # ---------------------------------------------------------------- 评论区

    def _attach_comments(self, posts: list, img_key: str, sub_key: str) -> int:
        """把视频高赞评论并入 `content`（v1.23，同一平台的多入口之一）。

        为什么值得做：视频简介多为宣传文案，真实吐槽集中在评论区；
        评论正文与简介拼在一起后，「主体词 + 负面词」同句命中的概率显著提高。

        约束：官方公开接口（与搜索同一套 wbi 签名），按 `COLLECT_BILIBILI_COMMENT_VIDEOS`
        限量、只取一页热评；`-412` 视为风控并熔断本轮。
        """
        budget = max(0, int(settings.COLLECT_BILIBILI_COMMENT_VIDEOS))
        if budget <= 0:
            return 0
        limit_chars = max(200, int(settings.COLLECT_BILIBILI_COMMENT_CHARS))
        filled = 0
        for post in posts:
            if filled >= budget or not self.can_continue():
                break
            # 零评论的视频不必浪费一次请求
            if int(post.comments or 0) <= 0:
                continue
            av_match = _AV_RE.search(post.url or "")
            if av_match is None:
                continue
            query = {
                "oid": av_match.group(1),
                "type": 1,          # 1 = 视频
                "mode": 3,          # 3 = 按热度
                "plat": 1,
                "ps": 20,
                "pn": 1,
            }
            payload = self.fetch_json(
                REPLY_URL, params=self._sign(query, img_key, sub_key), timeout=10, attempts=1
            )
            if payload is None:
                continue
            code = payload.get("code")
            if code == -412:
                self.mark_blocked("B站评论接口风控（-412）")
                break
            if code != 0:
                continue
            replies = (payload.get("data") or {}).get("replies") or []
            texts: list[str] = []
            for item in replies:
                message = clean_html(str((item.get("content") or {}).get("message") or ""))
                if len(message) >= 4:
                    texts.append(message)
            if not texts:
                continue
            extra = " / ".join(texts)[:limit_chars]
            # v1.27：评论独立成字段，不再拼进正文——审核需要分字段定位（标题/正文/评论），
            # 也让「评论面风险」可单独统计与单独配阈值
            post.comments_text = extra
            filled += 1
        self.metrics.comments = filled
        if filled:
            logger.info(
                "B站评论并入完成",
                extra={"adapter": self.code, "videos": filled, "budget": budget},
            )
        return filled

    # ---------------------------------------------------------------- 详情补全

    def enrich_posts(self, posts: list, budget: int) -> int:
        """用官方 view 接口补全视频简介与互动数（v1.22，需手动开启）。

        搜索结果里的 description 被截断，补全后的简介能显著提高「主体词 + 负面词」
        落在同一段文本里的概率；接口为公开只读接口，不需要登录。
        """
        filled = 0
        for post in posts:
            if filled >= budget or not self.can_continue():
                break
            if len(post.content or "") >= 500:
                continue
            url = post.url or ""
            bv_match = _BV_RE.search(url)
            av_match = _AV_RE.search(url)
            if bv_match is not None:
                query: dict[str, Any] = {"bvid": bv_match.group(1)}
            elif av_match is not None:
                # 搜索结果的 arcurl 多为 av 号，view 接口用 aid 查询
                query = {"aid": av_match.group(1)}
            else:
                continue
            payload = self.fetch_json(VIEW_URL, params=query, timeout=10, attempts=1)
            if payload is None or payload.get("code") != 0:
                continue
            data = payload.get("data") or {}
            desc = clean_html(str(data.get("desc") or ""))
            if len(desc) < 10:
                continue
            title = clean_html(str(data.get("title") or post.title))
            post.content = f"{title} {desc}".strip()[:5000]
            stat = data.get("stat") or {}
            post.comments = max(int(post.comments or 0), int(stat.get("reply") or 0))
            post.likes = max(int(post.likes or 0), int(stat.get("like") or 0))
            filled += 1
        self.metrics.enriched = filled
        return filled
