"""正文提取（v1.22）：从详情页 HTML 里取出可读正文。

用途只有一个：搜索结果页只给了标题/短摘要时，进详情页补全正文，让
「主体词 + 负面词」有机会落在同一段文本里（否则跨句/超窗口会被 matcher 抑制）。

只做通用去噪，不做站点适配、不处理反爬：
  - 去掉 script / style / noscript / svg / iframe / 模板与 HTML 注释；
  - 块级标签换成换行，行内标签直接删除；
  - 反转义 HTML 实体、压缩空白；
  - 丢弃过短的行（导航、按钮、版权声明），拼接后按 limit 截断。

纯函数、零依赖，便于离线单测。
"""

from __future__ import annotations

import re
from html import unescape

#: 整块丢弃的标签（内容不是正文）
_STRIP_BLOCKS = re.compile(
    r"<(script|style|noscript|svg|iframe|template|head)\b[^>]*>.*?</\1>", re.S | re.I
)
#: 只有开标签、没有闭合的 script/style 等残块（页面被切片后极常见：
#: 从中间截一段 HTML 交给正文提取，`_STRIP_BLOCKS` 匹配不到，内联 JS/CSS 会漏成正文）
_PARTIAL_BLOCK = re.compile(
    r"<(script|style|noscript|svg|iframe|template)\b[^>]*>(?:(?!</\1>).)*\Z", re.S | re.I
)
#: HTML 注释
_COMMENT = re.compile(r"<!--.*?-->", re.S)
#: 块级标签 → 换行（保留段落边界，避免整页粘成一行）
_BLOCK_TAGS = re.compile(
    r"</?(p|div|br|li|ul|ol|tr|td|th|table|h[1-6]|section|article|aside|header|footer|blockquote)\b[^>]*>",
    re.I,
)
#: 其余标签直接删除
_TAGS = re.compile(r"<[^>]+>")
#: 连续空白
_SPACES = re.compile(r"[ \t\u3000\xa0]+")


def strip_embedded_noise(html: str | None) -> str:
    """只清掉非正文块（注释 / script / style / noscript / 残缺块），保留标签结构。

    与 `html_to_article_text` 的区别：这里不做标签剥离，返回的仍是 HTML，
    供调用方在「切片后的 HTML」上继续做定位（如按链接锚点找结果卡片）。
    先净化再切片，可避免 CSS/JSON 内联文本混进摘要。
    """
    text = _COMMENT.sub(" ", html or "")
    text = _STRIP_BLOCKS.sub(" ", text)
    return _PARTIAL_BLOCK.sub(" ", text)


def html_to_article_text(html: str | None, *, limit: int = 1500, min_line: int = 12) -> str:
    """把页面 HTML 转成可读正文；无法提取时返回空串。

    :param limit: 返回文本的最大字符数
    :param min_line: 短于该长度的行视为噪声（导航/按钮/版权）丢弃
    """
    text = strip_embedded_noise(html)
    text = _BLOCK_TAGS.sub("\n", text)
    text = _TAGS.sub("", text)
    text = unescape(text)

    lines: list[str] = []
    for raw_line in text.splitlines():
        line = _SPACES.sub(" ", raw_line).strip()
        if len(line) < max(1, min_line):
            continue
        lines.append(line)
    return "\n".join(lines)[: max(0, limit)].strip()
