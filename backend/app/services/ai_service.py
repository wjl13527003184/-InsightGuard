"""快捷 AI 问答与站内消息中心（FR-046 / FR-048 / 说明书 2.1.3）。

LLM 可用时基于真实统计上下文作答；不可用时返回规则化统计摘要（EDGE-015 降级），
任何情况下都不会因为大模型不可用而返回错误。
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.logging import get_logger
from app.core.timeutil import day_start, now, today
from app.models.keyword import MonitorSubject
from app.models.post import YuqingAnalysis, YuqingPost
from app.models.system import SysMessage
from app.services import cluster_service, dashboard_service, llm, report_service

logger = get_logger(__name__)

MAX_QUESTION_LENGTH = 300

TEMPLATES = [
    {"key": "daily", "name": "今日概况", "question": "今日负面舆情概况如何？主要集中在哪些方面？"},
    {"key": "weekly", "name": "本周热点", "question": "本周最需要关注的热点话题有哪些？"},
    {"key": "risk", "name": "风险预警", "question": "当前有哪些需要立即处置的高风险舆情？"},
]


def _context(db: Session) -> dict[str, Any]:
    """构造问答上下文：统计 + 热点 + 高风险样本。"""
    start, end = day_start(today()), day_start(today()) + timedelta(days=1)
    cards = dashboard_service.overview(db, days=1)
    kpi_week = dashboard_service.kpi(db, days=7)
    topics = cluster_service.topic_trends(db, days=7, top_n=6)

    from app.services.post_service import build_query

    rows = db.execute(
        build_query({"startTime": start, "endTime": end, "riskMin": 60})
        .order_by(YuqingAnalysis.risk_score.desc())
        .limit(10)
    ).all()
    risky = [
        {
            "id": post.id,
            "title": post.title,
            "platform": post.platform_code,
            "riskScore": analysis.risk_score if analysis else 0,
            "summary": analysis.negative_summary if analysis else "",
            "suggestion": analysis.dispatch_suggestion if analysis else "",
        }
        for post, analysis, _status, _subject in rows
    ]

    subject_counts = db.execute(
        select(MonitorSubject.word, func.count())
        .join(YuqingPost, YuqingPost.subject_id == MonitorSubject.id)
        .where(
            YuqingPost.deleted_at.is_(None),
            YuqingPost.collect_time >= day_start(today()) - timedelta(days=6),
        )
        .group_by(MonitorSubject.word)
        .order_by(func.count().desc())
        .limit(5)
    ).all()

    return {
        "today": {
            "newCount": cards["cards"]["newCount"],
            "pendingCount": cards["cards"]["pendingCount"],
            "negativeRatio": cards["emotionIndex"]["negativeRatio"],
            "avgRiskScore": cards["emotionIndex"]["avgRiskScore"],
            "levelDistribution": cards["levelDistribution"],
            "platformDistribution": cards["platformDistribution"],
        },
        "week": kpi_week,
        "topics": topics,
        "riskyPosts": risky,
        "subjectTop": [{"subject": row[0], "count": int(row[1])} for row in subject_counts],
        "hotRanking": cards["hotRanking"],
    }


def _rule_answer(context: dict[str, Any], question: str) -> str:
    """规则化摘要（LLM 不可用时的兜底）。"""
    today_ctx = context["today"]
    week = context["week"]
    lines = [
        f"【当前为规则模式（AI 增强未启用）】",
        f"今日新增负面舆情 {today_ctx['newCount']} 条，待处理 {today_ctx['pendingCount']} 条，"
        f"负面占比 {today_ctx['negativeRatio']}%，平均风险分 {today_ctx['avgRiskScore']}。",
    ]
    if today_ctx["levelDistribution"]:
        detail = "、".join(
            f"{item['name']} {item['value']} 条（{item['ratio']}%）"
            for item in today_ctx["levelDistribution"]
        )
        lines.append(f"负面等级分布：{detail}。")
    if context["subjectTop"]:
        detail = "、".join(f"{item['subject']}（{item['count']} 条）" for item in context["subjectTop"])
        lines.append(f"本周舆情集中的主体：{detail}。")
    if context["topics"]:
        detail = "、".join(f"{item['name']}（热度 {item['heat']}）" for item in context["topics"][:3])
        lines.append(f"热点话题：{detail}。")
    if context["riskyPosts"]:
        top = context["riskyPosts"][0]
        lines.append(
            f"最高风险舆情：{top['title']}（风险分 {top['riskScore']}，平台 {top['platform']}）。"
            f"建议：{top['suggestion'] or '优先核实并统一口径回应'}。"
        )
    lines.append(f"本周处置完成率 {week['handleRate']}%，误报率 {week['falsePositiveRate']}%。")
    return "\n".join(lines)


def _build_prompt(context: dict[str, Any], question: str) -> str:
    import json

    return (
        "下面是舆情系统的实时统计数据（JSON），请基于数据回答管理员的问题。\n"
        "要求：中文作答；先给结论，再给 2-4 条要点；如涉及处置建议，请给出优先级；"
        "不要编造数据中不存在的数字。\n\n"
        f"统计数据：\n{json.dumps(context, ensure_ascii=False, default=str)[:4000]}\n\n"
        f"管理员问题：{question}\n"
    )


def ask(db: Session, question: str, template: str | None = None) -> dict[str, Any]:
    if template:
        preset = next((item for item in TEMPLATES if item["key"] == template), None)
        if preset is None:
            raise E.param_invalid(f"未知的快捷模板：{template}")
        question = question.strip() or preset["question"]

    question = (question or "").strip()
    if not question:
        raise E.param_invalid("请输入问题内容")
    if len(question) > MAX_QUESTION_LENGTH:
        raise E.param_invalid(f"问题长度不能超过 {MAX_QUESTION_LENGTH} 字")

    context = _context(db)
    answer = ""
    model_version = llm.MODEL_RULE

    if llm.available():
        result = llm.chat(
            _build_prompt(context, question),
            system="你是校园负面舆情分析助手，语气专业、简洁，只基于给定数据作答。",
            temperature=0.3,
        )
        if result.ok and result.content:
            answer = result.content
            # 记录真实模型名（如 deepseek-flash），前端展示「DeepSeek 增强（模型名）」
            model_version = llm.format_model_version(result.model)
        else:
            model_version = llm.MODEL_RULE_FALLBACK
    if not answer:
        answer = _rule_answer(context, question)

    references = [
        {"postId": item["id"], "title": item["title"], "riskScore": item["riskScore"]}
        for item in context["riskyPosts"][:5]
    ]
    return {
        "question": question,
        "answer": answer,
        "modelVersion": model_version,
        "llmStatus": llm.llm_status(),
        "references": references,
        "contextSummary": {
            "todayNew": context["today"]["newCount"],
            "todayPending": context["today"]["pendingCount"],
            "avgRiskScore": context["today"]["avgRiskScore"],
            "topicCount": len(context["topics"]),
        },
        "answeredAt": now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# ---------------------------------------------------------------- 消息中心


def list_messages(
    db: Session, user_id: int, *, unread_only: bool = False, page: int = 1, page_size: int = 20
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(SysMessage).where(SysMessage.user_id == user_id, SysMessage.deleted_at.is_(None))
    if unread_only:
        stmt = stmt.where(SysMessage.is_read == 0)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(SysMessage.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return (
        [
            {
                "id": row.id,
                "title": row.title,
                "content": row.content,
                "bizType": row.biz_type,
                "bizId": row.biz_id,
                "isRead": bool(row.is_read),
                "readAt": row.read_at.strftime("%Y-%m-%d %H:%M:%S") if row.read_at else None,
                "createdAt": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else None,
            }
            for row in rows
        ],
        total,
    )


def unread_count(db: Session, user_id: int) -> int:
    return int(
        db.execute(
            select(func.count())
            .select_from(SysMessage)
            .where(
                SysMessage.user_id == user_id,
                SysMessage.is_read == 0,
                SysMessage.deleted_at.is_(None),
            )
        ).scalar_one()
    )


def mark_read(db: Session, user_id: int, message_ids: list[int] | None = None) -> int:
    stmt = select(SysMessage).where(
        SysMessage.user_id == user_id, SysMessage.is_read == 0, SysMessage.deleted_at.is_(None)
    )
    if message_ids:
        stmt = stmt.where(SysMessage.id.in_(message_ids))
    rows = db.execute(stmt).scalars().all()
    for row in rows:
        row.is_read = 1
        row.read_at = now()
    if rows:
        db.flush()
    return len(rows)


def recent_report_link(db: Session, user_id: int) -> dict[str, Any] | None:
    items, _ = report_service.list_tasks(db, created_by=user_id, page=1, page_size=1)
    return items[0] if items else None


def templates() -> list[dict[str, Any]]:
    return TEMPLATES
