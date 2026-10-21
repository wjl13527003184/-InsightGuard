"""微信采集通道实现（v1.18）。

已实现：
  - `public_page`：搜狗微信搜索 + 公众号文章详情页（公开可见结果，低频）。

预留（未实现时 `WECHAT_PROVIDER` 取值不匹配，适配器只告警返回空）：
  - `official`：自有/授权公众号的官方接口；
  - `thirdparty`：持牌数据服务商 API。
"""

from __future__ import annotations
