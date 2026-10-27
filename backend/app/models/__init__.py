"""模型聚合入口：导入后 `Base.metadata` 即为完整表结构。"""

from app.db.base import Base
from app.models.alert import (
    AlertRecord,
    AlertRule,
    AlertSendLog,
    DispatchOrder,
    DispatchTimeline,
    DutyRoster,
)
from app.models.cookie import CollectCookie
from app.models.credential import CollectCredentialHealth
from app.models.keyword import (
    MonitorKeywordRule,
    MonitorNegativeWord,
    MonitorNegativeWordAlias,
    MonitorSubject,
    MonitorWhitelist,
)
from app.models.moderation import ModerationLog
from app.models.post import (
    YuqingAnalysis,
    YuqingCluster,
    YuqingEvent,
    YuqingFalsePositivePool,
    YuqingPost,
    YuqingPostTerm,
    YuqingPropagationEdge,
    YuqingPropagationNode,
    YuqingSource,
)
from app.models.system import (
    SysConfig,
    SysDict,
    SysDictItem,
    SysMessage,
    SysModel,
    SysOperationLog,
    SysPermission,
    SysRole,
    SysUser,
    sys_role_permission,
    sys_user_role,
)
from app.models.task import (
    AnalysisTask,
    CollectAdapter,
    CollectTask,
    ReportTask,
    YuqingStatDaily,
)
from app.models.wechat import WechatAccount

__all__ = [
    "Base",
    # system
    "SysUser", "SysRole", "SysPermission", "SysOperationLog", "SysConfig",
    "SysDict", "SysDictItem", "SysMessage", "SysModel", "sys_user_role", "sys_role_permission",
    # keyword
    "MonitorSubject", "MonitorNegativeWord", "MonitorKeywordRule", "MonitorWhitelist",
    "MonitorNegativeWordAlias",
    # moderation
    "ModerationLog",
    # post
    "YuqingSource", "YuqingPost", "YuqingPostTerm", "YuqingAnalysis", "YuqingEvent",
    "YuqingCluster", "YuqingPropagationNode", "YuqingPropagationEdge", "YuqingFalsePositivePool",
    # alert
    "AlertRule", "AlertRecord", "AlertSendLog", "DutyRoster", "DispatchOrder", "DispatchTimeline",
    # task
    "CollectTask", "ReportTask", "AnalysisTask", "YuqingStatDaily", "CollectAdapter",
    # credential
    "CollectCredentialHealth",
    # cookie
    "CollectCookie",
    # wechat
    "WechatAccount",
]
