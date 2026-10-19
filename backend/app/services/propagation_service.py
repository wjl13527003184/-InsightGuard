"""传播路径与影响力分析（FR-020 / FR-021 / R-18）。

生成算法（写入规约附录，保证可复现）：
  - 节点：平台节点（depth=0）与作者节点（depth=1）；
  - 边：作者 -> 平台，权重为互动量；
  - 影响力分 = 0.5×点赞 + 0.3×评论 + 0.2×转发，按事件内最大值归一化到 0-100；
  - KOL：影响力分 >= 事件内 P90（且不低于 60）。
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.logging import get_logger
from app.core.timeutil import now
from app.models.post import (
    YuqingAnalysis,
    YuqingEvent,
    YuqingPost,
    YuqingPropagationEdge,
    YuqingPropagationNode,
)

logger = get_logger(__name__)

INFLUENCE_WEIGHTS = {"likes": 0.5, "comments": 0.3, "shares": 0.2}
KOL_MIN_SCORE = 60.0


def raw_influence(likes: int, comments: int, shares: int) -> float:
    return (
        INFLUENCE_WEIGHTS["likes"] * (likes or 0)
        + INFLUENCE_WEIGHTS["comments"] * (comments or 0)
        + INFLUENCE_WEIGHTS["shares"] * (shares or 0)
    )


def _normalize(values: list[float]) -> list[float]:
    if not values:
        return []
    largest = max(values)
    if largest <= 0:
        return [0.0 for _ in values]
    return [round(100.0 * math.log10(value + 1) / math.log10(largest + 1), 2) for value in values]


def _kol_threshold(scores: list[float]) -> float:
    if not scores:
        return KOL_MIN_SCORE
    return max(KOL_MIN_SCORE, float(np.percentile(scores, 90)))


def build_for_event(db: Session, event_id: str) -> dict[str, Any]:
    """重建事件的传播图（幂等：先清理旧节点与边）。"""
    posts = db.execute(
        select(YuqingPost)
        .where(YuqingPost.event_id == event_id, YuqingPost.deleted_at.is_(None))
        .order_by(YuqingPost.publish_time)
    ).scalars().all()
    if not posts:
        return {"eventId": event_id, "nodes": [], "edges": [], "built": False, "note": "事件下暂无有效舆情"}

    db.execute(
        YuqingPropagationNode.__table__.delete().where(YuqingPropagationNode.event_id == event_id)
    )
    db.execute(
        YuqingPropagationEdge.__table__.delete().where(YuqingPropagationEdge.event_id == event_id)
    )

    influences = _normalize([raw_influence(post.likes, post.comments, post.shares) for post in posts])
    threshold = _kol_threshold(influences)

    platform_nodes: dict[str, YuqingPropagationNode] = {}
    author_nodes: dict[str, YuqingPropagationNode] = {}
    nodes: list[YuqingPropagationNode] = []
    edges: list[YuqingPropagationEdge] = []

    for post, influence in zip(posts, influences, strict=False):
        platform = post.platform_code or "unknown"
        if platform not in platform_nodes:
            node = YuqingPropagationNode(
                event_id=event_id, post_id=None, node_type="platform", node_key=platform,
                node_name=platform, platform_code=platform, influence_score=0, is_kol=0, depth=0,
            )
            db.add(node)
            platform_nodes[platform] = node
        platform_node = platform_nodes[platform]
        platform_node.influence_score = max(float(platform_node.influence_score or 0), influence)

        author_key = (post.author_id or post.author or f"匿名#{post.id}")[:128]
        if author_key not in author_nodes:
            node = YuqingPropagationNode(
                event_id=event_id, post_id=post.id, node_type="author", node_key=author_key,
                node_name=author_key, platform_code=platform, influence_score=influence,
                is_kol=1 if influence >= threshold else 0, depth=1,
            )
            db.add(node)
            author_nodes[author_key] = node
        else:
            node = author_nodes[author_key]
            node.influence_score = max(float(node.influence_score or 0), influence)
            node.is_kol = 1 if float(node.influence_score) >= threshold else node.is_kol

    db.flush()
    nodes = list(platform_nodes.values()) + list(author_nodes.values())

    for post in posts:
        author_key = (post.author_id or post.author or f"匿名#{post.id}")[:128]
        author_node = author_nodes.get(author_key)
        platform_node = platform_nodes.get(post.platform_code or "unknown")
        if author_node is None or platform_node is None:
            continue
        edges.append(
            YuqingPropagationEdge(
                event_id=event_id,
                source_node_id=author_node.id,
                target_node_id=platform_node.id,
                volume=int(raw_influence(post.likes, post.comments, post.shares) or 0),
                edge_time=post.publish_time,
            )
        )
    if edges:
        db.add_all(edges)
    db.flush()

    for node in platform_nodes.values():
        node.is_kol = 1 if float(node.influence_score or 0) >= threshold else node.is_kol

    logger.info(
        "传播图已重建",
        extra={"eventId": event_id, "nodes": len(nodes), "edges": len(edges), "kolThreshold": threshold},
    )
    return {
        "eventId": event_id,
        "built": True,
        "nodeCount": len(nodes),
        "edgeCount": len(edges),
        "kolThreshold": threshold,
    }


def get_propagation(
    db: Session,
    post_id: int,
    *,
    depth: int = 2,
    min_influence: float = 0.0,
    rebuild_if_empty: bool = True,
) -> dict[str, Any]:
    post = db.get(YuqingPost, post_id)
    if post is None or post.deleted_at is not None:
        raise E.not_found("舆情不存在或已删除")

    event_id = post.event_id
    if not event_id:
        return {
            "postId": post_id, "eventId": None, "nodes": [], "edges": [], "kols": [],
            "platformDistribution": [], "trend": "未知",
            "note": "该舆情尚未归并到事件，暂无传播数据",
        }

    node_rows = db.execute(
        select(YuqingPropagationNode)
        .where(YuqingPropagationNode.event_id == event_id, YuqingPropagationNode.depth <= depth)
    ).scalars().all()
    if not node_rows and rebuild_if_empty:
        build_for_event(db, event_id)
        node_rows = db.execute(
            select(YuqingPropagationNode)
            .where(YuqingPropagationNode.event_id == event_id, YuqingPropagationNode.depth <= depth)
        ).scalars().all()

    node_ids = [node.id for node in node_rows]
    edge_rows = (
        db.execute(
            select(YuqingPropagationEdge).where(
                YuqingPropagationEdge.event_id == event_id,
                YuqingPropagationEdge.source_node_id.in_(node_ids),
                YuqingPropagationEdge.target_node_id.in_(node_ids),
            )
        ).scalars().all()
        if node_ids
        else []
    )

    nodes = [
        {
            "id": node.id,
            "type": node.node_type,
            "key": node.node_key,
            "name": node.node_name,
            "platformCode": node.platform_code,
            "influenceScore": float(node.influence_score or 0),
            "isKol": bool(node.is_kol),
            "depth": node.depth,
            "category": 0 if node.node_type == "platform" else (1 if node.is_kol else 2),
        }
        for node in node_rows
        if float(node.influence_score or 0) >= min_influence
    ]
    visible_ids = {node["id"] for node in nodes}
    edges = [
        {
            "source": edge.source_node_id,
            "target": edge.target_node_id,
            "volume": edge.volume,
            "time": edge.edge_time.strftime("%Y-%m-%d %H:%M:%S") if edge.edge_time else None,
        }
        for edge in edge_rows
        if edge.source_node_id in visible_ids and edge.target_node_id in visible_ids
    ]

    kols = sorted(
        [node for node in nodes if node["isKol"] and node["type"] == "author"],
        key=lambda item: item["influenceScore"],
        reverse=True,
    )[:10]

    return {
        "postId": post_id,
        "eventId": event_id,
        "event": _event_brief(db, event_id),
        "nodes": nodes,
        "edges": edges,
        "kols": kols,
        "platformDistribution": platform_distribution_of_event(db, event_id),
        "trend": spread_trend_of_event(db, event_id),
        "builtAt": now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _event_brief(db: Session, event_id: str) -> dict[str, Any]:
    event = db.execute(
        select(YuqingEvent).where(YuqingEvent.event_id == event_id, YuqingEvent.deleted_at.is_(None))
    ).scalar_one_or_none()
    if event is None:
        return {}
    return {
        "eventId": event.event_id,
        "name": event.name,
        "postCount": event.post_count,
        "platformCount": event.platform_count,
        "peakRiskScore": event.peak_risk_score,
        "firstSeenAt": event.first_seen_at.strftime("%Y-%m-%d %H:%M:%S") if event.first_seen_at else None,
        "lastSeenAt": event.last_seen_at.strftime("%Y-%m-%d %H:%M:%S") if event.last_seen_at else None,
    }


def platform_distribution_of_event(db: Session, event_id: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(YuqingPost.platform_code, func_count())
        .where(YuqingPost.event_id == event_id, YuqingPost.deleted_at.is_(None))
        .group_by(YuqingPost.platform_code)
    ).all()
    return [{"name": row[0], "value": int(row[1])} for row in rows]


def spread_trend_of_event(db: Session, event_id: str) -> str:
    rows = db.execute(
        select(YuqingPost.publish_time)
        .where(YuqingPost.event_id == event_id, YuqingPost.deleted_at.is_(None))
        .order_by(YuqingPost.publish_time)
    ).scalars().all()
    times = [row for row in rows if row is not None]
    if len(times) < 2:
        return "未知"
    span = times[-1] - times[0]
    if span.total_seconds() <= 0:
        return "未知"
    middle = times[0] + span / 2
    first_half = sum(1 for moment in times if moment <= middle)
    second_half = len(times) - first_half
    if second_half >= first_half * 1.6:
        return "即将爆发"
    if second_half >= first_half * 1.1:
        return "正在扩散"
    return "趋于平缓"


def platform_overview(db: Session, start, end) -> list[dict[str, Any]]:
    rows = db.execute(
        select(
            YuqingPost.platform_code,
            func_count(),
            func_avg_risk(),
        )
        .outerjoin(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .where(
            YuqingPost.deleted_at.is_(None),
            YuqingPost.collect_time >= start,
            YuqingPost.collect_time < end,
        )
        .group_by(YuqingPost.platform_code)
    ).all()
    return [
        {
            "platformCode": row[0],
            "count": int(row[1]),
            "avgRiskScore": round(float(row[2] or 0), 2),
        }
        for row in rows
    ]


def func_count():
    from sqlalchemy import func

    return func.count()


def func_avg_risk():
    from sqlalchemy import func

    return func.avg(YuqingAnalysis.risk_score)
