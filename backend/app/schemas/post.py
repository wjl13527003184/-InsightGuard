"""舆情列表/详情的响应契约（对应 `post_service.row_to_dict`）。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class PostListItem(BaseModel):
    """舆情列表项。字段与 `post_service.row_to_dict()` 一一对应。"""

    model_config = ConfigDict(extra="allow")

    id: int
    eventId: str | None = None
    title: str | None = None
    content: str | None = Field(default=None, description="正文前 300 字")
    author: str | None = None
    platformCode: str | None = None
    url: str | None = None
    publishTime: str | None = Field(default=None, description="YYYY-MM-DD HH:MM:SS")
    collectTime: str | None = None
    likes: int = 0
    comments: int = 0
    shares: int = 0
    subjectId: int | None = None
    subjectWord: str | None = None
    matchedWords: list[str] = []
    sourceType: str | None = Field(default=None, description="adapter / import / generate")
    riskScore: int | None = Field(default=None, description="0~100，缺失表示尚未分析")
    negativeLevel: str | None = None
    isNegative: bool | None = None
    emotionLevel: str | None = None
    negativeSummary: str | None = None
    spreadTrend: str | None = None
    polarity: float | None = None
    modelVersion: str | None = Field(default=None, description="规则引擎为 rule / rule-fallback")
    isFalsePositive: bool = False
    isArchived: bool = False
    dispatchStatus: str = "pending"
    analysisMissing: bool = Field(default=False, description="true 表示该条尚未完成分析")


class PostDetail(PostListItem):
    """舆情详情：在列表项之上追加详情页字段（允许额外键，避免契约滞后于实现）。"""

    model_config = ConfigDict(extra="allow")
