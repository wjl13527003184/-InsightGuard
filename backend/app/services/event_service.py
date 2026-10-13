"""事件归并与静默期指纹（FR-049 / FR-029 / R-02）。

- `event_id`：主体词 + 归一化标题指纹（同事件跨平台归并）；
- `silence_key`：事件指纹，用于 `alert_record` 唯一索引原子去重（EDGE-012）；
- 静默期边界为左闭右开（EDGE-011），静默期内等级升高允许补发一次（EDGE-013）。
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutil import now
from app.models.post import YuqingEvent, YuqingPost

#: 归一化时剔除的噪音词
_NOISE = re.compile(r"[#\[\]【】()（）<>《》\s\-—_+*/\\|,.，。！？!?；;:：\"'“”‘’]")
_PUNCT_ONLY = re.compile(r"[^\w\u4e00-\u9fff]")


def normalize_title(title: str | None, content: str | None = None) -> str:
    """标题归一化：去标点与噪音，取前 40 字；标题为空时退化为正文前 40 字。"""
    text = (title or "").strip()
    if not text:
        text = (content or "").strip()
    text = _NOISE.sub("", text)
    text = _PUNCT_ONLY.sub("", text)
    return text[:40]


def compute_event_id(subject_id: int | None, title: str, content: str) -> str:
    seed = f"{subject_id or 0}|{normalize_title(title, content)}"
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]


def compute_silence_key(event_id: str, subject_id: int | None = None) -> str:
    """静默期指纹：同一事件在静默期内只触发一次报警。"""
    return hashlib.sha1(f"silence|{event_id}|{subject_id or 0}".encode("utf-8")).hexdigest()[:40]


def compute_dedup_hash(platform_code: str, author: str | None, title: str, content: str) -> str:
    """内容指纹，防止重复导入（EDGE-005）。"""
    seed = f"{platform_code}|{(author or '').strip()}|{(title or '').strip()}|{(content or '').strip()}"
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:40]


def upsert_event(
    db: Session,
    *,
    event_id: str,
    subject_id: int | None,
    title: str,
    platform_code: str,
    publish_time: datetime | None,
    risk_score: int,
) -> YuqingEvent:
    """事件容器维护：统计参与平台数、条数、峰值风险分。"""
    event = db.execute(
        select(YuqingEvent).where(YuqingEvent.event_id == event_id, YuqingEvent.deleted_at.is_(None))
    ).scalar_one_or_none()
    seen = publish_time or now()
    if event is None:
        event = YuqingEvent(
            event_id=event_id,
            name=(title or "未命名事件")[:255],
            subject_id=subject_id,
            platform_count=1,
            post_count=1,
            first_seen_at=seen,
            last_seen_at=seen,
            peak_risk_score=risk_score,
            status="active",
        )
        db.add(event)
        db.flush()
        return event

    platforms = db.execute(
        select(YuqingPost.platform_code)
        .where(YuqingPost.event_id == event_id, YuqingPost.deleted_at.is_(None))
        .distinct()
    ).scalars().all()
    event.platform_count = max(1, len(set(platforms)))
    event.post_count = (event.post_count or 0) + 1
    event.last_seen_at = max(seen, event.last_seen_at or seen)
    event.first_seen_at = min(seen, event.first_seen_at or seen)
    event.peak_risk_score = max(event.peak_risk_score or 0, risk_score)
    return event


def event_summary(db: Session, event_id: str) -> dict[str, Any]:
    event = db.execute(
        select(YuqingEvent).where(YuqingEvent.event_id == event_id, YuqingEvent.deleted_at.is_(None))
    ).scalar_one_or_none()
    if event is None:
        return {}
    return {
        "eventId": event.event_id,
        "name": event.name,
        "subjectId": event.subject_id,
        "platformCount": event.platform_count,
        "postCount": event.post_count,
        "peakRiskScore": event.peak_risk_score,
        "firstSeenAt": event.first_seen_at.strftime("%Y-%m-%d %H:%M:%S") if event.first_seen_at else None,
        "lastSeenAt": event.last_seen_at.strftime("%Y-%m-%d %H:%M:%S") if event.last_seen_at else None,
        "status": event.status,
    }
