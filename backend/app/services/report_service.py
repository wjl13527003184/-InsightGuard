"""报表中心与导出（FR-033 ~ FR-036 / R-17 / EDGE-030/031/032）。

支持日报 / 周报 / 自定义区间与「舆情明细」导出，格式为 xlsx / csv / pdf。
PDF 使用 reportlab 内置中文 CID 字体 `STSong-Light`，无需外部字体文件即可避免乱码（R-17）。
"""

from __future__ import annotations

import csv
import os
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import errors as E
from app.core.config import settings
from app.core.logging import get_logger
from app.core.timeutil import day_start, now, parse_datetime, today
from app.models.alert import DispatchOrder
from app.models.keyword import MonitorSubject
from app.models.post import YuqingAnalysis, YuqingPost
from app.models.task import ReportTask
from app.services import alert_service, cluster_service, config_service, stats
from app.services.dashboard_service import distribution, kpi, trend
from app.services.task_error import describe_task_error

logger = get_logger(__name__)

REPORT_TYPES = {"daily", "weekly", "custom", "posts"}
FILE_FORMATS = {"xlsx", "csv", "pdf"}
MAX_RANGE_DAYS = 366
PDF_FONT_NAME = "STSong-Light"
PDF_FONT_CANDIDATES = ("NotoSansSC-Regular.ttf", "SourceHanSansSC-Regular.otf", "simhei.ttf")


# ---------------------------------------------------------------- 任务


def _json_safe(value: Any) -> Any:
    """把 `dim_filter` 里的 datetime 等非 JSON 原生类型转成字符串。

    `dim_filter` 写入 `report_task.dim_filter`（JSON 列）时会被 json.dumps，
    直接放 datetime 会抛 `TypeError: Object of type datetime is not JSON serializable`，
    整个导出/报表接口返回 500（EDGE-030）；读取时由 `load_posts` 再还原成 datetime。
    """
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def create_task(
    db: Session,
    *,
    report_type: str,
    range_start: datetime,
    range_end: datetime,
    file_format: str = "xlsx",
    dimensions: list[str] | None = None,
    dim_filter: dict[str, Any] | None = None,
    post_filters: dict[str, Any] | None = None,
    created_by: int | None = None,
    idempotent_key: str | None = None,
    title: str | None = None,
) -> ReportTask:
    if report_type not in REPORT_TYPES:
        raise E.param_invalid(f"报表类型只能为 {'/'.join(sorted(REPORT_TYPES))}")
    if file_format not in FILE_FORMATS:
        raise E.param_invalid(f"导出格式只能为 {'/'.join(sorted(FILE_FORMATS))}")
    if range_start >= range_end:
        raise E.range_invalid("区间起点必须早于终点")
    if (range_end - range_start).days > MAX_RANGE_DAYS:
        raise E.range_invalid(f"区间跨度不能超过 {MAX_RANGE_DAYS} 天，请拆分后导出")

    if idempotent_key:
        exists = db.execute(
            select(ReportTask).where(ReportTask.idempotent_key == idempotent_key)
        ).scalar_one_or_none()
        if exists is not None:
            return exists

    retain_days = int(config_service.get_value(db, "report_retain_days", 7) or 7)
    task = ReportTask(
        type=report_type,
        title=title or f"{report_type}报表",
        range_start=range_start,
        range_end=range_end,
        dimensions=",".join(dimensions or []) or "time,platform,level,emotion,dispatch",
        dim_filter=_json_safe({**(dim_filter or {}), "postFilters": post_filters or {}}),
        file_format=file_format,
        status="queued",
        created_by=created_by,
        idempotent_key=idempotent_key,
        expire_at=now() + timedelta(days=retain_days),
    )
    db.add(task)
    db.flush()
    task_id = task.id
    db.commit()
    from app.tasks import executor

    executor.submit(run_report, task_id)
    db.refresh(task)
    return task


def retry_task(db: Session, task_id: int) -> ReportTask:
    """把失败/已完成的报表任务重新排队并提交后台执行（FR-035）。

    原先这段「校验状态 → 改字段 → flush → commit → 提交线程池」写在路由里，
    事务边界与状态机分散在两层；这里与 `create_task` 保持同一套写法。
    """
    task = get_task(db, task_id)
    if task.status == "running":
        raise E.state_conflict("报表正在生成中，请稍后查看结果")
    task.status = "queued"
    task.error_msg = None
    task.finished_at = None
    db.flush()
    db.commit()  # 后台任务在独立会话中执行，需先可见
    from app.tasks import executor

    executor.submit(run_report, task_id)
    db.refresh(task)
    return task


def delete_task(db: Session, task_id: int) -> None:
    """软删除报表任务记录，并清理已生成的文件（FR-036）。"""
    task = get_task(db, task_id)
    if task.file_path and os.path.exists(task.file_path):
        try:
            os.remove(task.file_path)
        except OSError as exc:  # pragma: no cover - 文件被占用等边缘情况
            logger.warning("报表文件清理失败", extra={"path": task.file_path, "error": str(exc)})
    task.deleted_at = now()
    db.flush()


def run_report(task_id: int) -> None:
    from app.db.session import session_scope

    with session_scope() as db:
        task = db.get(ReportTask, task_id)
        if task is None:
            return
        task.status = "running"
        task.started_at = now()
        db.commit()
        try:
            payload = collect_data(db, task)
            path, size = render(db, task, payload)
            task.file_path = str(path)
            task.file_size = size
            task.summary_json = payload.get("summary")
            task.status = "success"
            task.finished_at = now()
            db.commit()
            logger.info(
                "报表生成完成",
                extra={"taskId": task_id, "format": task.file_format, "size": size},
            )
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            task = db.get(ReportTask, task_id)
            if task is not None:
                task.status = "failed"
                task.error_msg = describe_task_error(exc, kind="报表生成")
                task.finished_at = now()
                db.commit()
            logger.exception("报表生成失败", extra={"taskId": task_id})
            raise


# ---------------------------------------------------------------- 数据采集


def collect_data(db: Session, task: ReportTask) -> dict[str, Any]:
    start, end = task.range_start, task.range_end

    summary = kpi(db, days=max(1, (end - start).days))
    data: dict[str, Any] = {
        "title": task.title or "舆情分析报表",
        "rangeStart": start.strftime("%Y-%m-%d %H:%M:%S"),
        "rangeEnd": end.strftime("%Y-%m-%d %H:%M:%S"),
        "type": task.type,
        "generatedAt": now().strftime("%Y-%m-%d %H:%M:%S"),
        "summary": summary,
        "levelDistribution": distribution(db, start, end, by="negativeLevel"),
        "emotionDistribution": distribution(db, start, end, by="emotionLevel"),
        "platformDistribution": distribution(db, start, end, by="platform"),
        "trend": trend(db, days=max(1, min(31, (end - start).days or 1))),
        "alertOverview": alert_service.alert_overview(db, start, end),
        "dispatchStats": dispatch_stats(db, start, end),
        "topics": cluster_service.topic_trends(db, days=max(7, min(30, (end - start).days or 7))),
        "deptStats": dept_stats(db, start, end),
        "posts": load_posts(db, task),
    }
    return data


def load_posts(db: Session, task: ReportTask) -> list[dict[str, Any]]:
    """报表内附带的舆情明细列表（默认按风险分倒序取前 500 条）。"""
    post_filters = dict((task.dim_filter or {}).get("postFilters") or {})
    # 入库时为写 JSON 列把时间转成了字符串，这里还原成 datetime 再交给 build_query
    for key in ("startTime", "endTime", "publishStart", "publishEnd"):
        if post_filters.get(key):
            parsed = parse_datetime(post_filters[key])
            if parsed is None:
                post_filters.pop(key)
            else:
                post_filters[key] = parsed
    post_filters.setdefault("startTime", task.range_start)
    post_filters.setdefault("endTime", task.range_end)
    limit = int((task.dim_filter or {}).get("postLimit", 500))
    limit = max(0, min(limit, 5000))
    if limit == 0:
        return []

    from app.services.post_service import build_query

    rows = db.execute(
        build_query(post_filters)
        .order_by(YuqingAnalysis.risk_score.desc(), YuqingPost.id.desc())
        .limit(limit)
    ).all()
    if len(rows) > settings.EXPORT_MAX_ROWS:
        raise E.file_too_large(
            f"导出结果集超过上限 {settings.EXPORT_MAX_ROWS} 行，请收窄筛选条件后重试"
        )

    return [
        {
            "id": post.id,
            "title": post.title,
            "platformCode": post.platform_code,
            "author": post.author or "",
            "publishTime": post.publish_time.strftime("%Y-%m-%d %H:%M:%S") if post.publish_time else "",
            "collectTime": post.collect_time.strftime("%Y-%m-%d %H:%M:%S") if post.collect_time else "",
            "riskScore": analysis.risk_score if analysis else "",
            "negativeLevel": analysis.negative_level if analysis else "",
            "emotionLevel": analysis.emotion_level if analysis else "",
            "spreadTrend": analysis.spread_trend if analysis else "",
            "negativeSummary": analysis.negative_summary if analysis else "",
            "dispatchStatus": dispatch_status,
            "matchedWords": post.matched_words or "",
            "url": post.url or "",
        }
        for post, analysis, dispatch_status, _subject in rows
    ]


def dispatch_stats(db: Session, start: datetime, end: datetime) -> list[dict[str, Any]]:
    rows = db.execute(
        select(DispatchOrder.dept, DispatchOrder.status, func.count())
        .where(
            DispatchOrder.deleted_at.is_(None),
            DispatchOrder.created_at >= start,
            DispatchOrder.created_at < end,
        )
        .group_by(DispatchOrder.dept, DispatchOrder.status)
    ).all()
    grouped: dict[str, dict[str, int]] = {}
    for dept, status, count in rows:
        grouped.setdefault(dept or "未指派", {})[status] = int(count)
    return [
        {
            "dept": dept,
            "total": sum(statuses.values()),
            "statuses": statuses,
        }
        for dept, statuses in grouped.items()
    ]


def dept_stats(db: Session, start: datetime, end: datetime) -> list[dict[str, Any]]:
    """按主体词所属部门的舆情量统计（多维报表维度之一）。"""
    rows = db.execute(
        select(
            MonitorSubject.owner_dept,
            func.count(),
            func.avg(YuqingAnalysis.risk_score),
        )
        # 显式指定 FROM，避免 SQLAlchemy 从首个列推断出 MonitorSubject 后重复 JOIN
        .select_from(YuqingPost)
        .join(MonitorSubject, MonitorSubject.id == YuqingPost.subject_id)
        .join(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        # 与看板共用同一份有效数据口径，保证报表与看板数字一致（AGENTS.md 硬性约束 #2）
        .where(*stats.effective_conditions(start, end))
        .group_by(MonitorSubject.owner_dept)
    ).all()
    return [
        {
            "dept": row[0] or "未指定",
            "count": int(row[1]),
            "avgRiskScore": round(float(row[2] or 0), 2),
        }
        for row in rows
    ]


# ---------------------------------------------------------------- 渲染


def render(db: Session, task: ReportTask, payload: dict[str, Any]) -> tuple[Any, int]:
    stamp = now().strftime("%Y%m%d%H%M%S")
    base = f"{task.type}_{stamp}_{task.id}"
    if task.file_format == "xlsx":
        path = settings.report_dir / f"{base}.xlsx"
        render_excel(path, payload)
    elif task.file_format == "csv":
        path = settings.report_dir / f"{base}.csv"
        render_csv(path, payload)
    else:
        path = settings.report_dir / f"{base}.pdf"
        render_pdf(path, payload)
    return path, os.path.getsize(path)


def _sheet_rows(payload: dict[str, Any]) -> dict[str, list[list[Any]]]:
    summary = payload["summary"]
    sheets: dict[str, list[list[Any]]] = {}

    overview: list[list[Any]] = [
        ["报表名称", payload["title"]],
        ["统计区间", f"{payload['rangeStart']} ~ {payload['rangeEnd']}"],
        ["生成时间", payload["generatedAt"]],
        [],
        ["指标", "数值"],
        ["负面舆情总量", summary["totalPosts"]],
        ["平均风险分", summary["averageRiskScore"]],
        ["预警触发次数", summary["alertCount"]],
        ["处置完成率(%)", summary["handleRate"]],
        ["误报率(%)", summary["falsePositiveRate"]],
    ]
    sheets["汇总"] = overview

    def _dist_table(title: str, rows: list[dict[str, Any]]) -> list[list[Any]]:
        table: list[list[Any]] = [[title, "数量", "占比(%)"]]
        table.extend([[row["name"], row["value"], row["ratio"]] for row in rows])
        return table

    sheets["维度分布"] = (
        _dist_table("负面等级", payload["levelDistribution"])
        + [[]]
        + _dist_table("情绪强度", payload["emotionDistribution"])
        + [[]]
        + _dist_table("来源平台", payload["platformDistribution"])
    )

    trend_rows: list[list[Any]] = [["日期", "总量", *[item["name"] for item in payload["trend"]["series"]]]]
    for index, day in enumerate(payload["trend"]["dates"]):
        trend_rows.append(
            [day, payload["trend"]["totals"][index]]
            + [item["data"][index] for item in payload["trend"]["series"]]
        )
    sheets["趋势"] = trend_rows

    alert_rows: list[list[Any]] = [["预警指标", "数值"]]
    alert_rows.extend([
        ["预警总数", payload["alertOverview"]["total"]],
        ["待确认", payload["alertOverview"]["pending"]],
        ["发送失败次数", payload["alertOverview"]["failedSends"]],
    ])
    for level, count in payload["alertOverview"]["byLevel"].items():
        alert_rows.append([f"等级 {level}", count])
    sheets["预警"] = alert_rows

    dept_rows: list[list[Any]] = [["部门", "工单总数", "状态明细"]]
    for item in payload["dispatchStats"]:
        detail = "；".join(f"{key}:{value}" for key, value in item["statuses"].items())
        dept_rows.append([item["dept"], item["total"], detail])
    dept_rows.append([])
    dept_rows.append(["责任部门", "舆情量", "平均风险分"])
    for item in payload["deptStats"]:
        dept_rows.append([item["dept"], item["count"], item["avgRiskScore"]])
    sheets["处置与部门"] = dept_rows

    topic_rows: list[list[Any]] = [["话题簇", "热度", "样本数", "趋势", "时间窗"]]
    for item in payload["topics"]:
        topic_rows.append([
            item["name"], item["heat"], item["sampleCount"], item["trend"],
            f"{item['windowStart']} ~ {item['windowEnd']}",
        ])
    sheets["热点话题"] = topic_rows

    post_rows: list[list[Any]] = [[
        "ID", "标题", "平台", "作者", "发布时间", "入库时间", "风险分", "负面等级",
        "情绪强度", "传播趋势", "处置状态", "命中负面词", "负面摘要", "链接",
    ]]
    for post in payload["posts"]:
        post_rows.append([
            post["id"], post["title"], post["platformCode"], post["author"],
            post["publishTime"], post["collectTime"],
            post["riskScore"], post["negativeLevel"], post["emotionLevel"], post["spreadTrend"],
            post["dispatchStatus"], post["matchedWords"], post["negativeSummary"], post["url"],
        ])
    sheets["舆情明细"] = post_rows
    return sheets


def render_excel(path, payload: dict[str, Any]) -> None:
    """write_only 模式流式写出，控制内存占用（NFR-005）。"""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font

    sheets = _sheet_rows(payload)
    workbook = Workbook(write_only=True)
    for name, rows in sheets.items():
        sheet = workbook.create_sheet(title=name[:31])
        # write_only 模式的 Worksheet 不提供 max_row，需自行按序号判断表头行
        for index, row in enumerate(rows):
            cells = []
            for value in row:
                cell = WriteOnlyCell(sheet, value=value)
                cell.alignment = Alignment(vertical="center", wrap_text=name == "舆情明细" and len(str(value)) > 30)
                if index == 0:
                    cell.font = Font(bold=True)
                cells.append(cell)
            sheet.append(cells)
    workbook.save(str(path))


def render_csv(path, payload: dict[str, Any]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        for name, rows in _sheet_rows(payload).items():
            writer.writerow([f"【{name}】"])
            writer.writerows(rows)
            writer.writerow([])


def _register_pdf_font() -> str:
    """优先使用项目自带中文字体，否则使用 reportlab 内置 CID 字体（R-17）。"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont

    for candidate in PDF_FONT_CANDIDATES:
        font_file = settings.font_dir / candidate
        if font_file.exists():
            try:
                from reportlab.pdfbase.ttfonts import TTFont

                pdfmetrics.registerFont(TTFont("YQCustom", str(font_file)))
                return "YQCustom"
            except Exception:  # noqa: BLE001
                continue
    try:
        pdfmetrics.registerFont(UnicodeCIDFont(PDF_FONT_NAME))
        return PDF_FONT_NAME
    except Exception as exc:  # noqa: BLE001
        logger.warning("PDF 中文字体注册失败，将使用 Helvetica（可能乱码）", extra={"reason": str(exc)})
        return "Helvetica"


def render_pdf(path, payload: dict[str, Any]) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    font_name = _register_pdf_font()
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("YQTitle", parent=styles["Title"], fontName=font_name, fontSize=18, leading=24)
    heading_style = ParagraphStyle("YQHeading", parent=styles["Heading2"], fontName=font_name, fontSize=13, leading=18)
    body_style = ParagraphStyle("YQBody", parent=styles["BodyText"], fontName=font_name, fontSize=9, leading=13)

    sheets = _sheet_rows(payload)
    document = SimpleDocTemplate(
        str(path), pagesize=landscape(A4),
        leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
        title=payload["title"],
    )
    story: list[Any] = [
        Paragraph(payload["title"], title_style),
        Paragraph(f"统计区间：{payload['rangeStart']} ~ {payload['rangeEnd']}", body_style),
        Paragraph(f"生成时间：{payload['generatedAt']}", body_style),
        Spacer(1, 6 * mm),
    ]

    for index, (name, rows) in enumerate(sheets.items()):
        if index > 0:
            story.append(PageBreak())
        story.append(Paragraph(name, heading_style))
        story.append(Spacer(1, 3 * mm))

        clean_rows = [[str(cell) if cell not in (None, "") else "-" for cell in row] for row in rows if row]
        if not clean_rows:
            story.append(Paragraph("本期无", body_style))
            continue

        width = min(len(clean_rows[0]), 13)
        table_data = [row[:width] for row in clean_rows]
        column_widths = None
        if name == "舆情明细":
            column_widths = [14 * mm, 52 * mm, 20 * mm, 24 * mm, 26 * mm, 16 * mm, 20 * mm, 20 * mm,
                             20 * mm, 20 * mm, 28 * mm, 60 * mm, 30 * mm][:width]
        table = Table(table_data, colWidths=column_widths, repeatRows=1)
        table.setStyle(
            TableStyle([
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F2F3F5")),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#DCDFE6")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ])
        )
        story.append(table)
    document.build(story)


# ---------------------------------------------------------------- 查询与维护


def task_to_dict(task: ReportTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "type": task.type,
        "title": task.title,
        "rangeStart": task.range_start.strftime("%Y-%m-%d %H:%M:%S") if task.range_start else None,
        "rangeEnd": task.range_end.strftime("%Y-%m-%d %H:%M:%S") if task.range_end else None,
        "dimensions": [item for item in (task.dimensions or "").split(",") if item],
        "fileFormat": task.file_format,
        "fileName": os.path.basename(task.file_path) if task.file_path else None,
        "fileSize": task.file_size,
        "status": task.status,
        "errorMsg": task.error_msg,
        "summary": task.summary_json,
        "createdBy": task.created_by,
        "expireAt": task.expire_at.strftime("%Y-%m-%d %H:%M:%S") if task.expire_at else None,
        "finishedAt": task.finished_at.strftime("%Y-%m-%d %H:%M:%S") if task.finished_at else None,
        "createdAt": task.created_at.strftime("%Y-%m-%d %H:%M:%S") if task.created_at else None,
    }


def get_task(db: Session, task_id: int) -> ReportTask:
    task = db.get(ReportTask, task_id)
    if task is None or task.deleted_at is not None:
        raise E.not_found("报表任务不存在")
    return task


def list_tasks(
    db: Session, *, type_: str | None = None, status: str | None = None,
    created_by: int | None = None, page: int = 1, page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(ReportTask).where(ReportTask.deleted_at.is_(None))
    if type_:
        stmt = stmt.where(ReportTask.type == type_)
    if status:
        stmt = stmt.where(ReportTask.status == status)
    if created_by:
        stmt = stmt.where(ReportTask.created_by == int(created_by))
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(ReportTask.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return [task_to_dict(row) for row in rows], int(total)


def resolve_download(db: Session, task_id: int) -> tuple[ReportTask, Any]:
    task = get_task(db, task_id)
    if task.status != "success":
        raise E.state_conflict(f"报表尚未生成完成（当前状态：{task.status}），请稍后重试")
    if not task.file_path or not os.path.exists(task.file_path):
        raise E.file_gone()
    if task.expire_at and task.expire_at < now():
        raise E.file_gone()
    return task, task.file_path


def cleanup_expired(db: Session) -> dict[str, Any]:
    """清理过期报表文件（EDGE-032）与任务记录。"""
    rows = db.execute(
        select(ReportTask).where(
            ReportTask.deleted_at.is_(None),
            ReportTask.expire_at.isnot(None),
            ReportTask.expire_at < now(),
        )
    ).scalars().all()
    removed = 0
    for row in rows:
        if row.file_path and os.path.exists(row.file_path):
            try:
                os.remove(row.file_path)
            except OSError:
                pass
        row.file_path = None
        row.deleted_at = now()
        removed += 1
    if removed:
        db.flush()
    return {"removed": removed}


def report_types() -> list[dict[str, Any]]:
    return [
        {"type": "daily", "name": "日报", "defaultDays": 1},
        {"type": "weekly", "name": "周报", "defaultDays": 7},
        {"type": "custom", "name": "自定义区间", "defaultDays": 30},
        {"type": "posts", "name": "舆情明细导出", "defaultDays": 7},
    ]


def default_range(report_type: str) -> tuple[datetime, datetime]:
    days = {"daily": 1, "weekly": 7, "posts": 7}.get(report_type, 30)
    end = day_start(today()) + timedelta(days=1)
    start = end - timedelta(days=days)
    return start, end
