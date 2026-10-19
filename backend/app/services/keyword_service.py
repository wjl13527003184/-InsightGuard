"""关键词服务：主体词、负面触发词、组合规则、白名单、命中统计与 AI 推荐。

对应 FR-007 / FR-009 / EDGE-007 / EDGE-028。
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.timeutil import day_start, now, today
from app.models.keyword import (
    MonitorKeywordRule,
    MonitorNegativeWord,
    MonitorSubject,
    MonitorWhitelist,
)
from app.models.post import YuqingPost
from app.services import llm
from app.services.matcher import get_matcher, invalidate_matcher, segment

#: 推荐时过滤的通用停用词
STOPWORDS = {
    "学校", "学生", "今天", "昨天", "明天", "我们", "他们", "你们", "这个", "那个", "就是",
    "已经", "还是", "真的", "感觉", "而且", "但是", "因为", "所以", "现在", "什么", "怎么",
    "可以", "一个", "没有", "不是", "自己", "大家", "一起", "知道", "觉得", "应该", "问题",
}


# ---------------------------------------------------------------- 主体词


def list_subjects(
    db: Session, *, keyword: str | None = None, is_enabled: int | None = None,
    page: int = 1, page_size: int = 20,
) -> tuple[list[MonitorSubject], int]:
    stmt = select(MonitorSubject).where(MonitorSubject.deleted_at.is_(None))
    if keyword:
        stmt = stmt.where(MonitorSubject.word.like(f"%{keyword}%"))
    if is_enabled is not None:
        stmt = stmt.where(MonitorSubject.is_enabled == is_enabled)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(stmt.order_by(MonitorSubject.id.desc()).offset((page - 1) * page_size).limit(page_size))
        .scalars()
        .all()
    )
    return list(rows), int(total)


def create_subject(db: Session, payload: dict[str, Any]) -> MonitorSubject:
    word = (payload.get("word") or "").strip()
    if not word:
        raise E.param_invalid("主体词不能为空")
    exists = db.execute(
        select(MonitorSubject.id).where(MonitorSubject.word == word, MonitorSubject.deleted_at.is_(None))
    ).scalar_one_or_none()
    if exists:
        raise E.duplicate(f"主体词「{word}」已存在")
    row = MonitorSubject(
        word=word,
        alias=payload.get("alias"),
        category=payload.get("category"),
        owner_dept=payload.get("ownerDept"),
        sense_level=payload.get("senseLevel"),
        is_enabled=1 if payload.get("isEnabled", True) else 0,
        ext_json=payload.get("extJson"),
    )
    db.add(row)
    db.flush()
    invalidate_matcher()
    return row


def update_subject(db: Session, subject_id: int, payload: dict[str, Any]) -> MonitorSubject:
    row = db.get(MonitorSubject, subject_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("主体词不存在")
    if payload.get("version") is not None and row.version != int(payload["version"]):
        raise E.version_conflict()
    if "word" in payload and payload["word"]:
        new_word = payload["word"].strip()
        if new_word != row.word:
            dup = db.execute(
                select(MonitorSubject.id).where(
                    MonitorSubject.word == new_word, MonitorSubject.deleted_at.is_(None)
                )
            ).scalar_one_or_none()
            if dup:
                raise E.duplicate(f"主体词「{new_word}」已存在")
        row.word = new_word
    for field, column in (("alias", "alias"), ("category", "category"), ("ownerDept", "owner_dept")):
        if field in payload:
            setattr(row, column, payload[field])
    if "senseLevel" in payload:
        row.sense_level = payload["senseLevel"]
    if "isEnabled" in payload:
        row.is_enabled = 1 if payload["isEnabled"] else 0
    row.version = (row.version or 1) + 1
    invalidate_matcher()
    return row


def delete_subject(db: Session, subject_id: int) -> None:
    row = db.get(MonitorSubject, subject_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("主体词不存在")
    refs = db.execute(
        select(func.count()).select_from(MonitorKeywordRule).where(
            MonitorKeywordRule.subject_id == subject_id, MonitorKeywordRule.deleted_at.is_(None)
        )
    ).scalar_one()
    if refs:
        raise E.referenced(f"该主体词已被 {refs} 条组合规则引用，请先解除引用")
    row.deleted_at = now()
    invalidate_matcher()


# ---------------------------------------------------------------- 负面词


def list_negative_words(
    db: Session, *, keyword: str | None = None, is_enabled: int | None = None,
    page: int = 1, page_size: int = 20,
) -> tuple[list[MonitorNegativeWord], int]:
    stmt = select(MonitorNegativeWord).where(MonitorNegativeWord.deleted_at.is_(None))
    if keyword:
        stmt = stmt.where(MonitorNegativeWord.word.like(f"%{keyword}%"))
    if is_enabled is not None:
        stmt = stmt.where(MonitorNegativeWord.is_enabled == is_enabled)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(
            stmt.order_by(MonitorNegativeWord.hit_count.desc(), MonitorNegativeWord.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


def create_negative_word(db: Session, payload: dict[str, Any]) -> MonitorNegativeWord:
    word = (payload.get("word") or "").strip()
    if not word:
        raise E.param_invalid("负面词不能为空")
    exists = db.execute(
        select(MonitorNegativeWord.id).where(
            MonitorNegativeWord.word == word, MonitorNegativeWord.deleted_at.is_(None)
        )
    ).scalar_one_or_none()
    if exists:
        raise E.duplicate(f"负面词「{word}」已存在")
    row = MonitorNegativeWord(
        word=word,
        weight=Decimal(str(payload.get("weight", 1))),
        category=payload.get("category"),
        source=payload.get("source", "manual"),
        is_enabled=1 if payload.get("isEnabled", True) else 0,
        ext_json=payload.get("extJson"),
    )
    db.add(row)
    db.flush()
    invalidate_matcher()
    return row


def update_negative_word(db: Session, word_id: int, payload: dict[str, Any]) -> MonitorNegativeWord:
    row = db.get(MonitorNegativeWord, word_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("负面词不存在")
    if payload.get("version") is not None and row.version != int(payload["version"]):
        raise E.version_conflict()
    if payload.get("word"):
        new_word = payload["word"].strip()
        if new_word != row.word:
            dup = db.execute(
                select(MonitorNegativeWord.id).where(
                    MonitorNegativeWord.word == new_word, MonitorNegativeWord.deleted_at.is_(None)
                )
            ).scalar_one_or_none()
            if dup:
                raise E.duplicate(f"负面词「{new_word}」已存在")
        row.word = new_word
    if "weight" in payload and payload["weight"] is not None:
        row.weight = Decimal(str(payload["weight"]))
    if "category" in payload:
        row.category = payload["category"]
    if "isEnabled" in payload:
        row.is_enabled = 1 if payload["isEnabled"] else 0
    row.version = (row.version or 1) + 1
    invalidate_matcher()
    return row


def delete_negative_word(db: Session, word_id: int) -> None:
    row = db.get(MonitorNegativeWord, word_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("负面词不存在")
    refs = db.execute(
        select(func.count()).select_from(MonitorKeywordRule).where(
            MonitorKeywordRule.negative_word_id == word_id, MonitorKeywordRule.deleted_at.is_(None)
        )
    ).scalar_one()
    if refs:
        raise E.referenced(f"该负面词已被 {refs} 条组合规则引用，请先解除引用")
    row.deleted_at = now()
    invalidate_matcher()


# ---------------------------------------------------------------- 组合规则


def list_rules(
    db: Session, *, subject_id: int | None = None, page: int = 1, page_size: int = 20
) -> tuple[list[dict[str, Any]], int]:
    stmt = (
        select(MonitorKeywordRule, MonitorSubject.word, MonitorNegativeWord.word, MonitorNegativeWord.weight)
        .join(MonitorSubject, MonitorSubject.id == MonitorKeywordRule.subject_id)
        .join(MonitorNegativeWord, MonitorNegativeWord.id == MonitorKeywordRule.negative_word_id)
        .where(MonitorKeywordRule.deleted_at.is_(None))
    )
    if subject_id:
        stmt = stmt.where(MonitorKeywordRule.subject_id == subject_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(MonitorKeywordRule.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    items = [
        {
            "id": rule.id,
            "subjectId": rule.subject_id,
            "subjectWord": subject_word,
            "negativeWordId": rule.negative_word_id,
            "negativeWord": negative_word,
            "weight": float(neg_weight or 0),
            "matchWindow": rule.match_window,
            "enableNegation": bool(rule.enable_negation),
            "whitelist": rule.whitelist,
            "minWeight": float(rule.min_weight or 0),
            "isEnabled": bool(rule.is_enabled),
            "hitCount": rule.hit_count,
            "version": rule.version,
        }
        for rule, subject_word, negative_word, neg_weight in rows
    ]
    return items, int(total)


def upsert_rule(db: Session, payload: dict[str, Any], rule_id: int | None = None) -> MonitorKeywordRule:
    subject_id = payload.get("subjectId")
    word_id = payload.get("negativeWordId")
    if not subject_id or not word_id:
        raise E.param_invalid("主体词与负面词必填")
    subject = db.get(MonitorSubject, int(subject_id))
    word = db.get(MonitorNegativeWord, int(word_id))
    if subject is None or subject.deleted_at is not None:
        raise E.not_found("主体词不存在")
    if word is None or word.deleted_at is not None:
        raise E.not_found("负面词不存在")

    if rule_id:
        row = db.get(MonitorKeywordRule, rule_id)
        if row is None or row.deleted_at is not None:
            raise E.not_found("组合规则不存在")
        if payload.get("version") is not None and row.version != int(payload["version"]):
            raise E.version_conflict()
    else:
        row = db.execute(
            select(MonitorKeywordRule).where(
                MonitorKeywordRule.subject_id == int(subject_id),
                MonitorKeywordRule.negative_word_id == int(word_id),
                MonitorKeywordRule.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if row is not None:
            raise E.duplicate("该「主体词 + 负面词」组合规则已存在")
        row = MonitorKeywordRule(subject_id=int(subject_id), negative_word_id=int(word_id))
        db.add(row)

    if payload.get("matchWindow") is not None:
        window = int(payload["matchWindow"])
        if window < 0 or window > 500:
            raise E.param_invalid("匹配窗口需在 0-500 字之间")
        row.match_window = window
    if "enableNegation" in payload:
        row.enable_negation = 1 if payload["enableNegation"] else 0
    if "whitelist" in payload:
        row.whitelist = payload["whitelist"]
    if payload.get("minWeight") is not None:
        row.min_weight = Decimal(str(payload["minWeight"]))
    if "isEnabled" in payload:
        row.is_enabled = 1 if payload["isEnabled"] else 0
    row.version = (row.version or 1) + 1
    db.flush()
    invalidate_matcher()
    return row


def delete_rule(db: Session, rule_id: int) -> None:
    row = db.get(MonitorKeywordRule, rule_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("组合规则不存在")
    row.deleted_at = now()
    invalidate_matcher()


# ---------------------------------------------------------------- 白名单


def list_whitelist(db: Session) -> list[MonitorWhitelist]:
    return list(
        db.execute(
            select(MonitorWhitelist)
            .where(MonitorWhitelist.deleted_at.is_(None))
            .order_by(MonitorWhitelist.id.desc())
        ).scalars()
    )


def create_whitelist(db: Session, phrase: str, reason: str | None = None) -> MonitorWhitelist:
    phrase = (phrase or "").strip()
    if not phrase:
        raise E.param_invalid("白名单短语不能为空")
    dup = db.execute(
        select(MonitorWhitelist.id).where(
            MonitorWhitelist.phrase == phrase, MonitorWhitelist.deleted_at.is_(None)
        )
    ).scalar_one_or_none()
    if dup:
        raise E.duplicate(f"白名单短语「{phrase}」已存在")
    row = MonitorWhitelist(phrase=phrase, reason=reason)
    db.add(row)
    db.flush()
    invalidate_matcher()
    return row


def delete_whitelist(db: Session, item_id: int) -> None:
    row = db.get(MonitorWhitelist, item_id)
    if row is None or row.deleted_at is not None:
        raise E.not_found("白名单不存在")
    row.deleted_at = now()
    invalidate_matcher()


# ---------------------------------------------------------------- 统计与推荐


def keyword_stats(db: Session, *, days: int = 7, subject_id: int | None = None) -> dict[str, Any]:
    """关键词命中统计与趋势（FR-007）。"""
    start = day_start(today()) - timedelta(days=days - 1)
    subjects, _ = list_subjects(db, page=1, page_size=200)
    words, _ = list_negative_words(db, page=1, page_size=200)

    stmt = (
        select(YuqingPost.subject_id, func.count().label("cnt"))
        .where(YuqingPost.deleted_at.is_(None), YuqingPost.collect_time >= start)
        .group_by(YuqingPost.subject_id)
    )
    if subject_id:
        stmt = stmt.where(YuqingPost.subject_id == subject_id)
    counts = {row[0]: int(row[1]) for row in db.execute(stmt).all()}

    trend_stmt = (
        select(func.date(YuqingPost.collect_time).label("d"), func.count().label("cnt"))
        .where(YuqingPost.deleted_at.is_(None), YuqingPost.collect_time >= start)
        .group_by(func.date(YuqingPost.collect_time))
        .order_by(func.date(YuqingPost.collect_time))
    )
    if subject_id:
        trend_stmt = trend_stmt.where(YuqingPost.subject_id == subject_id)
    trend = [{"date": str(row[0]), "count": int(row[1])} for row in db.execute(trend_stmt).all()]

    return {
        "rangeDays": days,
        "subjects": [
            {
                "id": row.id,
                "word": row.word,
                "isEnabled": bool(row.is_enabled),
                "hitCount": int(row.hit_count or 0),
                "recentHitCount": counts.get(row.id, 0),
                "lastHitAt": row.last_hit_at.strftime("%Y-%m-%d %H:%M:%S") if row.last_hit_at else None,
            }
            for row in subjects
        ],
        "negativeWords": [
            {
                "id": row.id,
                "word": row.word,
                "weight": float(row.weight or 0),
                "category": row.category,
                "source": row.source,
                "isEnabled": bool(row.is_enabled),
                "hitCount": int(row.hit_count or 0),
            }
            for row in words
        ],
        "trend": trend,
    }


def _subject_tokens(subject: MonitorSubject) -> list[str]:
    """主体词 + 别名（用户可能在别名里混用中英文逗号）。"""
    tokens = [subject.word]
    if subject.alias:
        tokens.extend(item.strip() for item in subject.alias.replace("，", ",").split(",") if item.strip())
    return tokens


def _existing_negative_words(db: Session) -> set[str]:
    """已存在的负面词集合，用于推荐时去重（含软删恢复前的记录）。"""
    return {
        row
        for row in db.execute(
            select(MonitorNegativeWord.word).where(MonitorNegativeWord.deleted_at.is_(None))
        ).scalars()
    }


def _cooccurrence_candidates(
    contents: list[Any], exclude: set[str], top_n: int
) -> list[dict[str, Any]]:
    """共现词频统计：过滤单字、纯数字、停用词、主体词与已有负面词。"""
    counter: Counter[str] = Counter()
    for title, content in contents:
        text = f"{title or ''} {content or ''}"
        for word, _start, _end in segment(text):
            if len(word) < 2 or word in STOPWORDS or word in exclude or word.isdigit():
                continue
            counter[word] += 1
    return [{"word": word, "count": count} for word, count in counter.most_common(top_n * 3)]


def _ai_candidates(
    candidates: list[dict[str, Any]], existing: set[str], top_n: int
) -> list[dict[str, Any]]:
    """LLM 二次筛选与命名；不可用、返回非法或全被去重时返回空列表（由调用方回落词频结果）。"""
    if not (llm.available() and candidates):
        return []
    candidate_text = "，".join(f"{item['word']}({item['count']})" for item in candidates)
    prompt = (
        "以下是从校园舆情语料中统计出的高频词，请挑选出真正具有负面语义倾向的词，"
        f"最多 {top_n} 个，并为每个词给出权重(0.5-2.0)与分类(价格/卫生/服务/安全/其他)。\n"
        f"候选词（词,出现次数）：{candidate_text}\n"
        '仅输出 JSON，形如 {"words":[{"word":"太贵","weight":1.5,"category":"价格"}]}'
    )
    data = llm.chat_json(prompt, system="你是校园舆情分析助手，只输出 JSON。")
    if not (data and isinstance(data.get("words"), list)):
        return []
    picked: list[dict[str, Any]] = []
    for item in data["words"][:top_n]:
        word = str(item.get("word", "")).strip()
        if not word or word in existing:
            continue
        picked.append(
            {
                "word": word,
                "weight": float(item.get("weight", 1) or 1),
                "category": item.get("category") or "其他",
                "source": "ai_recommend",
            }
        )
    return picked


def recommend_negative_words(db: Session, *, subject_id: int, top_n: int = 10) -> dict[str, Any]:
    """基于语料共现词频推荐负面词；LLM 可用时用于筛选与命名（FR-009）。

    降级口径：LLM 未启用、调用失败或结果全被去重时，直接返回词频候选
    （`source=frequency`），不影响接口可用性。
    """
    subject = db.get(MonitorSubject, subject_id)
    if subject is None or subject.deleted_at is not None:
        raise E.not_found("主体词不存在")

    existing = _existing_negative_words(db)
    contents = db.execute(
        select(YuqingPost.title, YuqingPost.content)
        .where(YuqingPost.deleted_at.is_(None), YuqingPost.subject_id == subject_id)
        .order_by(YuqingPost.id.desc())
        .limit(500)
    ).all()

    candidates = _cooccurrence_candidates(contents, existing | set(_subject_tokens(subject)), top_n)
    picked = _ai_candidates(candidates, existing, top_n)
    if picked:
        return {
            "subjectId": subject_id,
            "subjectWord": subject.word,
            "sampleSize": len(contents),
            "source": "ai",
            "note": "由 DeepSeek 基于共现词与语义筛选",
            "candidates": picked,
        }

    return {
        "subjectId": subject_id,
        "subjectWord": subject.word,
        "sampleSize": len(contents),
        "source": "frequency",
        "note": "基于共现词频统计推荐（AI 增强未启用或调用失败）",
        "candidates": [
            {"word": item["word"], "weight": 1.0, "category": "其他", "source": "manual", "count": item["count"]}
            for item in candidates[:top_n]
        ],
    }


def apply_recommendations(db: Session, words: list[dict[str, Any]]) -> list[MonitorNegativeWord]:
    created: list[MonitorNegativeWord] = []
    for item in words:
        word = (item.get("word") or "").strip()
        if not word:
            continue
        exists = db.execute(
            select(MonitorNegativeWord.id).where(
                MonitorNegativeWord.word == word, MonitorNegativeWord.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if exists:
            continue
        row = MonitorNegativeWord(
            word=word,
            weight=Decimal(str(item.get("weight", 1) or 1)),
            category=item.get("category") or "其他",
            source="ai_recommend",
        )
        db.add(row)
        created.append(row)
    if created:
        db.flush()
        invalidate_matcher()
    return created


def refresh_hit_counters(db: Session) -> None:
    """按当前有效舆情刷新主体词命中数（供定时任务调用）。"""
    rows = db.execute(
        select(YuqingPost.subject_id, func.count())
        .where(YuqingPost.deleted_at.is_(None), YuqingPost.subject_id.isnot(None))
        .group_by(YuqingPost.subject_id)
    ).all()
    for subject_id, count in rows:
        subject = db.get(MonitorSubject, subject_id)
        if subject is not None:
            subject.hit_count = int(count)


def matcher_rule_count(db: Session) -> int:
    return len(get_matcher(db).rules)


def bulk_delete_rules(db: Session, rule_ids: list[int]) -> int:
    if not rule_ids:
        return 0
    result = db.execute(
        delete(MonitorKeywordRule).where(
            MonitorKeywordRule.id.in_(rule_ids), MonitorKeywordRule.deleted_at.is_(None)
        )
    )
    invalidate_matcher()
    return int(result.rowcount or 0)
