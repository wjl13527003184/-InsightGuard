"""时间工具：全系统统一 Asia/Shanghai、统计区间左闭右开（对应 NFR-019 / EDGE-021）。"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import settings

TZ = ZoneInfo(settings.TIMEZONE)


def now() -> datetime:
    """当前本地时间（naive，值语义为 Asia/Shanghai）。"""
    return datetime.now(TZ).replace(tzinfo=None)


def today() -> date:
    return now().date()


def to_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(TZ).replace(tzinfo=None)


def day_start(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        value = value.date()
    return datetime.combine(value, time.min)


def day_end(value: date | datetime) -> datetime:
    """当日最后一刻（用于展示，不用于半开区间计算）。"""
    return day_start(value) + timedelta(days=1) - timedelta(microseconds=1)


def day_range(days: int, end: date | None = None) -> tuple[datetime, datetime]:
    """返回 [start, end) 半开区间，含 end 当天共 days 天。"""
    end_date = end or today()
    start_date = end_date - timedelta(days=days - 1)
    return day_start(start_date), day_start(end_date) + timedelta(days=1)


def parse_datetime(value: str | datetime | None) -> datetime | None:
    """宽松解析常见时间格式，失败返回 None（对应 EDGE-004）。"""
    if value is None or isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("/", "-").replace("年", "-").replace("月", "-").replace("日", " ")
    formats = (
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
        "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%SZ",
        "%m-%d-%Y %H:%M:%S", "%Y%m%d%H%M%S",
    )
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        return None


def humanize_delta(delta: timedelta) -> str:
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return f"{seconds}秒"
    if seconds < 3600:
        return f"{seconds // 60}分钟"
    if seconds < 86400:
        return f"{seconds // 3600}小时{(seconds % 3600) // 60}分钟"
    return f"{seconds // 86400}天{(seconds % 86400) // 3600}小时"
