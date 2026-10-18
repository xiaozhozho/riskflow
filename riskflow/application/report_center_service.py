"""Immutable report snapshots, exports, comments, and schedule metadata."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from riskflow.adapters.persistence.dataset_store import DatasetStore
from riskflow.adapters.persistence.report_store import ReportStore
from riskflow.adapters.persistence.strategy_store import StrategyStore
from riskflow.application.access_policy import can_view
from riskflow.application.report_service import build_report_html
from riskflow.application.store import AppStore


class ReportCenterService:
    """Manage report artifacts derived from immutable backtest runs."""

    def __init__(
        self,
        reports: ReportStore,
        runs: AppStore,
        strategies: StrategyStore,
        datasets: DatasetStore,
    ) -> None:
        self.reports = reports
        self.runs = runs
        self.strategies = strategies
        self.datasets = datasets

    def create(
        self,
        *,
        user: dict[str, Any],
        run_id: str,
        title: str,
        template: str,
        visibility: str,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        if visibility not in {"private", "shared"}:
            raise ValueError("visibility must be private or shared")
        if template not in {"review", "monthly", "executive"}:
            raise ValueError("template must be review, monthly, or executive")
        run = self.runs.get_run(run_id)
        self._check_run_access(user, run)
        if run["status"] != "COMPLETED" or not run.get("result"):
            raise ValueError("Only completed runs can be archived as reports")
        version_snapshot = {
            **run["result"].get("manifest", {}),
            "strategy_version_id": run.get("strategy_version_id"),
            "template": template,
        }
        return self.reports.create(
            owner_user_id=user["id"],
            run_id=run_id,
            strategy_id=(
                self.strategies.get_version(run["strategy_version_id"])["strategy_id"]
                if run.get("strategy_version_id")
                else None
            ),
            strategy_version_id=run.get("strategy_version_id"),
            title=title or f"{run['id']} 回测报告",
            template=template,
            visibility=visibility,
            team_id=team_id,
            payload={
                "run": run,
                "approvals": self.runs.list_approvals(run_id),
                "version_snapshot": version_snapshot,
            },
        )

    def list(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        return [report for report in self.reports.list_all() if can_view(user, report)]

    def get(self, user: dict[str, Any], report_id: str) -> dict[str, Any]:
        report = self.reports.get(report_id)
        if report["deleted_at"] or not can_view(user, report):
            raise KeyError(f"Unknown report: {report_id}")
        return report

    def html(self, user: dict[str, Any], report_id: str) -> str:
        report = self.get(user, report_id)
        return build_report_html(report["payload"]["run"])

    def excel(self, user: dict[str, Any], report_id: str) -> bytes:
        report = self.get(user, report_id)
        run = report["payload"]["run"]
        result = run["result"]
        workbook = Workbook()
        summary = workbook.active
        summary.title = "Summary"
        _append_rows(
            summary,
            [
                ["字段", "值"],
                *[
                    [key, value]
                    for key, value in result.get("summary", {}).items()
                    if not isinstance(value, (dict, list))
                ],
            ],
        )
        nodes = workbook.create_sheet("NodeMetrics")
        _append_rows(
            nodes,
            [
                [
                    "node_id",
                    "tag",
                    "node_type",
                    "matched_total",
                    "risk",
                    "lift",
                    "bad_capture",
                ],
                *[
                    [
                        row.get("node_id"),
                        row.get("tag"),
                        row.get("node_type"),
                        row.get("matched_total"),
                        row.get("risk"),
                        row.get("lift"),
                        row.get("bad_capture"),
                    ]
                    for row in result.get("node_metrics", [])
                ],
            ],
        )
        policy = workbook.create_sheet("Policy")
        _append_rows(
            policy,
            [
                ["order", "tag", "node_type", "condition", "reason_code"],
                *[
                    [
                        node.get("order"),
                        node.get("tag"),
                        node.get("node_type"),
                        str(node.get("condition")),
                        node.get("reason_code"),
                    ]
                    for node in result.get("policy", {}).get("nodes", [])
                ],
            ],
        )
        metadata = workbook.create_sheet("Metadata")
        _append_rows(
            metadata,
            [
                ["字段", "值"],
                ["report_id", report["id"]],
                ["title", report["title"]],
                ["template", report["template"]],
                ["run_id", run["id"]],
                ["policy_hash", result.get("manifest", {}).get("policy_hash")],
                ["sample_sha256", result.get("manifest", {}).get("sample_sha256")],
                ["label_spec", str(result.get("manifest", {}).get("label_spec"))],
                ["created_at", report["created_at"]],
            ],
        )
        output = BytesIO()
        workbook.save(output)
        return output.getvalue()

    def pdf(self, user: dict[str, Any], report_id: str) -> bytes:
        report = self.get(user, report_id)
        run = report["payload"]["run"]
        result = run["result"]
        output = BytesIO()
        font_name = _register_pdf_font()
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "RiskFlowTitle",
            parent=styles["Title"],
            fontName=font_name,
            fontSize=18,
            leading=24,
            spaceAfter=8,
        )
        heading_style = ParagraphStyle(
            "RiskFlowHeading",
            parent=styles["Heading2"],
            fontName=font_name,
            fontSize=12,
            leading=16,
            spaceBefore=10,
            spaceAfter=5,
        )
        body_style = ParagraphStyle(
            "RiskFlowBody",
            parent=styles["BodyText"],
            fontName=font_name,
            fontSize=8,
            leading=12,
        )
        document = SimpleDocTemplate(
            output,
            pagesize=A4,
            leftMargin=16 * mm,
            rightMargin=16 * mm,
            topMargin=14 * mm,
            bottomMargin=14 * mm,
        )
        story = [
            Paragraph(escape(report["title"]), title_style),
            Paragraph(
                escape(
                    f"模板：{report['template']} · run：{run['id']} · "
                    f"生成时间：{report['created_at']}"
                ),
                body_style,
            ),
            Spacer(1, 5 * mm),
        ]
        summary = result.get("summary", {})
        story.append(Paragraph("核心指标", heading_style))
        story.append(
            _pdf_table(
                [
                    ["指标", "数值"],
                    ["样本量", f"{int(summary.get('total', 0)):,}"],
                    ["基准坏账率", f"{float(summary.get('bad_rate', 0)):.2%}"],
                    ["通过率", f"{float(summary.get('approval_rate', 0)):.2%}"],
                    ["坏账捕获率", f"{float(summary.get('bad_capture', 0)):.2%}"],
                    ["剩余坏账率", f"{float(summary.get('remaining_bad_rate', 0)):.2%}"],
                    ["风险下降", f"{float(summary.get('risk_reduction', 0)):.2%}"],
                ],
                font_name,
            )
        )
        story.append(Paragraph("规则节点效果", heading_style))
        story.append(
            _pdf_table(
                [
                    ["顺序", "节点", "类型", "命中", "坏账率", "捕获率"],
                    *[
                        [
                            str(item.get("order", "")),
                            str(item.get("tag", "")),
                            str(item.get("node_type", "")),
                            str(item.get("matched_total", "")),
                            f"{float(item.get('risk', 0)):.2%}",
                            f"{float(item.get('bad_capture', 0)):.2%}",
                        ]
                        for item in result.get("node_metrics", [])
                    ],
                ],
                font_name,
            )
        )
        manifest = result.get("manifest", {})
        story.extend(
            [
                Paragraph("口径与追溯", heading_style),
                Paragraph(
                    escape(
                        f"标签定义：{(manifest.get('label_spec') or {}).get('definition', '-')}；"
                        f"策略哈希：{manifest.get('policy_hash', '-')}；"
                        f"样本哈希：{manifest.get('sample_sha256', '-')}；"
                        f"引擎版本：{manifest.get('engine_version', '-')}；"
                        f"指标版本：{manifest.get('metric_version', '-')}。"
                    ),
                    body_style,
                ),
            ]
        )
        document.build(story)
        return output.getvalue()

    def add_comment(
        self,
        *,
        user: dict[str, Any],
        report_id: str,
        content: str,
    ) -> dict[str, Any]:
        self.get(user, report_id)
        if not content.strip():
            raise ValueError("Comment cannot be empty")
        return self.reports.add_comment(
            report_id=report_id,
            user_id=user["id"],
            user_name=user["display_name"],
            content=content,
        )

    def comments(self, user: dict[str, Any], report_id: str) -> list[dict[str, Any]]:
        self.get(user, report_id)
        return self.reports.list_comments(report_id)

    def create_schedule(
        self,
        *,
        user: dict[str, Any],
        report_id: str,
        name: str,
        cadence: str,
        recipients: list[str],
    ) -> dict[str, Any]:
        self.get(user, report_id)
        if cadence not in {"daily", "weekly", "monthly"}:
            raise ValueError("cadence must be daily, weekly, or monthly")
        return self.reports.create_schedule(
            owner_user_id=user["id"],
            report_id=report_id,
            name=name,
            cadence=cadence,
            recipients=recipients,
        )

    def schedules(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        if user["role"] == "admin":
            return self.reports.list_schedules()
        return [
            item for item in self.reports.list_schedules() if item["owner_user_id"] == user["id"]
        ]

    def _check_run_access(self, user: dict[str, Any], run: dict[str, Any]) -> None:
        if user["role"] == "admin" or run.get("owner_user_id") == user["id"]:
            return
        if run.get("strategy_version_id"):
            version = self.strategies.get_version(run["strategy_version_id"])
            strategy = self.strategies.get(version["strategy_id"])
            if can_view(user, strategy):
                return
        if run.get("dataset_id"):
            dataset = self.datasets.get(run["dataset_id"])
            if can_view(user, dataset):
                return
        raise KeyError(f"Unknown run: {run['id']}")


def _append_rows(sheet: Any, rows: list[list[Any]]) -> None:
    for row in rows:
        sheet.append(row)


def _pdf_table(rows: list[list[str]], font_name: str) -> Table:
    table = Table(rows, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EAF1F8")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#33445C")),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#D7E0EA")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F9FC")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _register_pdf_font() -> str:
    candidates = [
        Path("/System/Library/Fonts/STHeiti Light.ttc"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for path in candidates:
        if not path.exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont("RiskFlowCJK", str(path), subfontIndex=0))
            return "RiskFlowCJK"
        except Exception:
            continue
    return "Helvetica"
