"""广东白云学院主题关键词种子脚本（幂等，可重复执行）。

用途：
    python scripts/seed_baiyun_keywords.py            # 写入主体词 + 负面词 + 规则
    python scripts/seed_baiyun_keywords.py --dry-run  # 只查看将执行的动作

动作：
  1. 新增/启用主体词「广东白云学院」（别名：广白,白云学院,广东白云）；
  2. 新增校园场景负面词（幂等，已存在的不动）；
  3. 为该主体挂接全部启用负面词规则（match_window=30，启用否定词识别）；
  4. 停用 init_db 预置的演示主体词（深大食堂等），避免与新主题混入；
  5. 补充来源平台字典：B站（bilibili）、百度资讯（baidu_news）；
  6. 登记三个已实现的采集适配器行（bilibili / tieba / baidu_news）。
执行完成后调用 invalidate_matcher() 使运行中服务重新加载匹配器。
"""

from __future__ import annotations

import argparse
from decimal import Decimal

from _bootstrap import bootstrap

bootstrap()

from sqlalchemy import select, update  # noqa: E402

from app.core.config import settings, validate_runtime_config  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    CollectAdapter,
    MonitorKeywordRule,
    MonitorNegativeWord,
    MonitorSubject,
    MonitorWhitelist,
    YuqingSource,
)
from app.services.adapters.schedule import cron_for  # noqa: E402
from app.services.matcher import invalidate_matcher  # noqa: E402

# ---------------------------------------------------------------- 主题定义

SUBJECT = {
    "word": "广东白云学院",
    "alias": "广白,白云学院,广东白云",
    "category": "学校",
    "dept": "宣传部",
    "sense": 2,
}

# 校园场景负面词（word, weight, category）。已存在的词条跳过，权重不会被覆盖。
NEW_NEGATIVE_WORDS: list[tuple[str, str, str]] = [
    ("食品安全", "1.7", "卫生"),
    ("变质", "1.6", "卫生"),
    ("发霉", "1.6", "卫生"),
    ("蟑螂", "1.6", "卫生"),
    ("老鼠", "1.7", "卫生"),
    ("异物", "1.7", "卫生"),
    ("停电", "1.4", "住宿"),
    ("断电", "1.4", "住宿"),
    ("断网", "1.3", "服务"),
    ("停水", "1.5", "住宿"),
    ("退费", "1.3", "价格"),
    ("乱收费", "1.5", "价格"),
    ("强制", "1.4", "管理"),
    ("乱罚款", "1.5", "管理"),
    ("虚假宣传", "1.6", "管理"),
    ("诈骗", "1.6", "安全"),
    ("传销", "1.8", "安全"),
    ("拖欠", "1.4", "管理"),
    ("克扣", "1.5", "管理"),
    ("打人", "1.7", "安全"),
    ("偷拍", "1.7", "安全"),
    ("投诉", "1.4", "服务"),
    ("曝光", "1.6", "其他"),
    ("没人管", "1.4", "服务"),
    ("太贵", "1.3", "价格"),
    ("难吃", "1.2", "餐饮"),
    ("崩溃", "1.4", "服务"),
    ("登不上", "1.2", "服务"),
    ("敷衍", "1.2", "服务"),
]

# 演示主体词（init_db 预置）整体停用，仅保留广东白云学院主题
DEMO_SUBJECT_PREFIX = ("深大食堂", "深圳大学热水", "深大校车", "深大选课系统")

# 白名单补充（v1.7）：正面语境词，出现即豁免所在句的负面命中
WHITELIST_EXTRA: list[tuple[str, str]] = [
    ("超爽", "正面表达"),
    ("很爽", "正面表达"),
    ("舒服", "正面表达"),
    ("不错", "正面表达"),
    ("挺好", "正面表达"),
    ("很好", "正面表达"),
    ("干净", "正面表达"),
    ("整洁", "正面表达"),
    ("实惠", "正面表达"),
    ("方便", "正面表达"),
    ("贴心", "正面表达"),
    ("表扬", "正面表达"),
    ("点赞", "正面表达"),
    ("支持", "正面表达"),
    # v1.28：公告 / 宣传 / 制度类语境。「曝光」「投诉」在这类文本里是中性甚至褒义用法
    # （「最豪华宿舍曝光啦」「举报或投诉电话」「考点指南」），叠加后会把正向内容算成负面。
    # 这些短语足够特异，不会掩盖真正的负面表述（如「投诉电话打不通」仍会因「打不通」另命中）。
    ("曝光啦", "宣传式曝光（褒义）"),
    ("抢先看", "宣传式开场（褒义）"),
    ("举报或投诉", "举报投诉热线表述，非负面事件"),
    ("投诉电话", "投诉热线表述，非负面事件"),
    ("考点指南", "考试指南类信息"),
    ("招聘公告", "公告类信息"),
    ("应急预案", "制度/预案类文档"),
    ("处理预案", "制度/预案类文档"),
    ("推荐报考", "正面表达"),
    ("欢迎报考", "正面表达"),
]

# 补充来源平台（code, name, type, weight）
NEW_SOURCES: list[tuple[str, str, str, str]] = [
    ("bilibili", "B站", "social", "1.2"),
    ("baidu_news", "百度资讯", "media", "1.1"),
    # v1.8：百度搜索结果的真实来源平台归一
    ("baijiahao", "百家号", "media", "1.1"),
    ("weixin", "微信公众号", "media", "1.2"),
    ("zhidao", "百度知道", "forum", "1.0"),
    ("baike", "百度百科", "official", "0.8"),
    ("news_media", "新闻媒体", "media", "1.3"),
]

# 已实现的真实采集适配器（code, name, class）；cron 取统一排期，避免脚本间出现两个口径
REAL_ADAPTERS: list[tuple[str, str, str]] = [
    ("bilibili", "B站公开搜索适配器", "app.services.adapters.bilibili:BilibiliAdapter"),
    ("tieba", "贴吧公开搜索适配器", "app.services.adapters.tieba:TiebaAdapter"),
    ("baidu_news", "百度资讯搜索适配器", "app.services.adapters.baidu_news:BaiduNewsAdapter"),
]


def seed(db, dry_run: bool) -> None:
    # 1. 主体词
    subject = db.execute(
        select(MonitorSubject).where(
            MonitorSubject.word == SUBJECT["word"], MonitorSubject.deleted_at.is_(None)
        )
    ).scalar_one_or_none()
    if subject is None:
        if dry_run:
            print(f"[dry-run] 将新增主体词：{SUBJECT['word']}（别名 {SUBJECT['alias']}）")
            subject = MonitorSubject(id=-1)
        else:
            subject = MonitorSubject(
                word=SUBJECT["word"], alias=SUBJECT["alias"], category=SUBJECT["category"],
                owner_dept=SUBJECT["dept"], sense_level=SUBJECT["sense"], is_enabled=1,
            )
            db.add(subject)
            db.flush()
            print(f"[OK] 新增主体词：{SUBJECT['word']} id={subject.id}")
    else:
        changed = False
        if not subject.is_enabled:
            subject.is_enabled = 1
            changed = True
        if (subject.alias or "") != SUBJECT["alias"]:
            subject.alias = SUBJECT["alias"]
            changed = True
        print(f"[OK] 主体词已存在 id={subject.id}" + ("，已补齐别名/启用状态" if changed else ""))

    # 2. 负面词
    word_rows: dict[str, int] = {}
    added_words = 0
    for word, weight, category in NEW_NEGATIVE_WORDS:
        row = db.execute(
            select(MonitorNegativeWord).where(
                MonitorNegativeWord.word == word, MonitorNegativeWord.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if row is None:
            if not dry_run:
                db.add(
                    MonitorNegativeWord(
                        word=word, weight=Decimal(weight), category=category,
                        is_enabled=1, source="manual",
                    )
                )
            added_words += 1
        elif not row.is_enabled:
            row.is_enabled = 1
    if not dry_run:
        db.flush()
    print(f"[OK] 负面词：新增 {added_words} 个，现有启用词条见规则挂接")

    word_rows = {
        row.word: row.id
        for row in db.execute(
            select(MonitorNegativeWord).where(
                MonitorNegativeWord.deleted_at.is_(None), MonitorNegativeWord.is_enabled == 1
            )
        ).scalars()
    }
    print(f"[OK] 当前启用负面词共 {len(word_rows)} 个")

    # 3. 规则：主体 × 全部启用负面词
    if not dry_run and subject.id and subject.id > 0:
        added_rules = 0
        for word_id in word_rows.values():
            exists = db.execute(
                select(MonitorKeywordRule.id).where(
                    MonitorKeywordRule.subject_id == subject.id,
                    MonitorKeywordRule.negative_word_id == word_id,
                    MonitorKeywordRule.deleted_at.is_(None),
                )
            ).scalar_one_or_none()
            if exists:
                continue
            db.add(
                MonitorKeywordRule(
                    subject_id=subject.id, negative_word_id=word_id,
                    match_window=30, enable_negation=1, min_weight=Decimal("0.00"), is_enabled=1,
                )
            )
            added_rules += 1
        db.flush()
        print(f"[OK] 关键词规则：新增 {added_rules} 条（主体 × 全部启用负面词，窗口 30 字）")
    else:
        print(f"[dry-run] 将为主体挂接 {len(word_rows)} 条规则")

    # 3.5 白名单补充
    for phrase, reason in WHITELIST_EXTRA:
        row = db.execute(
            select(MonitorWhitelist).where(
                MonitorWhitelist.phrase == phrase, MonitorWhitelist.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if row is None:
            if not dry_run:
                db.add(MonitorWhitelist(phrase=phrase, reason=reason, is_enabled=1))
            print(f"[OK] 白名单：新增 {phrase}")

    # 4. 停用演示主体词
    for word in DEMO_SUBJECT_PREFIX:
        row = db.execute(
            select(MonitorSubject).where(
                MonitorSubject.word == word, MonitorSubject.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if row is not None and row.is_enabled:
            if not dry_run:
                db.execute(
                    update(MonitorSubject)
                    .where(MonitorSubject.id == row.id)
                    .values(is_enabled=0)
                )
            print(f"[OK] 已停用演示主体词：{word}")

    # 5. 来源平台
    for code, name, type_, weight in NEW_SOURCES:
        row = db.execute(
            select(YuqingSource).where(
                YuqingSource.code == code, YuqingSource.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if row is None:
            if not dry_run:
                db.add(
                    YuqingSource(
                        name=name, code=code, type=type_,
                        weight=Decimal(weight), is_enabled=1,
                    )
                )
            print(f"[OK] 来源平台：新增 {name}({code})")

    # 6. 适配器登记
    for code, name, cls in REAL_ADAPTERS:
        cron = cron_for(code)
        row = db.execute(
            select(CollectAdapter).where(
                CollectAdapter.code == code, CollectAdapter.deleted_at.is_(None)
            )
        ).scalar_one_or_none()
        if row is None:
            if not dry_run:
                db.add(
                    CollectAdapter(
                        name=name, code=code, adapter_class=cls, cron_expr=cron,
                        is_enabled=1, note="真实抓取公开搜索结果，低频轮询；负面过滤由关键词匹配完成",
                    )
                )
            print(f"[OK] 适配器登记：{code}（{cls}，cron {cron}）")
        else:
            row.is_enabled = 1

    if not dry_run:
        db.commit()
        invalidate_matcher()
        print("[OK] 已提交并通知运行中服务重载匹配器")


def main() -> None:
    parser = argparse.ArgumentParser(description="广东白云学院主题关键词种子")
    parser.add_argument("--dry-run", action="store_true", help="只打印将执行的动作")
    args = parser.parse_args()

    setup_logging("INFO")
    validate_runtime_config()
    with SessionLocal() as db:
        seed(db, args.dry_run)
    print(f"\n[DONE] 数据库：{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")


if __name__ == "__main__":
    main()
