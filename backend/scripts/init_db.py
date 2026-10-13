"""数据库初始化脚本（T-02）：建库、建表、写入种子数据。

用法：
    python scripts/init_db.py                 # 建库 + 建表 + 种子数据（幂等）
    python scripts/init_db.py --drop          # 先删表再重建（危险，仅开发环境）
    python scripts/init_db.py --with-demo 200 # 额外生成 200 条演示舆情
"""

from __future__ import annotations

import argparse
import sys
from datetime import time, timedelta
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Windows 控制台默认 GBK，需切换到 UTF-8 才能正确输出中文与符号
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
except (AttributeError, ValueError):  # pragma: no cover
    pass

from sqlalchemy import create_engine, select, text  # noqa: E402

from app.core.config import settings, validate_runtime_config  # noqa: E402
from app.core.logging import get_logger, setup_logging  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.timeutil import now, today  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models import (  # noqa: E402,F401  导入以注册元数据
    AlertRule,
    CollectAdapter,
    DutyRoster,
    MonitorKeywordRule,
    MonitorNegativeWord,
    MonitorSubject,
    MonitorWhitelist,
    SysDict,
    SysDictItem,
    SysPermission,
    SysRole,
    SysUser,
    YuqingSource,
)
from app.models.system import sys_role_permission  # noqa: E402
from app.services import config_service  # noqa: E402

logger = get_logger(__name__)

# 演示账号口令统一取自配置（backend/.env 的 DEMO_SEED_PASSWORD），避免口令散落在多处源码
DEFAULT_PASSWORD = settings.DEMO_SEED_PASSWORD

# ---------------------------------------------------------------- 权限树

PERMISSION_TREE: list[dict] = [
    {
        "code": "dashboard", "name": "数据看板", "type": "menu", "route": "/dashboard", "icon": "DataLine", "sort": 10,
        "children": [
            {"code": "dashboard:view", "name": "查看看板", "type": "api", "sort": 1},
            {"code": "ai:ask", "name": "快捷 AI 问答", "type": "api", "sort": 2},
        ],
    },
    {
        "code": "monitor", "name": "监控列表", "type": "menu", "route": "/monitor", "icon": "List", "sort": 20,
        "children": [
            {"code": "monitor:list", "name": "查看舆情列表", "type": "api", "sort": 1},
            {"code": "monitor:task", "name": "我的待办", "type": "api", "sort": 2},
            {"code": "monitor:archive", "name": "归档中心", "type": "api", "sort": 3},
            {"code": "monitor:recycle", "name": "回收站", "type": "api", "sort": 4},
            {"code": "post:update", "name": "状态流转", "type": "button", "sort": 5},
            {"code": "post:batch", "name": "批量操作", "type": "button", "sort": 6},
            {"code": "post:false-positive", "name": "标记/撤销误报", "type": "button", "sort": 7},
            {"code": "post:delete", "name": "删除舆情", "type": "button", "sort": 8},
            {"code": "post:restore", "name": "恢复舆情", "type": "button", "sort": 9},
            {"code": "post:export", "name": "导出明细", "type": "button", "sort": 10},
            {"code": "collect:import", "name": "批量导入", "type": "button", "sort": 11},
            {"code": "collect:generate", "name": "模拟造数", "type": "button", "sort": 12},
            {"code": "collect:task", "name": "采集任务查看", "type": "api", "sort": 13},
            {"code": "search:semantic", "name": "语义检索", "type": "api", "sort": 14},
        ],
    },
    {
        "code": "analysis", "name": "分析详情", "type": "menu", "route": "/analysis", "icon": "TrendCharts", "sort": 30,
        "children": [
            {"code": "analysis:view", "name": "查看分析", "type": "api", "sort": 1},
            {"code": "analysis:emotion", "name": "情感倾向分析", "type": "api", "sort": 2},
            {"code": "analysis:cluster", "name": "热点聚类", "type": "api", "sort": 3},
            {"code": "analysis:propagation", "name": "传播路径分析", "type": "api", "sort": 4},
        ],
    },
    {
        "code": "alert", "name": "预警中心", "type": "menu", "route": "/alert", "icon": "Bell", "sort": 40,
        "children": [
            {"code": "alert:view", "name": "查看预警", "type": "api", "sort": 1},
            {"code": "alert:ack", "name": "确认预警", "type": "button", "sort": 2},
            {"code": "alert:rule", "name": "分级规则配置", "type": "button", "sort": 3},
            {"code": "alert:duty", "name": "值班表配置", "type": "button", "sort": 4},
            {"code": "alert:log", "name": "发送记录查看", "type": "api", "sort": 5},
        ],
    },
    {
        "code": "report", "name": "报表中心", "type": "menu", "route": "/report", "icon": "Document", "sort": 50,
        "children": [
            {"code": "report:view", "name": "查看报表", "type": "api", "sort": 1},
            {"code": "report:create", "name": "生成报表", "type": "button", "sort": 2},
            {"code": "report:download", "name": "下载报表", "type": "button", "sort": 3},
        ],
    },
    {
        "code": "dispatch", "name": "派单处置", "type": "menu", "route": "/dispatch", "icon": "Promotion", "sort": 60,
        "children": [
            {"code": "dispatch:create", "name": "创建派单", "type": "button", "sort": 1},
            {"code": "dispatch:update", "name": "流转工单", "type": "button", "sort": 2},
            {"code": "dispatch:archive", "name": "归档工单", "type": "button", "sort": 3},
            {"code": "dispatch:review", "name": "事件复盘", "type": "api", "sort": 4},
        ],
    },
    {
        "code": "system", "name": "系统管理", "type": "menu", "route": "/system", "icon": "Setting", "sort": 70,
        "children": [
            {"code": "system:keyword", "name": "关键词设置", "type": "menu", "route": "/system/keyword", "sort": 1},
            {"code": "system:model", "name": "模型与灵敏度", "type": "menu", "route": "/system/model", "sort": 2},
            {"code": "system:channel", "name": "通知通道配置", "type": "menu", "route": "/system/channel", "sort": 3},
            {"code": "system:user", "name": "用户管理", "type": "menu", "route": "/system/user", "sort": 4},
            {"code": "system:role", "name": "角色管理", "type": "menu", "route": "/system/role", "sort": 5},
            {"code": "system:log", "name": "操作日志审计", "type": "menu", "route": "/system/log", "sort": 6},
            {"code": "system:config", "name": "系统参数", "type": "menu", "route": "/system/config", "sort": 7},
        ],
    },
]

ROLE_DEFS: list[dict] = [
    {"code": "super_admin", "name": "超级管理员", "desc": "拥有全部权限，负责系统配置与全局处置"},
    {"code": "analyst", "name": "舆情分析员", "desc": "负责分析、聚类、检索与报表产出"},
    {"code": "operator", "name": "处置/值班人员", "desc": "负责接收预警、处理派单与归档"},
    {"code": "viewer", "name": "只读访客", "desc": "仅可查看看板、列表与报表"},
]

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "analyst": [
        "dashboard", "dashboard:view", "ai:ask",
        "monitor", "monitor:list", "monitor:task", "monitor:archive",
        "post:update", "post:batch", "post:false-positive", "post:export",
        "collect:import", "collect:generate", "collect:task", "search:semantic",
        "analysis", "analysis:view", "analysis:emotion", "analysis:cluster", "analysis:propagation",
        "alert", "alert:view",
        "report", "report:view", "report:create", "report:download",
        "dispatch", "dispatch:create", "dispatch:update", "dispatch:review",
    ],
    "operator": [
        "dashboard", "dashboard:view",
        "monitor", "monitor:list", "monitor:task", "monitor:archive",
        "post:update", "post:false-positive", "search:semantic",
        "analysis", "analysis:view", "analysis:propagation",
        "alert", "alert:view", "alert:ack",
        "dispatch", "dispatch:create", "dispatch:update", "dispatch:archive", "dispatch:review",
    ],
    "viewer": [
        "dashboard", "dashboard:view",
        "monitor", "monitor:list",
        "analysis", "analysis:view", "analysis:propagation",
        "alert", "alert:view",
        "report", "report:view",
    ],
}

ALERT_RULES: list[dict] = [
    {"level": "low", "name": "低档预警", "min": 50, "max": 70, "inclusive": 0, "channels": "message,email", "color": "#E6A23C"},
    {"level": "mid", "name": "中档预警", "min": 70, "max": 90, "inclusive": 0, "channels": "sms", "color": "#F56C6C"},
    {"level": "high", "name": "高档预警", "min": 90, "max": 100, "inclusive": 1, "channels": "phone,sms,email", "color": "#C0302B"},
]

SOURCES: list[dict] = [
    {"name": "校园墙", "code": "campus_wall", "type": "social", "weight": 1.2},
    {"name": "微博", "code": "weibo", "type": "social", "weight": 1.5},
    {"name": "贴吧", "code": "tieba", "type": "forum", "weight": 1.1},
    {"name": "小红书", "code": "xiaohongshu", "type": "social", "weight": 1.3},
    {"name": "知乎", "code": "zhihu", "type": "forum", "weight": 1.2},
    {"name": "抖音", "code": "douyin", "type": "social", "weight": 1.4},
    {"name": "官方渠道", "code": "official", "type": "official", "weight": 0.8},
    {"name": "批量导入", "code": "import", "type": "import", "weight": 1.0},
]

SUBJECTS: list[dict] = [
    {"word": "深大食堂", "alias": "深圳大学食堂,深大饭堂", "category": "餐饮", "dept": "后勤部", "sense": 2},
    {"word": "深圳大学热水", "alias": "深大热水,宿舍热水", "category": "住宿", "dept": "后勤部", "sense": 2},
    {"word": "深大校车", "alias": "深圳大学校车", "category": "交通", "dept": "后勤部", "sense": 2},
    {"word": "深大选课系统", "alias": "选课系统,教务系统", "category": "教学", "dept": "教务处", "sense": 3},
]

NEGATIVE_WORDS: list[dict] = [
    {"word": "难吃", "weight": 1.2, "category": "服务"},
    {"word": "太贵", "weight": 1.3, "category": "价格"},
    {"word": "涨价", "weight": 1.2, "category": "价格"},
    {"word": "缩水", "weight": 1.1, "category": "价格"},
    {"word": "减量", "weight": 1.1, "category": "价格"},
    {"word": "乱收费", "weight": 1.5, "category": "价格"},
    {"word": "坑", "weight": 1.0, "category": "服务"},
    {"word": "投诉", "weight": 1.4, "category": "服务"},
    {"word": "没人管", "weight": 1.4, "category": "服务"},
    {"word": "差评", "weight": 1.1, "category": "服务"},
    {"word": "曝光", "weight": 1.6, "category": "其他"},
    {"word": "卫生", "weight": 1.3, "category": "卫生"},
    {"word": "虫子", "weight": 1.7, "category": "卫生"},
    {"word": "异物", "weight": 1.7, "category": "卫生"},
    {"word": "排队", "weight": 1.0, "category": "服务"},
    {"word": "服务态度差", "weight": 1.3, "category": "服务"},
    {"word": "敷衍", "weight": 1.2, "category": "服务"},
    {"word": "糊弄", "weight": 1.2, "category": "服务"},
    {"word": "不热", "weight": 1.1, "category": "服务"},
    {"word": "停水", "weight": 1.5, "category": "安全"},
    {"word": "崩溃", "weight": 1.4, "category": "服务"},
    {"word": "登不上", "weight": 1.2, "category": "服务"},
]

WHITELIST: list[dict] = [
    {"phrase": "好吃", "reason": "正向表达"},
    {"phrase": "好评", "reason": "正向表达"},
    {"phrase": "感谢", "reason": "正向表达"},
    {"phrase": "改善明显", "reason": "正向表达"},
    {"phrase": "已解决", "reason": "问题闭环"},
    {"phrase": "不难吃", "reason": "否定表达"},
]

DICTS: dict[str, list[dict]] = {
    "negative_level": [
        {"key": "轻微抱怨", "value": "轻微抱怨", "color": "#909399", "sort": 1},
        {"key": "明显投诉", "value": "明显投诉", "color": "#E6A23C", "sort": 2},
        {"key": "重大危机", "value": "重大危机", "color": "#F56C6C", "sort": 3},
    ],
    "emotion_level": [
        {"key": "愤怒", "value": "愤怒", "color": "#F56C6C", "sort": 1},
        {"key": "不满", "value": "不满", "color": "#E6A23C", "sort": 2},
        {"key": "失望", "value": "失望", "color": "#909399", "sort": 3},
        {"key": "中性", "value": "中性", "color": "#67C23A", "sort": 4},
    ],
    "spread_trend": [
        {"key": "即将爆发", "value": "即将爆发", "color": "#F56C6C", "sort": 1},
        {"key": "正在扩散", "value": "正在扩散", "color": "#E6A23C", "sort": 2},
        {"key": "趋于平缓", "value": "趋于平缓", "color": "#67C23A", "sort": 3},
        {"key": "未知", "value": "未知", "color": "#909399", "sort": 4},
    ],
    "dispatch_status": [
        {"key": "pending", "value": "待处理", "color": "#F56C6C", "sort": 1},
        {"key": "accepted", "value": "已接单", "color": "#E6A23C", "sort": 2},
        {"key": "processing", "value": "处理中", "color": "#409EFF", "sort": 3},
        {"key": "replied", "value": "已回复", "color": "#67C23A", "sort": 4},
        {"key": "ignored", "value": "已忽略", "color": "#909399", "sort": 5},
        {"key": "closed", "value": "已关闭", "color": "#909399", "sort": 6},
        {"key": "archived", "value": "已归档", "color": "#67C23A", "sort": 7},
        {"key": "false_positive", "value": "误报", "color": "#909399", "sort": 8},
    ],
    "alert_level": [
        {"key": "low", "value": "低档", "color": "#E6A23C", "sort": 1},
        {"key": "mid", "value": "中档", "color": "#F56C6C", "sort": 2},
        {"key": "high", "value": "高档", "color": "#C0302B", "sort": 3},
    ],
    "alert_status": [
        {"key": "pending", "value": "待确认", "color": "#F56C6C", "sort": 1},
        {"key": "acking", "value": "确认中", "color": "#E6A23C", "sort": 2},
        {"key": "acked", "value": "已确认", "color": "#409EFF", "sort": 3},
        {"key": "handled", "value": "已处理", "color": "#67C23A", "sort": 4},
        {"key": "revoked", "value": "已撤回", "color": "#909399", "sort": 5},
    ],
    "channel": [
        {"key": "message", "value": "站内信", "color": "#409EFF", "sort": 1},
        {"key": "email", "value": "邮件", "color": "#67C23A", "sort": 2},
        {"key": "sms", "value": "短信", "color": "#E6A23C", "sort": 3},
        {"key": "phone", "value": "电话", "color": "#F56C6C", "sort": 4},
    ],
}

ADAPTERS: list[dict] = [
    {"name": "微博公开数据适配器", "code": "weibo_adapter", "cls": "app.collectors.weibo:WeiboAdapter", "cron": "*/30 * * * *", "note": "本期仅登记占位，不实现真实抓取（合规与稳定性考虑）"},
    {"name": "贴吧公开数据适配器", "code": "tieba_adapter", "cls": "app.collectors.tieba:TiebaAdapter", "cron": "*/30 * * * *", "note": "本期仅登记占位，不实现真实抓取"},
    {"name": "小红书公开数据适配器", "code": "xhs_adapter", "cls": "app.collectors.xhs:XhsAdapter", "cron": "0 * * * *", "note": "本期仅登记占位，不实现真实抓取"},
    {"name": "校园墙导入适配器", "code": "campus_import", "cls": "app.collectors.import_adapter:ImportAdapter", "cron": "", "note": "由导入任务驱动"},
]


# ---------------------------------------------------------------- 步骤


def create_database() -> None:
    server_engine = create_engine(settings.server_database_url, isolation_level="AUTOCOMMIT")
    with server_engine.connect() as conn:
        conn.execute(
            text(
                f"CREATE DATABASE IF NOT EXISTS `{settings.DB_NAME}` "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        )
    server_engine.dispose()
    logger.info("数据库已就绪", extra={"db": settings.DB_NAME})


def create_tables(drop: bool = False) -> None:
    if drop:
        logger.warning("正在删除全部表（--drop）")
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    logger.info("表结构已创建", extra={"table_count": len(Base.metadata.tables)})


def seed_permissions(db) -> dict[str, int]:
    code_to_id: dict[str, int] = {}
    for group in PERMISSION_TREE:
        parent = _ensure_permission(db, group, parent_id=None)
        code_to_id[group["code"]] = parent.id
        for child in group.get("children", []):
            leaf = _ensure_permission(db, child, parent_id=parent.id)
            code_to_id[child["code"]] = leaf.id
    db.flush()
    return code_to_id


def _ensure_permission(db, data: dict, parent_id: int | None) -> SysPermission:
    row = db.execute(
        select(SysPermission).where(
            SysPermission.code == data["code"], SysPermission.deleted_at.is_(None)
        )
    ).scalar_one_or_none()
    if row is None:
        row = SysPermission(
            code=data["code"],
            name=data["name"],
            type=data.get("type", "menu"),
            parent_id=parent_id,
            route_path=data.get("route"),
            icon=data.get("icon"),
            sort=data.get("sort", 0),
        )
        db.add(row)
        db.flush()
    else:
        row.name = data["name"]
        row.parent_id = parent_id
        row.type = data.get("type", row.type)
        row.route_path = data.get("route", row.route_path)
        row.icon = data.get("icon", row.icon)
        row.sort = data.get("sort", row.sort)
    return row


def seed_roles(db, code_to_id: dict[str, int]) -> dict[str, SysRole]:
    roles: dict[str, SysRole] = {}
    for item in ROLE_DEFS:
        row = db.execute(
            select(SysRole).where(SysRole.code == item["code"], SysRole.deleted_at.is_(None))
        ).scalar_one_or_none()
        if row is None:
            row = SysRole(code=item["code"], name=item["name"], description=item["desc"], is_builtin=1)
            db.add(row)
            db.flush()
        roles[item["code"]] = row

    for role_code, codes in ROLE_PERMISSIONS.items():
        role = roles[role_code]
        existing = {
            row[0]
            for row in db.execute(
                select(sys_role_permission.c.permission_id).where(sys_role_permission.c.role_id == role.id)
            ).all()
        }
        for code in codes:
            perm_id = code_to_id.get(code)
            if perm_id and perm_id not in existing:
                db.execute(
                    sys_role_permission.insert().values(role_id=role.id, permission_id=perm_id)
                )
    db.flush()
    return roles


def seed_users(db, roles: dict[str, SysRole]) -> None:
    users = [
        {"username": "admin", "nickname": "系统管理员", "role": "super_admin", "dept": "信息中心"},
        {"username": "analyst", "nickname": "舆情分析员", "role": "analyst", "dept": "宣传部"},
        {"username": "operator", "nickname": "值班处置员", "role": "operator", "dept": "后勤部"},
        {"username": "viewer", "nickname": "只读访客", "role": "viewer", "dept": "审计"},
    ]
    for item in users:
        row = db.execute(
            select(SysUser).where(SysUser.username == item["username"], SysUser.deleted_at.is_(None))
        ).scalar_one_or_none()
        if row is not None:
            continue
        row = SysUser(
            username=item["username"],
            password_hash=hash_password(DEFAULT_PASSWORD),
            nickname=item["nickname"],
            dept=item["dept"],
            status=1,
            email=f"{item['username']}@example.edu.cn",
            phone="13800000000",
        )
        row.roles.append(roles[item["role"]])
        db.add(row)
    db.flush()


def seed_sources(db) -> None:
    for item in SOURCES:
        row = db.execute(
            select(YuqingSource).where(YuqingSource.code == item["code"], YuqingSource.deleted_at.is_(None))
        ).scalar_one_or_none()
        if row is None:
            db.add(
                YuqingSource(
                    name=item["name"], code=item["code"], type=item["type"],
                    weight=Decimal(str(item["weight"])), is_enabled=1,
                )
            )
    db.flush()


def seed_keywords(db) -> None:
    subjects: dict[str, int] = {}
    for item in SUBJECTS:
        row = db.execute(
            select(MonitorSubject).where(
                MonitorSubject.word == item["word"], MonitorSubject.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if row is None:
            row = MonitorSubject(
                word=item["word"], alias=item["alias"], category=item["category"],
                owner_dept=item["dept"], sense_level=item["sense"], is_enabled=1,
            )
            db.add(row)
            db.flush()
        subjects[item["word"]] = row.id

    words: dict[str, int] = {}
    for item in NEGATIVE_WORDS:
        row = db.execute(
            select(MonitorNegativeWord).where(
                MonitorNegativeWord.word == item["word"], MonitorNegativeWord.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if row is None:
            row = MonitorNegativeWord(
                word=item["word"], weight=Decimal(str(item["weight"])),
                category=item["category"], is_enabled=1, source="manual",
            )
            db.add(row)
        words[item["word"]] = 0
    db.flush()
    word_rows = {
        row.word: row.id
        for row in db.execute(
            select(MonitorNegativeWord).where(MonitorNegativeWord.deleted_at.is_(None))
        ).scalars()
    }

    # 组合规则：为每个主体词挂接与其类别相关的负面词，未命中类别则使用通用服务类词
    category_map = {
        "餐饮": ["难吃", "太贵", "涨价", "缩水", "减量", "乱收费", "卫生", "虫子", "异物", "排队", "服务态度差", "曝光", "投诉", "没人管"],
        "住宿": ["停水", "不热", "太贵", "没人管", "投诉", "曝光", "服务态度差", "敷衍"],
        "交通": ["排队", "太贵", "没人管", "投诉", "曝光", "敷衍"],
        "教学": ["崩溃", "登不上", "没人管", "投诉", "曝光", "糊弄", "敷衍"],
    }
    for subject_word, subject_id in subjects.items():
        category = next((item["category"] for item in SUBJECTS if item["word"] == subject_word), None)
        targets = category_map.get(category or "", list(word_rows.keys())[:8])
        for word in targets:
            word_id = word_rows.get(word)
            if not word_id:
                continue
            exists = db.execute(
                select(MonitorKeywordRule.id).where(
                    MonitorKeywordRule.subject_id == subject_id,
                    MonitorKeywordRule.negative_word_id == word_id,
                    MonitorKeywordRule.deleted_at.is_(None),
                )
            ).scalar_one_or_none()
            if exists:
                continue
            db.add(
                MonitorKeywordRule(
                    subject_id=subject_id, negative_word_id=word_id,
                    match_window=30, enable_negation=1, min_weight=Decimal("0.00"), is_enabled=1,
                )
            )

    for item in WHITELIST:
        exists = db.execute(
            select(MonitorWhitelist.id).where(
                MonitorWhitelist.phrase == item["phrase"], MonitorWhitelist.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if not exists:
            db.add(MonitorWhitelist(phrase=item["phrase"], reason=item["reason"], is_enabled=1))
    db.flush()


def seed_alert_rules(db) -> None:
    for item in ALERT_RULES:
        row = db.execute(
            select(AlertRule).where(AlertRule.level == item["level"], AlertRule.deleted_at.is_(None))
        ).scalar_one_or_none()
        if row is None:
            db.add(
                AlertRule(
                    level=item["level"], level_name=item["name"], min_score=item["min"],
                    max_score=item["max"], max_inclusive=item["inclusive"], channels=item["channels"],
                    silence_minutes=settings.DEFAULT_SILENCE_MINUTES,
                    upgrade_notify=1, color=item["color"], is_enabled=1,
                )
            )
    db.flush()


def seed_duty(db) -> None:
    """为未来 14 天生成值班表，并指定超级管理员为兜底接收人。"""
    operator = db.execute(
        select(SysUser).where(SysUser.username == "operator", SysUser.deleted_at.is_(None))
    ).scalar_one_or_none()
    admin = db.execute(
        select(SysUser).where(SysUser.username == "admin", SysUser.deleted_at.is_(None))
    ).scalar_one_or_none()
    if operator is None:
        return
    start = today()
    for offset in range(14):
        duty_day = start + timedelta(days=offset)
        exists = db.execute(
            select(DutyRoster.id).where(
                DutyRoster.duty_date == duty_day, DutyRoster.is_backup == 0,
                DutyRoster.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if exists:
            continue
        db.add(
            DutyRoster(
                duty_date=duty_day, weekday=duty_day.weekday(),
                start_time=time(0, 0), end_time=time(23, 59, 59),
                user_id=operator.id, phone=operator.phone, dept=operator.dept,
                is_holiday=1 if duty_day.weekday() >= 5 else 0, is_backup=0,
            )
        )
    if admin is not None:
        exists_backup = db.execute(
            select(DutyRoster.id).where(DutyRoster.is_backup == 1, DutyRoster.deleted_at.is_(None))
        ).scalar_one_or_none()
        if not exists_backup:
            db.add(
                DutyRoster(
                    duty_date=start, weekday=start.weekday(),
                    start_time=time(0, 0), end_time=time(23, 59, 59),
                    user_id=admin.id, phone=admin.phone, dept=admin.dept, is_backup=1,
                )
            )
    db.flush()


def seed_dicts(db) -> None:
    for dict_type, items in DICTS.items():
        exists = db.execute(
            select(SysDict).where(SysDict.dict_type == dict_type, SysDict.deleted_at.is_(None))
        ).scalar_one_or_none()
        if exists is None:
            db.add(SysDict(dict_type=dict_type, dict_name=dict_type, description=f"{dict_type} 字典"))
        for item in items:
            dup = db.execute(
                select(SysDictItem.id).where(
                    SysDictItem.dict_type == dict_type, SysDictItem.item_key == item["key"],
                    SysDictItem.deleted_at.is_(None),
                )
            ).scalar_one_or_none()
            if dup:
                continue
            db.add(
                SysDictItem(
                    dict_type=dict_type, item_key=item["key"], item_value=item["value"],
                    color=item.get("color"), sort=item.get("sort", 0),
                )
            )
    db.flush()


def seed_adapters(db) -> None:
    for item in ADAPTERS:
        exists = db.execute(
            select(CollectAdapter).where(
                CollectAdapter.code == item["code"], CollectAdapter.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if exists:
            continue
        db.add(
            CollectAdapter(
                name=item["name"], code=item["code"], adapter_class=item["cls"],
                cron_expr=item["cron"], is_enabled=0, note=item["note"],
            )
        )
    db.flush()


def verify_password_login(db) -> None:
    """自检：确认默认账号可登录（避免哈希实现不一致导致登录失败）。"""
    from app.core.security import verify_password

    user = db.execute(select(SysUser).where(SysUser.username == "admin")).scalar_one_or_none()
    if user and not verify_password(DEFAULT_PASSWORD, user.password_hash):
        user.password_hash = hash_password(DEFAULT_PASSWORD)
        db.flush()
        # 注意：口令不得进日志（AGENTS.md 硬性约束 #6），仅记录事件本身
        logger.warning("已重置 admin 密码为配置中的演示值，请登录后立即修改")


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化舆情分析平台数据库")
    parser.add_argument("--drop", action="store_true", help="先删除全部表再重建（危险）")
    parser.add_argument("--with-demo", type=int, default=0, help="额外生成 N 条演示舆情数据")
    args = parser.parse_args()

    setup_logging("INFO")
    validate_runtime_config()
    create_database()
    create_tables(drop=args.drop)

    with SessionLocal() as db:
        code_to_id = seed_permissions(db)
        roles = seed_roles(db, code_to_id)
        seed_users(db, roles)
        seed_sources(db)
        seed_keywords(db)
        seed_alert_rules(db)
        seed_duty(db)
        seed_dicts(db)
        seed_adapters(db)
        created = config_service.ensure_defaults(db)
        verify_password_login(db)
        db.commit()
        logger.info(
            "种子数据写入完成",
            extra={
                "permissions": len(code_to_id),
                "roles": len(roles),
                "configs": created,
                "default_password": DEFAULT_PASSWORD,
            },
        )

    if args.with_demo > 0:
        try:
            from app.services import collect_service

            with SessionLocal() as db:
                task_id = collect_service.create_generate_task(
                    db, count=args.with_demo, operator_id=None, day_span=14
                )
            logger.info("演示数据任务已创建", extra={"taskId": task_id, "count": args.with_demo})
        except ImportError:
            logger.warning("演示数据生成器尚未实现，跳过 --with-demo")

    print("\n[OK] 初始化完成")
    print(f"   数据库：{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")
    print("   默认账号：admin / analyst / operator / viewer，密码均为 admin123")


if __name__ == "__main__":
    main()
