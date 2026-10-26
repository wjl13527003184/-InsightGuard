"""统计口径的唯一来源（AGENTS.md 硬性约束 #2）。

**有效数据 = 未软删除 ∧ 非误报 ∧ 未被审核冻结**，即
`YuqingPost.deleted_at IS NULL AND YuqingPost.moderation_conclusion <> 'block'
AND YuqingAnalysis.is_false_positive = 0`（对应规约 R-03 / C-12；冻结口径见 v1.27）。

关于 `review`（待复核）：**仍计入有效数据**——内容是真实采集到的，只是判定尚未由人工确认，
把它排除会让看板数字随复核进度跳动；它的差异只体现在「不推送预警」。
只有 `block`（已冻结）被排除，因为冻结的语义就是「对外等同拦截」。

为什么单独成模块：`post_service` 与 `analysis_service` / `cluster_service` 之间存在
互相依赖，若把口径函数放在 `post_service` 里，后两者引用它就会形成循环导入。
本模块只依赖 ORM 模型、不依赖任何 service，因此可以被任意统计模块安全引用。

约束：
- 任何参与统计的聚合查询（看板 / 报表 / KPI / 分布 / 排名 / 聚类取数）都必须引用
  `effective_conditions()`，禁止再手写 `deleted_at.is_(None)` 与
  `is_false_positive == 0` 的组合——口径调整时只需改这一处。
- 少数指标按定义需要「宽口径」（例如误报率的分母必须包含误报），这类用例请显式写出
  条件并在调用处加注释说明，不要混用本函数的默认语义。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_

from app.models.post import YuqingAnalysis, YuqingPost

#: 审核冻结标记（与 moderation_service.BLOCK 同值；此处不 import service 以避免循环依赖）
BLOCKED_CONCLUSION = "block"


def valid_conditions(
    include_false_positive: bool = False, include_blocked: bool = False
) -> list[Any]:
    """有效数据过滤：未软删除（是否排除误报 / 冻结由参数控制）。

    冻结条件用 `IS NULL OR <> 'block'` 而不是直接 `<> 'block'`：v1.27 之前的存量行
    该列可能为 NULL，而 `NULL <> 'block'` 在 SQL 里是 NULL，会把存量数据全部漏掉。
    """
    conds: list[Any] = [YuqingPost.deleted_at.is_(None)]
    if not include_blocked:
        conds.append(
            or_(
                YuqingPost.moderation_conclusion.is_(None),
                YuqingPost.moderation_conclusion != BLOCKED_CONCLUSION,
            )
        )
    if not include_false_positive:
        conds.append(YuqingAnalysis.is_false_positive == 0)
    return conds


def effective_conditions(
    start: datetime | None = None,
    end: datetime | None = None,
    *,
    include_false_positive: bool = False,
    include_blocked: bool = False,
) -> list[Any]:
    """统计口径的唯一入口：未软删除 ∧ 非误报 ∧ 未冻结（+ 可选左闭右开时间窗）。

    时间窗基于 `YuqingPost.collect_time`，区间左闭右开（EDGE-021）。

    调用前提：查询的 FROM / JOIN 必须同时包含 `YuqingPost` 与 `YuqingAnalysis`。
    """
    conds = valid_conditions(include_false_positive, include_blocked)
    if start is not None and end is not None:
        conds.extend([YuqingPost.collect_time >= start, YuqingPost.collect_time < end])
    return conds


#: 补充条件：分析行自身的软删除标记。当前无任何代码路径会软删 `YuqingAnalysis`，
#: 该条件在实现上恒为真；保留是为了与原本已有的防御性写法保持一致。
ANALYSIS_ALIVE_CONDITION = YuqingAnalysis.deleted_at.is_(None)


__all__ = ["ANALYSIS_ALIVE_CONDITION", "effective_conditions", "valid_conditions"]
