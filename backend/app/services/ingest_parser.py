"""导入文件解析层：读取 CSV/Excel、表头映射、行级校验、构造 `RawPost`。

从 `collect_service` 拆出（QUA-001）：本模块只做「字节 → RawPost」的数据转换，
不访问数据库、不触发分析，便于独立测试与复用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core import errors as E
from app.core.timeutil import parse_datetime

#: 字段长度约束（EDGE-004）
MAX_TITLE = 512
MAX_AUTHOR = 128
MAX_CONTENT = 5000
#: 支持的文件扩展名
ALLOWED_EXT = {".csv", ".xlsx", ".xls", ".txt"}

#: 默认列名映射（中文表头 -> 标准字段）
DEFAULT_FIELD_MAP: dict[str, str] = {
    "标题": "title", "title": "title", "题目": "title",
    "内容": "content", "正文": "content", "content": "content", "帖子内容": "content",
    "作者": "author", "author": "author", "博主": "author", "发帖人": "author",
    "平台": "platform", "来源": "platform", "platform": "platform", "来源平台": "platform",
    "链接": "url", "url": "url", "地址": "url",
    "发布时间": "publish_time", "publish_time": "publish_time", "时间": "publish_time", "发布日期": "publish_time",
    "点赞": "likes", "likes": "likes", "点赞数": "likes",
    "评论": "comments", "comments": "comments", "评论数": "comments",
    "转发": "shares", "shares": "shares", "转发数": "shares", "分享": "shares",
}
REQUIRED_FIELDS = ("content",)


@dataclass
class RawPost:
    title: str = ""
    content: str = ""
    author: str | None = None
    author_id: str | None = None
    platform_code: str = "import"
    url: str | None = None
    publish_time: datetime | None = None
    likes: int = 0
    comments: int = 0
    shares: int = 0
    row_no: int = 0
    # v1.18：内容形态与扩展字段。默认值保证导入/造数与既有适配器行为完全不变，
    # 微信文章写 content_type="article"，阅读量/在看数等进 extra（落 yuqing_post.ext_json）。
    content_type: str = "post"
    extra: dict[str, Any] | None = None
    # v1.27：评论正文独立字段（UGC 第三审核通道）。此前 B 站评论被拼进 content，
    # 导致「评论里的风险」只能算作正文风险，无法分字段定位与分策略处置。
    comments_text: str | None = None


@dataclass
class RowError:
    row: int
    column: str
    reason: str
    value: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"row": self.row, "column": self.column, "reason": self.reason, "value": self.value[:80]}


@dataclass
class IngestStats:
    total: int = 0
    inserted: int = 0
    unmatched: int = 0
    duplicated: int = 0
    skipped: int = 0
    failed: int = 0
    alerts: int = 0
    #: 本任务中实际走 LLM 复核的条数（受 `INGEST_LLM_MAX_PER_TASK` 额度约束）
    llm_used: int = 0
    #: v1.27 审核分级：冻结（block）与挂起复核（review）的条数，便于任务结束后一眼看出拦截量
    blocked: int = 0
    pending_review: int = 0
    errors: list[RowError] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "success": self.inserted,
            "failed": self.failed,
            "unmatched": self.unmatched,
            "duplicated": self.duplicated,
            "skipped": self.skipped,
            "alerts": self.alerts,
            "llmReviewed": self.llm_used,
            # v1.27：审核分级结果，任务详情页可直接看到「拦截了多少、挂起多少」
            "blocked": self.blocked,
            "pendingReview": self.pending_review,
            "errors": [item.as_dict() for item in self.errors[:500]],
        }


def read_tabular(content: bytes, filename: str) -> tuple[list[str], list[dict[str, Any]]]:
    """读取 CSV / Excel 为 (表头, 行字典列表)；自动探测 UTF-8 / GBK 编码。"""
    import io
    from pathlib import Path

    import pandas as pd

    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXT:
        raise E.unsupported_media(f"仅支持 {', '.join(sorted(ALLOWED_EXT))} 格式")

    if suffix in {".csv", ".txt"}:
        last_error: Exception | None = None
        for encoding in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
            try:
                frame = pd.read_csv(
                    io.BytesIO(content), encoding=encoding, dtype=str, keep_default_na=False,
                    on_bad_lines="skip",
                )
                break
            except (UnicodeDecodeError, pd.errors.ParserError) as exc:  # type: ignore[attr-defined]
                last_error = exc
                continue
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
        else:
            raise E.unsupported_media(
                f"文件编码无法识别，请另存为 UTF-8 或 GBK 后重传（{last_error}）"
            )
    else:
        try:
            frame = pd.read_excel(io.BytesIO(content), dtype=str, keep_default_na=False)
        except Exception as exc:  # noqa: BLE001
            raise E.unsupported_media(f"Excel 解析失败：{exc}") from exc

    frame.columns = [str(col).strip() for col in frame.columns]
    headers = list(frame.columns)
    rows = frame.to_dict(orient="records")
    return headers, rows


def resolve_field_map(headers: list[str], custom: dict[str, str] | None = None) -> dict[str, str]:
    """将表头映射为标准字段名，冲突时忽略重复列。"""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for header in headers:
        field = (custom or {}).get(header) or DEFAULT_FIELD_MAP.get(header.strip())
        if not field or field in used:
            continue
        mapping[header] = field
        used.add(field)
    missing = [field for field in REQUIRED_FIELDS if field not in used]
    if missing:
        raise E.param_invalid(
            "缺少必填列：" + "、".join("正文/内容" if m == "content" else m for m in missing)
            + f"；当前识别到的列：{headers[:12]}"
        )
    return mapping


def _to_int(value: Any) -> int:
    try:
        text = str(value).strip().replace(",", "").replace("+", "")
        if text.endswith("万"):
            return int(float(text[:-1]) * 10000)
        if text.endswith("k") or text.endswith("K"):
            return int(float(text[:-1]) * 1000)
        return int(float(text or 0))
    except (TypeError, ValueError):
        return 0


def normalize_platform(raw: Any, platform_map: dict[str, str]) -> str:
    """把导入文件里的平台值归一到字典编码。

    命中编码直接使用；命中中文名（如「校园墙」）转成对应编码；
    未登记的自定义来源统一归入 `import`，避免中文名混入 platform_code 维度
    导致按平台筛选失效、来源分布出现重复项。
    """
    value = str(raw or "").strip()
    if not value:
        return "import"
    if value in platform_map:
        return value
    for code, name in platform_map.items():
        if name == value:
            return code
    return "import"


def build_rows(
    rows: list[dict[str, Any]], mapping: dict[str, str], platform_map: dict[str, str]
) -> tuple[list[RawPost], list[RowError]]:
    """逐行转换为 RawPost，并收集行级错误（EDGE-004）。"""
    posts: list[RawPost] = []
    errors: list[RowError] = []
    field_of = {v: k for k, v in mapping.items()}

    for index, raw in enumerate(rows, start=2):  # 第 1 行为表头
        title = str(raw.get(field_of.get("title", ""), "") or "").strip()
        content = str(raw.get(field_of.get("content", ""), "") or "").strip()
        author = str(raw.get(field_of.get("author", ""), "") or "").strip()
        url = str(raw.get(field_of.get("url", ""), "") or "").strip()
        platform_raw = str(raw.get(field_of.get("platform", ""), "") or "").strip()
        publish_raw = str(raw.get(field_of.get("publish_time", ""), "") or "").strip()

        if not content and not title:
            errors.append(RowError(index, "content", "正文与标题均为空"))
            continue
        if len(title) > MAX_TITLE:
            errors.append(RowError(index, "title", f"标题超过 {MAX_TITLE} 字", title))
            continue
        if len(author) > MAX_AUTHOR:
            errors.append(RowError(index, "author", f"作者超过 {MAX_AUTHOR} 字", author))
            continue
        if url and not (url.startswith("http://") or url.startswith("https://")):
            errors.append(RowError(index, "url", "链接必须以 http:// 或 https:// 开头", url))
            continue
        publish_time = None
        if publish_raw:
            publish_time = parse_datetime(publish_raw)
            if publish_time is None:
                errors.append(RowError(index, "publish_time", "时间格式无法识别", publish_raw))
                continue

        # platform_code 必须是字典编码（FR-011 按来源平台筛选、来源分布统计都依赖编码维度）
        platform_code = normalize_platform(platform_raw, platform_map)

        posts.append(
            RawPost(
                title=title,
                content=content[:MAX_CONTENT],
                author=author or None,
                author_id=author or None,
                platform_code=platform_code,
                url=url or None,
                publish_time=publish_time,
                likes=_to_int(raw.get(field_of.get("likes", ""), 0)),
                comments=_to_int(raw.get(field_of.get("comments", ""), 0)),
                shares=_to_int(raw.get(field_of.get("shares", ""), 0)),
                row_no=index,
            )
        )
    return posts, errors
