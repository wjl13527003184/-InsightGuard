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
from app.models.keyword import (
    MonitorKeywordRule,
    MonitorNegativeWord,
    MonitorNegativeWordAlias,
    MonitorSubject,
    MonitorWhitelist,
)
from app.services.text_norm import Normalized, normalize, tolerant_pattern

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
    #: 变体/近义/错字写法（v1.27）：[(写法, variant_type)]
    aliases: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class FieldHit:
    """一次具体命中：落在哪个字段、哪个词、哪种写法、原文位置（v1.27）。"""

    field: str
    term: str
    matched: str
    variant: str
    pos: int

    def as_dict(self) -> dict:
        return {
            "field": self.field,
            "term": self.term,
            "matched": self.matched,
            "variant": self.variant,
            "pos": self.pos,
        }


@dataclass
class MatchOutcome:
    """匹配结果。`hit=False` 时 `reason` 说明未命中原因（用于导入错误明细与调优）。"""

    hit: bool
    subject_id: int | None = None
    rule_id: int | None = None
    matched_words: list[str] = field(default_factory=list)
    matched_weight: float = 0.0
    #: 不同负面词的权重和（同一词重复出现不重复计，用于审核分级）
    unique_weight: float = 0.0
    owner_dept: str | None = None
    category: str | None = None
    reason: str = ""
    suppressed: list[str] = field(default_factory=list)
    #: 分字段命中明细与去重后的字段/变体类型（v1.27 内容审核）
    hits: list[FieldHit] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)
    variants: list[str] = field(default_factory=list)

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
    """一次匹配内复用的分词 / 断句 / 归一化结果。

    分词与断句用**原文**（否定窗口、同句判定、复合词判断都依赖原始语序），
    查找负面词用**归一化文本**（还原「曝 光」「曝*光」「繁體」「零宽字符」等规避写法），
    命中下标经 `norm.origin()` 映射回原文，后续判定口径不变。
    """

    text: str
    segments: list[tuple[str, int, int]]
    segment_words: set[str]
    sentences: list[tuple[int, int]]
    norm: Normalized
    field_spans: tuple[tuple[str, int, int], ...] = ()

    @classmethod
    def of(cls, text: str, field_spans: tuple[tuple[str, int, int], ...] = ()) -> "_TextContext":
        segments = segment(text)
        return cls(
            text=text,
            segments=segments,
            segment_words={word for word, _, _ in segments},
            sentences=split_sentences(text),
            norm=normalize(text),
            field_spans=field_spans,
        )

    def sentence_of(self, pos: int) -> tuple[int, int]:
        """返回命中位置所在句的 (起, 止)；落在句间空白时退化为全文。"""
        for span in self.sentences:
            if span[0] <= pos < span[1]:
                return span
        return (0, len(self.text))

    def field_of(self, pos: int) -> str:
        """命中位置属于哪个字段（title / content / comments）。"""
        for name, start, end in self.field_spans:
            if start <= pos < end:
                return name
        return "content"


def _compose_text(
    title: str | None,
    content: str | None,
    comments: str | None = None,
) -> tuple[str, tuple[tuple[str, int, int], ...]]:
    """拼出审核全文并记录字段区间（v1.27 分字段审核）。

    返回值第二项形如 `(("title", 0, 12), ("content", 13, 120), ("comments", 121, 200))`，
    命中位置落在哪个区间就归属哪个字段。用「。」连接，与 v1.9 的
    `f"{title}。{content}"` 完全一致，历史行为不变。
    """
    parts: list[str] = []
    spans: list[tuple[str, int, int]] = []
    offset = 0
    for name, value in (("title", title), ("content", content), ("comments", comments)):
        segment_text = (value or "").strip()
        if not segment_text:
            continue
        parts.append(segment_text)
        spans.append((name, offset, offset + len(segment_text)))
        offset += len(segment_text) + 1
    return "。".join(parts), tuple(spans)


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
        # 变体 / 近义 / 错字写法（v1.27）：按负面词聚合，命中权重沿用主词
        alias_map: dict[int, list[tuple[str, str]]] = {}
        alias_rows = db.execute(
            select(MonitorNegativeWordAlias).where(
                MonitorNegativeWordAlias.deleted_at.is_(None),
                MonitorNegativeWordAlias.is_enabled == 1,
            )
        ).scalars()
        for alias_row in alias_rows:
            text = (alias_row.alias or "").strip()
            if text:
                alias_map.setdefault(alias_row.word_id, []).append(
                    (text, alias_row.variant_type or "synonym")
                )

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
                    aliases=alias_map.get(word.id, []),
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

    def _find_occurrences(
        self,
        ctx: "_TextContext",
        word: str,
        aliases: list[tuple[str, str]] | None = None,
    ) -> list[tuple[int, str, str]]:
        """在归一化文本里定位词及其变体，返回 [(原文位置, 变体类型, 命中片段)]（v1.27）。

        归一化还原插字符/全半角/零宽/繁体；`inserted` 变体额外容忍插汉字（「曝个光」）。
        命中的位置统一换算回原文，后续否定/同句/窗口/白名单判定口径不变。
        """
        found: list[tuple[int, str, str]] = []
        seen: set[int] = set()
        for needle, variant in [(word, "exact"), *(aliases or [])]:
            if not needle:
                continue
            idx = ctx.norm.text.find(needle)
            while idx != -1:
                pos = ctx.norm.origin(idx)
                if pos not in seen:
                    seen.add(pos)
                    found.append((pos, variant, needle))
                idx = ctx.norm.text.find(needle, idx + max(1, len(needle)))
        pattern = tolerant_pattern(word)
        if pattern is not None:
            for match in pattern.finditer(ctx.norm.text):
                pos = ctx.norm.origin(match.start())
                if pos in seen:
                    continue
                seen.add(pos)
                found.append((pos, "inserted", match.group(0)))
        return sorted(found)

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

    def fingerprint(self) -> str:
        """规则指纹（规则条数 + 词表/变体哈希），写入审核流水用于追溯「当时哪版规则」（v1.27）。"""
        import hashlib

        parts = [
            "|".join(
                [
                    str(rule.subject_id),
                    rule.negative_word,
                    f"{rule.weight:.2f}",
                    ",".join(alias for alias, _variant in rule.aliases),
                ]
            )
            for rule in self.rules
        ]
        digest = hashlib.sha1("\n".join(sorted(parts)).encode("utf-8")).hexdigest()[:8]
        return f"r{len(self.rules)}-{digest}"

    def match(self, title: str, content: str, comments: str | None = None) -> MatchOutcome:
        """返回权重最高的命中主体；无命中时说明被抑制的原因。

        实现分三层，便于单测与替换：
          `_TextContext`（分词/断句/归一化一次算好）→ `_match_subject`（单主体聚合打分）
          → `_accept_hit`（单次负面词出现的否定/复合词/窗口/疑问句/白名单判定）。

        v1.27：`comments` 成为独立的第三字段，命中结果带 `fields`，能回答
        「风险是在标题、正文还是评论里」。
        """
        text, field_spans = _compose_text(title, content, comments)
        if not text.strip() or not self.rules:
            return MatchOutcome(hit=False, reason="无可用规则或正文为空")

        ctx = _TextContext.of(text, field_spans)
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
            subject_positions.extend(pos for pos, _variant, _matched in self._find_occurrences(ctx, token))
        if not subject_positions:
            return None
        subject_sentences = {ctx.sentence_of(pos) for pos in subject_positions}

        matched_words: list[str] = []
        weight_sum = 0.0
        unique_weight = 0.0
        hits: list[FieldHit] = []
        matched_rule_id: int | None = None
        min_weight_base = 0.0
        sense_override: int | None = None

        for rule in group:
            min_weight_base = max(min_weight_base, rule.min_weight)
            if sense_override is None:
                sense_override = rule.sense_level

            for neg_pos, variant, matched_text in self._find_occurrences(
                ctx, rule.negative_word, rule.aliases
            ):
                if not self._accept_hit(
                    ctx, rule, neg_pos, subject_positions, subject_sentences, suppressed, variant
                ):
                    continue
                if rule.negative_word not in matched_words:
                    matched_words.append(rule.negative_word)
                    unique_weight += rule.weight
                weight_sum += rule.weight
                matched_rule_id = matched_rule_id or rule.rule_id
                # 原文里不连续（靠归一化还原）时标 `normalized`，让流水看得出命中方式
                raw_exact = ctx.text[neg_pos:neg_pos + len(rule.negative_word)] == rule.negative_word
                variant_label = variant if (variant != "exact" or raw_exact) else "normalized"
                hits.append(
                    FieldHit(
                        field=ctx.field_of(neg_pos),
                        term=rule.negative_word,
                        matched=matched_text,
                        variant=variant_label,
                        pos=neg_pos,
                    )
                )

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
            unique_weight=round(unique_weight, 2),
            owner_dept=group[0].owner_dept,
            category=group[0].category,
            reason="命中「主体词 + 负面词」组合",
            hits=hits,
            fields=list(dict.fromkeys(hit.field for hit in hits)),
            variants=list(dict.fromkeys(hit.variant for hit in hits)),
        )

    def _accept_hit(
        self,
        ctx: "_TextContext",
        rule: CompiledRule,
        neg_pos: int,
        subject_positions: list[int],
        subject_sentences: set[tuple[int, int]],
        suppressed: list[str],
        variant: str = "exact",
    ) -> bool:
        """单次负面词出现是否构成有效命中；被抑制时把原因记入 `suppressed`。"""
        # 否定优先判定：命中否定视为正向/中性表达，直接跳过
        if rule.enable_negation and self._negated(ctx.text, neg_pos):
            suppressed.append(f"否定:{rule.negative_word}")
            return False

        # 复合词抑制只在「原文里连续出现该词」时判定：归一化命中（「曝 光」「曝*光」）
        # 与插字命中（「曝个光」）在原文里本就被拆开，按分词边界判复合词会全部误杀
        raw_exact = ctx.text[neg_pos:neg_pos + len(rule.negative_word)] == rule.negative_word
        if (
            raw_exact
            and rule.negative_word not in ctx.segment_words
            and self._is_foreign_compound(neg_pos, rule.negative_word, ctx.segments)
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
