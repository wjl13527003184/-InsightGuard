"""采集运行指标（v1.21）：单轮采集的可观测快照。

为什么需要：此前只有日志里的零散 ``fetched``，无法回答「抓了多少、丢了多少、
为什么丢、有没有被风控」。没有这些数字，调参（页数、查询数、词表）只能靠猜。

指标只做两件事：
  - 在适配器内累加（纯内存、无锁、单轮重建）；
  - 结束后统一 ``as_dict()`` 交给 collect_service 落日志 / 写库 / 进接口。
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field


@dataclass
class RunMetrics:
    """一轮采集的计数快照（字段名与接口 camelCase 保持一致）。"""

    adapter: str = ""
    started_at: float = field(default_factory=time.time)

    #: 本轮展开的查询数与翻页数
    queries: int = 0
    pages: int = 0
    #: 实际发出的请求次数（含重试），以及重试次数
    requests: int = 0
    retries: int = 0
    #: 命中风控的次数（>0 表示本轮已熔断）
    blocked: int = 0

    #: 抓取与过滤明细
    fetched: int = 0
    skipped_no_time: int = 0
    skipped_stale: int = 0
    skipped_irrelevant: int = 0
    #: 详情页补全成功的条数（v1.22）
    enriched: int = 0
    #: 评论区正文补充成功的条数（v1.23，B站评论区入口）
    comments: int = 0

    #: 入库结果（由 collect_service 回填）
    ingested: int = 0
    unmatched: int = 0
    duplicated: int = 0
    alerts: int = 0

    def reset(self, adapter: str) -> None:
        """复用对象时重置全部计数（适配器实例是全局共享的）。"""
        self.adapter = adapter
        self.started_at = time.time()
        for name, value in asdict(self).items():
            if name in {"adapter", "started_at"}:
                continue
            if isinstance(value, (int, float)):
                setattr(self, name, 0)

    def as_dict(self) -> dict[str, object]:
        """输出 camelCase 快照，附本轮耗时。"""
        data: dict[str, object] = {
            "adapter": self.adapter,
            "queries": self.queries,
            "pages": self.pages,
            "requests": self.requests,
            "retries": self.retries,
            "blocked": self.blocked,
            "fetched": self.fetched,
            "skippedNoTime": self.skipped_no_time,
            "skippedStale": self.skipped_stale,
            "skippedIrrelevant": self.skipped_irrelevant,
            "enriched": self.enriched,
            "comments": self.comments,
            "ingested": self.ingested,
            "unmatched": self.unmatched,
            "duplicated": self.duplicated,
            "alerts": self.alerts,
            "durationMs": int((time.time() - self.started_at) * 1000),
        }
        return data
