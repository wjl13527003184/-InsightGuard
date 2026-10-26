"""文本归一化与规避写法识别（v1.27 内容审核）。

审核要抓的「规避写法」在这套语料里主要是四类：

1. **插字符**：`曝 光` / `曝*光` / `曝　光` / `曝\n光` —— 归一化时丢弃分隔符即还原；
2. **全半角与不可见字符**：`曝\u200b光` / 全角标点 —— NFKC + 去零宽；
3. **繁体**：`難吃` / `亂收費` —— 内置常用字繁→简表（不引第三方依赖）；
4. **插汉字**：`曝个光` / `投述` —— 归一化后仍插着汉字，用「容忍 N 个字」的正则兜。

设计取舍：
- 归一化只做**无损**变换（不删汉字、不改词序），并保留「归一文本下标 → 原文下标」
  的映射，命中后能精确回到原文位置，否定词窗口、同句判定、白名单仍按原文语义走；
- 繁简表只覆盖高频负面语汇用字（约 90 字），覆盖不全时按原文精确匹配，不会误伤；
- 拼音/谐音不做（需要 pypinyin 依赖），同音错字靠 `monitor_negative_word_alias`
  的 `typo` 别名手工维护。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

#: 零宽与不可见字符（常见于平台侧「防折叠」注入）
INVISIBLE = {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad", "\u180e"}

#: 分隔符与装饰性符号：空白、全角空格、常见中英标点、强调符号
SEPARATOR = re.compile(
    r"[\s\u3000·•・‧*\-_—–~～|/\\.,，、。!！?？:：;；'\"“”‘’`^"
    r"()（）\[\]【】{}｛｝<>《》〈〉@#$%&+=]+"
)

#: 高频繁体字 → 简体（校园负面语汇用字为主，约 90 字，覆盖不到时退化为精确匹配）
TRAD_TO_SIMP = str.maketrans({
    "難": "难", "貴": "贵", "蟲": "虫", "臟": "脏", "髒": "脏", "費": "费", "錢": "钱",
    "爛": "烂", "壞": "坏", "態": "态", "氣": "气", "點": "点", "麼": "么", "醜": "丑",
    "騙": "骗", "詐": "诈", "訴": "诉", "頭": "头", "學": "学", "員": "员", "體": "体",
    "驗": "验", "動": "动", "開": "开", "關": "关", "門": "门", "買": "买", "賣": "卖",
    "價": "价", "質": "质", "換": "换", "衛": "卫", "廁": "厕", "廚": "厨", "師": "师",
    "課": "课", "選": "选", "網": "网", "斷": "断", "電": "电", "熱": "热", "飲": "饮",
    "飯": "饭", "廳": "厅", "館": "馆", "樓": "楼", "層": "层", "廢": "废", "棄": "弃",
    "惡": "恶", "離": "离", "職": "职", "處": "处", "罰": "罚", "規": "规", "監": "监",
    "權": "权", "證": "证", "據": "据", "聲": "声", "響": "响", "轉": "转", "發": "发",
    "現": "现", "過": "过", "還": "还", "這": "这", "個": "个", "們": "们", "說": "说",
    "話": "话", "請": "请", "問": "问", "題": "题", "實": "实", "際": "际", "從": "从",
    "來": "来", "時": "时", "間": "间", "會": "会", "為": "为", "進": "进", "讓": "让",
    "樣": "样", "專": "专", "業": "业", "營": "营", "養": "养", "繕": "缮", "壓": "压",
    "縮": "缩", "漲": "涨", "額": "额", "單": "单", "雙": "双", "亂": "乱",
    "噁": "恶", "嘔": "呕", "瀉": "泻", "濾": "滤", "淨": "净", "牆": "墙",
})


@dataclass(frozen=True)
class Normalized:
    """归一化结果：`text` 是审核用文本，`index_map` 把下标映射回原文。"""

    text: str
    index_map: tuple[int, ...]

    def origin(self, pos: int) -> int:
        """归一文本下标 → 原文下标（越界时收敛到边界）。"""
        if not self.index_map:
            return 0
        if pos <= 0:
            return self.index_map[0]
        if pos >= len(self.index_map):
            return self.index_map[-1]
        return self.index_map[pos]

    def origin_span(self, start: int, end: int) -> tuple[int, int]:
        """归一文本区间 [start, end) → 原文区间（用于截取与高亮）。"""
        if not self.index_map:
            return (0, 0)
        left = self.origin(start)
        right = self.origin(end - 1) + 1
        return (left, max(left, right))


def normalize(text: str | None) -> Normalized:
    """归一化：NFKC 全半角 → 去不可见字符 → 繁转简 → 丢分隔符，并记录偏移映射。"""
    if not text:
        return Normalized("", ())
    chars: list[str] = []
    index_map: list[int] = []
    for idx, char in enumerate(text):
        if char in INVISIBLE:
            continue
        candidate = unicodedata.normalize("NFKC", char)
        if SEPARATOR.fullmatch(candidate):
            continue
        for item in candidate:
            if item in INVISIBLE:
                continue
            chars.append(item.translate(TRAD_TO_SIMP))
            index_map.append(idx)
    return Normalized("".join(chars), tuple(index_map))


def compact(text: str | None) -> str:
    """只要归一化后的字符串（不需要回原文位置时用）。"""
    return normalize(text).text


@lru_cache(maxsize=4096)
def tolerant_pattern(word: str, max_insert: int = 2) -> re.Pattern[str] | None:
    """构造「允许插入 max_insert 个汉字」的容错正则：`投诉` → `投[\\u4e00-\\u9fa5]{0,2}诉`。

    单字词不构造（本身已是最短匹配，插字没有意义）；空词返回 None。
    """
    if len(word) < 2:
        return None
    body = f"[\u4e00-\u9fa5]{{0,{max_insert}}}".join(re.escape(char) for char in word)
    return re.compile(body)


def find_variants(text: str | None, word: str) -> list[tuple[int, str, str]]:
    """在原文中定位某个词的命中（含规避写法），返回 [(原文起点, 命中片段, 变体类型)]。

    变体类型：`exact`（归一后精确）/ `inserted`（插字容错）。
    供规则预览与单测使用；审核主链路走 `KeywordMatcher`（它复用同一套归一化）。
    """
    if not text or not word:
        return []
    norm = normalize(text)
    found: list[tuple[int, str, str]] = []
    seen: set[int] = set()

    idx = norm.text.find(word)
    while idx != -1:
        origin = norm.origin(idx)
        if origin not in seen:
            seen.add(origin)
            found.append((origin, word, "exact"))
        idx = norm.text.find(word, idx + max(1, len(word)))

    pattern = tolerant_pattern(word)
    if pattern is not None:
        for match in pattern.finditer(norm.text):
            origin = norm.origin(match.start())
            if origin in seen:
                continue
            seen.add(origin)
            found.append((origin, match.group(0), "inserted"))
    return sorted(found)


__all__ = [
    "INVISIBLE",
    "Normalized",
    "SEPARATOR",
    "TRAD_TO_SIMP",
    "compact",
    "find_variants",
    "normalize",
    "tolerant_pattern",
]
