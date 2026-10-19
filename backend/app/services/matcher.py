"""关键词匹配引擎：实现「只让负面词入库」核心策略。

对应 FR-008 / R-16 / R-09：
  - jieba 按词匹配而非子串匹配，避免「坑」命中「坑位」；
  - 主体词与负面词需同句或落在 `match_window` 字窗口内；
  - 否定抑制：负面词前 3 字内出现「不/没/无/别/未/莫/勿」则不触发；
  - 白名单短语豁免；
  - 灵敏度（1 低 / 2 中 / 3 高）作用于「疑似负面」所需的权重阈值；
  - 按**主体词**聚合命中权重：同一主体词命中的多个负面词权重累加后判定，
    结果与规则条数无关（避免「同一句话只算一个负面词」的偏差）。
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field

import jieba
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.keyword import MonitorKeywordRule, MonitorNegativeWord, MonitorSubject, MonitorWhitelist

logger = get_logger(__name__)

#: 句末标点（用于同句判定）
SENTENCE_SPLIT = re.compile(r"[。！？!?；;\n\r\t]+")
#: 否定词（前 3 字窗口）
NEGATION_CHARS = ("不", "没", "无", "别", "未", "莫", "勿", "非")
#: 否定窗口长度
NEGATION_WINDOW = 3
#: 疑问句特征（保守集：提问是寻求信息，不是负面断言——FR-008 v1.7 增强）。
#: 注意不收录「什么/怎么样/怎么办」等词，避免误杀「吃的什么东西那么难吃」类真抱怨。
INTERROGATIVE_PATTERN = re.compile(
    r"[？?]\s*$|[吗嘛]\s*[？?。！!]?\s*$|^(请问|求助|咨询|求问|想知道)|"
    r"是否存在|有没有|是不是"
)

DEFAULT_SENSE_LEVEL = 2


def split_sentences(text: str) -> list[tuple[int, int]]:
    """返回句子的 [start, end) 偏移区间。"""
    spans: list[tuple[int, int]] = []
    start = 0
    for match in SENTENCE_SPLIT.finditer(text):
        if match.start() > start:
            spans.append((start, match.start()))
        start = match.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans or [(0, len(text))]


def segment(text: str) -> list[tuple[str, int, int]]:
    """jieba 分词，返回 (词, 起, 止)。"""
    if not text:
        return []
    return [(word, start, end) for word, start, end in jieba.tokenize(text) if word.strip()]


@dataclass
class CompiledRule:
    rule_id: int
    subject_id: int
    subject_word: str
    subject_tokens: list[str]
    negative_word_id: int
    negative_word: str
    weight: float
    match_window: int
    enable_negation: bool
    whitelist: list[str]
    min_weight: float
    owner_dept: str | None = None
    sense_level: int | None = None
    category: str | None = None


@dataclass
class MatchOutcome:
    """匹配结果。`hit=False` 时 `reason` 说明未命中原因（用于导入错误明细与调优）。"""

    hit: bool
    subject_id: int | None = None
    rule_id: int | None = None
    matched_words: list[str] = field(default_factory=list)
    matched_weight: float = 0.0
    owner_dept: str | None = None
    category: str | None = None
    reason: str = ""
    suppressed: list[str] = field(default_factory=list)

    def as_summary(self) -> dict:
        return {
            "hit": self.hit,
            "subjectId": self.subject_id,
            "ruleId": self.rule_id,
            "matchedWords": self.matched_words,
            "matchedWeight": round(self.matched_weight, 2),
            "reason": self.reason,
        }


def _required_weight(base: float, sense_level: int) -> float:
    """灵敏度映射为触发所需权重（R-09）。"""
    if sense_level >= 3:      # 高灵敏：疑似即入库
        return 0.0
    if sense_level <= 1:      # 低灵敏：精准打击
        return base + 1.0
    return base


@dataclass
class _TextContext:
    """一次匹配内复用的分词 / 断句结果（避免在每个主体词、每条规则里重复分词）。"""

    text: str
    segments: list[tuple[str, int, int]]
    segment_words: set[str]
    sentences: list[tuple[int, int]]

    @classmethod
    def of(cls, text: str) -> "_TextContext":
        segments = segment(text)
        return cls(
            text=text,
            segments=segments,
            segment_words={word for word, _, _ in segments},
            sentences=split_sentences(text),
        )

    def sentence_of(self, pos: int) -> tuple[int, int]:
        """返回命中位置所在句的 (起, 止)；落在句间空白时退化为全文。"""
        for span in self.sentences:
            if span[0] <= pos < span[1]:
                return span
        return (0, len(self.text))


class KeywordMatcher:
    """规则编译器：一次编译，多次匹配（批量导入场景复用）。"""

    def __init__(
        self,
        rules: list[CompiledRule],
        global_whitelist: list[str] | None = None,
        sense_level: int = DEFAULT_SENSE_LEVEL,
    ) -> None:
        self.rules = rules
        self.global_whitelist = [w for w in (global_whitelist or []) if w]
        self.sense_level = sense_level
        # 主体词 -> 规则分组，同组权重累加后再判定
        self._groups: dict[int, list[CompiledRule]] = {}
        for rule in rules:
            self._groups.setdefault(rule.subject_id, []).append(rule)

    # ------------------------------------------------------------ 构建

    @classmethod
    def build(cls, db: Session, sense_level: int | None = None) -> "KeywordMatcher":
        subjects = {
            row.id: row
            for row in db.execute(
                select(MonitorSubject).where(
                    MonitorSubject.deleted_at.is_(None), MonitorSubject.is_enabled == 1
                )
            ).scalars()
        }
        words = {
            row.id: row
            for row in db.execute(
                select(MonitorNegativeWord).where(
                    MonitorNegativeWord.deleted_at.is_(None), MonitorNegativeWord.is_enabled == 1
                )
            ).scalars()
        }
        rules: list[CompiledRule] = []
        rows = db.execute(
            select(MonitorKeywordRule).where(
                MonitorKeywordRule.deleted_at.is_(None), MonitorKeywordRule.is_enabled == 1
            )
        ).scalars()
        for row in rows:
            subject = subjects.get(row.subject_id)
            word = words.get(row.negative_word_id)
            if subject is None or word is None:
                continue
            tokens = [subject.word]
            if subject.alias:
                tokens.extend(item.strip() for item in subject.alias.replace("，", ",").split(",") if item.strip())
            rules.append(
                CompiledRule(
                    rule_id=row.id,
                    subject_id=subject.id,
                    subject_word=subject.word,
                    subject_tokens=tokens,
                    negative_word_id=word.id,
                    negative_word=word.word,
                    weight=float(word.weight or 1),
                    match_window=int(row.match_window or 30),
                    enable_negation=bool(row.enable_negation),
                    whitelist=[w.strip() for w in (row.whitelist or "").replace("，", ",").split(",") if w.strip()],
                    min_weight=float(row.min_weight or 0),
                    owner_dept=subject.owner_dept,
                    sense_level=subject.sense_level,
                    category=word.category,
                )
            )
        whitelist = list(
            db.execute(
                select(MonitorWhitelist.phrase).where(
                    MonitorWhitelist.deleted_at.is_(None), MonitorWhitelist.is_enabled == 1
                )
            ).scalars()
        )
        effective_sense = sense_level if sense_level is not None else DEFAULT_SENSE_LEVEL
        logger.info(
            "关键词规则已编译",
            extra={"rule_count": len(rules), "whitelist": len(whitelist), "sense_level": effective_sense},
        )
        return cls(rules, whitelist, effective_sense)

    # ------------------------------------------------------------ 匹配

    def _negated(self, text: str, start: int) -> bool:
        head = text[max(0, start - NEGATION_WINDOW):start]
        return any(char in head for char in NEGATION_CHARS)

    def _find_all(self, text: str, needle: str) -> list[int]:
        positions: list[int] = []
        idx = text.find(needle)
        while idx != -1:
            positions.append(idx)
            idx = text.find(needle, idx + max(1, len(needle)))
        return positions

    @staticmethod
    def _is_foreign_compound(neg_pos: int, word: str, segments: list[tuple[str, int, int]]) -> bool:
        """判断负面词是否只是某个「语义不同」的复合词的一部分。

        仅当负面词并非落在该词尾部时才视为无关复合词：
          - 「坑位」中的「坑」-> 抑制（不同语义）
          - 「太坑」「很难吃」中的「坑 / 难吃」-> 保留（尾部，仍是负面语义）
        """
        word_end = neg_pos + len(word)
        for token, start, end in segments:
            if token == word or not (start <= neg_pos < end):
                continue
            return word_end != end
        return False

    def match(self, title: str, content: str) -> MatchOutcome:
        """返回权重最高的命中主体；无命中时说明被抑制的原因。

        实现分三层，便于单测与替换：
          `_TextContext`（分词/断句一次算好）→ `_match_subject`（单主体聚合打分）
          → `_accept_hit`（单次负面词出现的否定/复合词/窗口/疑问句/白名单判定）。
        """
        text = f"{title or ''}。{content or ''}"
        if not text.strip() or not self.rules:
            return MatchOutcome(hit=False, reason="无可用规则或正文为空")

        ctx = _TextContext.of(text)
        best: MatchOutcome | None = None
        suppressed: list[str] = []

        # 按主体词聚合：同一主体词命中的多个负面词权重累加（更贴近人工判断）
        for subject_id, group in self._groups.items():
            outcome = self._match_subject(ctx, subject_id, group, suppressed)
            if outcome is not None and (best is None or outcome.matched_weight > best.matched_weight):
                best = outcome

        if best is not None:
            best.suppressed = list(dict.fromkeys(suppressed))
            return best

        reason = "未命中主体词 + 负面词组合"
        if suppressed:
            reason = "命中被抑制：" + "、".join(dict.fromkeys(suppressed))[:180]
        return MatchOutcome(hit=False, reason=reason, suppressed=list(dict.fromkeys(suppressed)))

    def _match_subject(
        self,
        ctx: "_TextContext",
        subject_id: int,
        group: list[CompiledRule],
        suppressed: list[str],
    ) -> MatchOutcome | None:
        """单个主体词的聚合判定：主体词出现 → 逐条负面词累加权重 → 灵敏度阈值。"""
        tokens = list(dict.fromkeys(token for rule in group for token in rule.subject_tokens))
        subject_positions: list[int] = []
        for token in tokens:
            if token in ctx.text:
                subject_positions.extend(self._find_all(ctx.text, token))
        if not subject_positions:
            return None
        subject_sentences = {ctx.sentence_of(pos) for pos in subject_positions}

        matched_words: list[str] = []
        weight_sum = 0.0
        matched_rule_id: int | None = None
        min_weight_base = 0.0
        sense_override: int | None = None

        for rule in group:
            min_weight_base = max(min_weight_base, rule.min_weight)
            if sense_override is None:
                sense_override = rule.sense_level

            for neg_pos in self._find_all(ctx.text, rule.negative_word):
                if not self._accept_hit(ctx, rule, neg_pos, subject_positions, subject_sentences, suppressed):
                    continue
                if rule.negative_word not in matched_words:
                    matched_words.append(rule.negative_word)
                weight_sum += rule.weight
                matched_rule_id = matched_rule_id or rule.rule_id

        if not matched_words:
            return None

        sense = sense_override or self.sense_level
        if weight_sum < _required_weight(min_weight_base, sense):
            suppressed.append(f"低于阈值:{group[0].subject_word}")
            return None

        return MatchOutcome(
            hit=True,
            subject_id=subject_id,
            rule_id=matched_rule_id,
            matched_words=matched_words,
            matched_weight=round(weight_sum, 2),
            owner_dept=group[0].owner_dept,
            category=group[0].category,
            reason="命中「主体词 + 负面词」组合",
        )

    def _accept_hit(
        self,
        ctx: "_TextContext",
        rule: CompiledRule,
        neg_pos: int,
        subject_positions: list[int],
        subject_sentences: set[tuple[int, int]],
        suppressed: list[str],
    ) -> bool:
        """单次负面词出现是否构成有效命中；被抑制时把原因记入 `suppressed`。"""
        # 否定优先判定：命中否定视为正向/中性表达，直接跳过
        if rule.enable_negation and self._negated(ctx.text, neg_pos):
            suppressed.append(f"否定:{rule.negative_word}")
            return False

        if rule.negative_word not in ctx.segment_words and self._is_foreign_compound(
            neg_pos, rule.negative_word, ctx.segments
        ):
            suppressed.append(f"复合词:{rule.negative_word}")
            return False

        span = ctx.sentence_of(neg_pos)
        if span not in subject_sentences:
            distance = min(abs(neg_pos - pos) for pos in subject_positions)
            if distance > rule.match_window:
                return False

        context = ctx.text[span[0]:span[1]]
        # 疑问句抑制：提问是寻求信息，不构成负面断言（v1.7 增强）
        if INTERROGATIVE_PATTERN.search(context):
            suppressed.append(f"疑问句:{rule.negative_word}")
            return False
        if any(phrase and phrase in context for phrase in self.global_whitelist):
            suppressed.append(f"白名单:{rule.negative_word}")
            return False
        if any(phrase and phrase in context for phrase in rule.whitelist):
            suppressed.append(f"规则白名单:{rule.negative_word}")
            return False
        return True


# ---------------------------------------------------------------- 进程内缓存

_cache_lock = threading.Lock()
_cached: tuple[float, KeywordMatcher] | None = None
_CACHE_TTL_SECONDS = 60


def get_matcher(db: Session, sense_level: int | None = None) -> KeywordMatcher:
    """带 TTL 的规则缓存；关键词变更后调用 `invalidate_matcher()` 立即失效。"""
    import time

    global _cached
    now_ts = time.time()
    with _cache_lock:
        if _cached is not None and now_ts - _cached[0] < _CACHE_TTL_SECONDS:
            matcher = _cached[1]
            if sense_level is None or matcher.sense_level == sense_level:
                return matcher
        matcher = KeywordMatcher.build(db, sense_level)
        _cached = (now_ts, matcher)
        return matcher


def invalidate_matcher() -> None:
    global _cached
    with _cache_lock:
        _cached = None
