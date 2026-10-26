"""全局业务阈值常量：风险分档口径的唯一来源。

对应规约 `specs/yuqing-analysis-platform.specs.md` 附录 12.3「风险分与等级映射（对应 R-09）」：

| 风险分区间 | 负面等级 | 默认预警档 | 通知渠道 |
| --- | --- | --- | --- |
| 0–39 / 40–49 | 轻微抱怨 | 不预警（仅入库与看板） | — |
| 50–69 | 明显投诉 | 低档 | 站内信 + 邮件 |
| 70–89 | 明显投诉 | 中档 | 短信 |
| 90–100 | 重大危机 | 高档 | 电话 + 短信 + 邮件 |

约束（AGENTS.md 硬性约束 #2、#3）：
- 统计口径唯一：任何模块需要「风险分 → 等级 / 预警档」的判断时，必须引用本模块，
  禁止再出现 `>= 70`、`>= 50`、`>= 90` 这类裸数字分档。
- 预警区间左闭右开，最高档闭区间且覆盖 100。
"""

from __future__ import annotations

# ---------------------------------------------------------------- 负面等级分界（12.3）
#: 重大危机起始分（最高档，对应预警高档）。
NEGATIVE_LEVEL_MIN_CRISIS = 90
#: 明显投诉起始分（覆盖 50–89，对应预警低档与中档）。
NEGATIVE_LEVEL_MIN_COMPLAINT = 50
#: 轻微抱怨起始分（0–49，不预警，仅入库与看板）。
NEGATIVE_LEVEL_MIN_MINOR = 0

# ---------------------------------------------------------------- 预警档位分界（12.3）
#: 低档预警起始分（50–69：站内信 + 邮件）。
ALERT_TIER_LOW_MIN = 50
#: 中档预警起始分（70–89：短信）。
ALERT_TIER_MID_MIN = 70
#: 高档预警起始分（90–100：电话 + 短信 + 邮件）。
ALERT_TIER_HIGH_MIN = 90

# ---------------------------------------------------------------- 其他规则引擎阈值
#: 负面极性（polarity = neg）起始分；低于该分记为中性。
POLARITY_NEGATIVE_MIN = 30
#: 传播趋势「即将爆发」起始分。
SPREAD_TREND_EXPLODING_MIN = 70
#: 传播趋势「正在扩散」起始分。
SPREAD_TREND_SPREADING_MIN = 40

# ---------------------------------------------------------------- 来源平台可达性
#: 可由采集/检索链路产出的来源平台编码（对应 `yuqing_source.code`）。
#:
#: 口径来源：6 个采集适配器直出的 `platform_code`（bilibili / tieba / baidu_news /
#: weibo / weixin / zhihu）、百度结果链接归一（`baidu_news.URL_PLATFORM_MAP`：
#: baijiahao / weixin / zhidao / baike / xiaohongshu / douyin / news_media）与
#: 导入兜底（import，未登记来源统一归入）。
#:
#: `campus_wall`（校园墙）与 `official`（官方渠道）没有任何采集入口能产出——前者
#: 只能靠人工导入，后者连导入都罕见——因此不进「来源平台」筛选下拉，避免点开恒为空。
#: 若历史/导入数据确实用了这些编码，仍会按需补回下拉（见 `dashboard_service.filterable_platforms`）。
SEARCH_REACHABLE_PLATFORMS: frozenset[str] = frozenset({
    "weibo", "tieba", "bilibili", "baidu_news", "weixin", "zhihu",
    "baijiahao", "zhidao", "baike", "xiaohongshu", "douyin", "news_media", "import",
})

# ---------------------------------------------------------------- 规则化处置建议分档
#: LLM 不可用时的建议模板分档（FR-022 降级），比负面等级多一档以区分处置紧迫度。
SUGGESTION_TIER_URGENT_MIN = 90
SUGGESTION_TIER_HIGH_MIN = 70
SUGGESTION_TIER_NORMAL_MIN = 50
