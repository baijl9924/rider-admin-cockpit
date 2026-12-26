"""Watermarked CSV & Excel (.xlsx via MIT openpyxl) Aggregated Report Export + Audit Ledger (AC #6)."""

from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import uuid
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ExportAuditLog, utcnow
from app.middleware.zero_pii import assert_zero_pii_payload
from app.schemas.contracts import ExportAuditRecordDTO, ExportReportRequest
from app.security.auth import StaffPrincipal
from app.services.metrics_service import MetricsService


class ExportService:
    """Generates zero-PII watermarked CSV and Excel exports and persists immutable export audit logs."""

    def __init__(self, metrics_service: MetricsService) -> None:
        self.metrics_service = metrics_service

    async def generate_watermarked_export(
        self,
        session: AsyncSession,
        principal: StaffPrincipal,
        req: ExportReportRequest,
    ) -> tuple[bytes, str, str, ExportAuditRecordDTO]:
        overview = await self.metrics_service.get_overview(
            session,
            principal,
            channel=req.channel,
            city=req.city,
            station_id=req.station_id,
            date_from=req.date_from,
            date_to=req.date_to,
        )

        # Hard Zero-PII check before generating any downloadable artifact
        assert_zero_pii_payload(overview.model_dump(), context="export_overview")

        export_id = str(uuid.uuid4())
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        ts_str = now_utc.strftime("%Y-%m-%d %H:%M:%S UTC")
        filters_dict = overview.kpis.filters.model_dump()
        watermark_text = (
            f"WATERMARK | 内部汇总报表·零个人明文(ZERO-PII) | "
            f"ExportID={export_id} | Actor={principal.user_id}({principal.role.value}) | Time={ts_str}"
        )

        if req.format == "csv":
            raw_bytes, row_count = self._build_csv(overview.model_dump(), req.report_type, watermark_text, filters_dict)
            media_type = "text/csv; charset=utf-8"
            ext = "csv"
        else:
            raw_bytes, row_count = self._build_xlsx(
                overview.model_dump(),
                req.report_type,
                watermark_text,
                export_id,
                principal,
                ts_str,
                filters_dict,
            )
            media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ext = "xlsx"

        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        filename = f"rider_cockpit_{req.report_type}_{now_utc.strftime('%Y%m%d_%H%M%S')}_{export_id[:8]}.{ext}"

        audit = ExportAuditLog(
            id=export_id,
            export_format=req.format,
            report_type=req.report_type,
            filters_json=json.dumps(filters_dict, ensure_ascii=False, sort_keys=True),
            watermark_text=watermark_text,
            actor_id=principal.user_id,
            actor_role=principal.role.value,
            row_count=row_count,
            file_size_bytes=len(raw_bytes),
            sha256_hex=sha256_hex,
            filename=filename,
            created_at=utcnow(),
        )
        session.add(audit)
        await session.flush()

        dto = ExportAuditRecordDTO(
            id=audit.id,
            export_format=audit.export_format,
            report_type=audit.report_type,
            filters=filters_dict,
            watermark_text=audit.watermark_text,
            actor_id=audit.actor_id,
            actor_role=audit.actor_role,
            row_count=audit.row_count,
            file_size_bytes=audit.file_size_bytes,
            sha256_hex=audit.sha256_hex,
            filename=audit.filename,
            created_at=audit.created_at,
        )
        return raw_bytes, media_type, filename, dto

    async def list_audit_records(
        self,
        session: AsyncSession,
        *,
        limit: int = 100,
    ) -> list[ExportAuditRecordDTO]:
        rows = (
            await session.execute(
                select(ExportAuditLog).order_by(ExportAuditLog.created_at.desc()).limit(limit)
            )
        ).scalars().all()
        return [
            ExportAuditRecordDTO(
                id=r.id,
                export_format=r.export_format,
                report_type=r.report_type,
                filters=json.loads(r.filters_json),
                watermark_text=r.watermark_text,
                actor_id=r.actor_id,
                actor_role=r.actor_role,
                row_count=r.row_count,
                file_size_bytes=r.file_size_bytes,
                sha256_hex=r.sha256_hex,
                filename=r.filename,
                created_at=r.created_at,
            )
            for r in rows
        ]

    def _build_csv(
        self,
        overview: dict[str, Any],
        report_type: str,
        watermark_text: str,
        filters_dict: dict[str, Any],
    ) -> tuple[bytes, int]:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([f"# {watermark_text}"])
        writer.writerow([f"# FILTERS: {json.dumps(filters_dict, ensure_ascii=False, sort_keys=True)}"])
        writer.writerow([])

        row_count = 0

        if report_type in ("full_cockpit", "kpis"):
            kpis = overview["kpis"]
            writer.writerow(["[SECTION] Core 7 KPIs"])
            writer.writerow(["metric", "value"])
            kpi_pairs = [
                ("inbound_leads", kpis["inbound_leads"]),
                ("ai_reception_rate", kpis["ai_reception_rate"]),
                ("signup_completion_rate", kpis["signup_completion_rate"]),
                ("ai_first_response_ms_mean", kpis["ai_first_response_ms_mean"]),
                ("ai_first_response_ms_p95", kpis["ai_first_response_ms_p95"]),
                ("booking_to_interview_rate", kpis["booking_to_interview_rate"]),
                ("handoff_rate", kpis["handoff_rate"]),
                ("hired_count", kpis["hired_count"]),
                ("hire_conversion_rate", kpis["hire_conversion_rate"]),
            ]
            for k, v in kpi_pairs:
                writer.writerow([k, v])
                row_count += 1
            writer.writerow([])

        if report_type in ("full_cockpit", "channels"):
            writer.writerow(["[SECTION] Channel Performance"])
            writer.writerow(
                [
                    "channel",
                    "channel_label",
                    "inbound_leads",
                    "ai_reception_rate",
                    "signup_completion_rate",
                    "ai_first_response_ms_mean",
                    "ai_first_response_ms_p95",
                    "booking_to_interview_rate",
                    "handoff_rate",
                    "hired_count",
                    "hire_conversion_rate",
                ]
            )
            for r in overview["channels"]["rows"]:
                writer.writerow(
                    [
                        r["channel"],
                        r["channel_label"],
                        r["inbound_leads"],
                        r["ai_reception_rate"],
                        r["signup_completion_rate"],
                        r["ai_first_response_ms_mean"],
                        r["ai_first_response_ms_p95"],
                        r["booking_to_interview_rate"],
                        r["handoff_rate"],
                        r["hired_count"],
                        r["hire_conversion_rate"],
                    ]
                )
                row_count += 1
            writer.writerow([])

        if report_type in ("full_cockpit", "stations"):
            writer.writerow(["[SECTION] Station Quota Gaps"])
            writer.writerow(
                ["station_id", "station_name", "city", "open_quota", "booked_count", "interviewed_count", "hired_count", "quota_gap", "fill_rate"]
            )
            for r in overview["stations"]["rows"]:
                writer.writerow(
                    [
                        r["station_id"],
                        r["station_name"],
                        r["city"],
                        r["open_quota"],
                        r["booked_count"],
                        r["interviewed_count"],
                        r["hired_count"],
                        r["quota_gap"],
                        r["fill_rate"],
                    ]
                )
                row_count += 1
            writer.writerow([])

        if report_type in ("full_cockpit", "concurrency"):
            writer.writerow(["[SECTION] Concurrency Curve"])
            writer.writerow(["bucket", "concurrent_sessions", "peak_sessions", "design_capacity", "utilization_pct", "over_capacity"])
            for p in overview["concurrency"]["points"]:
                writer.writerow(
                    [p["bucket"], p["concurrent_sessions"], p["peak_sessions"], p["design_capacity"], p["utilization_pct"], p["over_capacity"]]
                )
                row_count += 1
            writer.writerow([])

        if report_type in ("full_cockpit", "qa_summary"):
            qa = overview["qa_summary"]
            writer.writerow(["[SECTION] AI QA Summary"])
            writer.writerow(["sampled_count", "violation_count", "violation_rate"])
            writer.writerow([qa["sampled_count"], qa["violation_count"], qa["violation_rate"]])
            row_count += 1
            writer.writerow(["rank", "knowledge_gap_topic", "miss_count", "affected_cities"])
            for g in qa["top_knowledge_gaps"]:
                writer.writerow([g["rank"], g["topic"], g["miss_count"], "|".join(g["affected_cities"])])
                row_count += 1

        # UTF-8 with BOM for clean Chinese display in Excel
        return buf.getvalue().encode("utf-8-sig"), row_count

    def _build_xlsx(
        self,
        overview: dict[str, Any],
        report_type: str,
        watermark_text: str,
        export_id: str,
        principal: StaffPrincipal,
        ts_str: str,
        filters_dict: dict[str, Any],
    ) -> tuple[bytes, int]:
        wb = Workbook()
        wb.properties.creator = f"{principal.user_id} ({principal.role.value})"
        wb.properties.title = f"Rider Recruiting Admin Cockpit - {report_type}"
        wb.properties.subject = watermark_text
        wb.properties.keywords = "WATERMARK,ZERO-PII,AGGREGATED_ONLY,CONTRACT_V1"
        wb.properties.description = f"Exported at {ts_str}; Filters={json.dumps(filters_dict, ensure_ascii=False)}"

        wm_fill = PatternFill(start_color="FFF7E6", end_color="FFF7E6", fill_type="solid")
        wm_font = Font(name="Arial", size=10, bold=True, color="AD4E00")
        hdr_fill = PatternFill(start_color="1D39C4", end_color="1D39C4", fill_type="solid")
        hdr_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")

        row_count = 0
        first_sheet_used = False

        def add_sheet(title: str, headers: list[str], data_rows: list[list[Any]]) -> None:
            nonlocal first_sheet_used, row_count
            if not first_sheet_used:
                ws = wb.active
                ws.title = title
                first_sheet_used = True
            else:
                ws = wb.create_sheet(title=title)

            # Visible banner watermark on Row 1
            ws["A1"] = watermark_text
            ws["A1"].fill = wm_fill
            ws["A1"].font = wm_font
            ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
            if len(headers) > 1:
                ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))

            # Print header & footer watermark
            ws.oddHeader.center.text = watermark_text
            ws.oddFooter.center.text = f"CONFIDENTIAL AGGREGATED REPORT | {principal.user_id} | {ts_str}"

            # Column headers on Row 2
            for col_idx, h in enumerate(headers, start=1):
                cell = ws.cell(row=2, column=col_idx, value=h)
                cell.fill = hdr_fill
                cell.font = hdr_font

            # Data rows starting Row 3
            for r_idx, row_vals in enumerate(data_rows, start=3):
                for c_idx, val in enumerate(row_vals, start=1):
                    ws.cell(row=r_idx, column=c_idx, value=val)
                row_count += 1

        if report_type in ("full_cockpit", "kpis"):
            k = overview["kpis"]
            add_sheet(
                "KPI_Summary",
                ["指标名称", "字段键", "数值"],
                [
                    ["进线数", "inbound_leads", k["inbound_leads"]],
                    ["AI 接待率", "ai_reception_rate", k["ai_reception_rate"]],
                    ["报名完整率", "signup_completion_rate", k["signup_completion_rate"]],
                    ["AI 首响均值 (ms)", "ai_first_response_ms_mean", k["ai_first_response_ms_mean"]],
                    ["AI 首响 P95 (ms)", "ai_first_response_ms_p95", k["ai_first_response_ms_p95"]],
                    ["预约到面率", "booking_to_interview_rate", k["booking_to_interview_rate"]],
                    ["转人工率", "handoff_rate", k["handoff_rate"]],
                    ["入职人数", "hired_count", k["hired_count"]],
                    ["入职转化率", "hire_conversion_rate", k["hire_conversion_rate"]],
                ],
            )
            add_sheet(
                "Recruitment_Funnel",
                ["阶段", "阶段标识", "人数", "环节转化率", "较进线转化率"],
                [
                    [s["stage_label"], s["stage_key"], s["count"], s["conversion_from_prev"], s["conversion_from_inbound"]]
                    for s in overview["funnel"]["stages"]
                ],
            )

        if report_type in ("full_cockpit", "channels"):
            add_sheet(
                "Channel_Performance",
                ["渠道标识", "渠道名称", "进线", "AI接待率", "报名完整率", "首响均值(ms)", "首响P95(ms)", "预约到面率", "转人工率", "入职", "入职率"],
                [
                    [
                        r["channel"],
                        r["channel_label"],
                        r["inbound_leads"],
                        r["ai_reception_rate"],
                        r["signup_completion_rate"],
                        r["ai_first_response_ms_mean"],
                        r["ai_first_response_ms_p95"],
                        r["booking_to_interview_rate"],
                        r["handoff_rate"],
                        r["hired_count"],
                        r["hire_conversion_rate"],
                    ]
                    for r in overview["channels"]["rows"]
                ],
            )

        if report_type in ("full_cockpit", "stations"):
            add_sheet(
                "Station_Quotas",
                ["站点ID", "站点名称", "城市", "开放名额", "已预约", "已到面", "已入职", "名额缺口", "达成率"],
                [
                    [
                        r["station_id"],
                        r["station_name"],
                        r["city_label"],
                        r["open_quota"],
                        r["booked_count"],
                        r["interviewed_count"],
                        r["hired_count"],
                        r["quota_gap"],
                        r["fill_rate"],
                    ]
                    for r in overview["stations"]["rows"]
                ],
            )

        if report_type in ("full_cockpit", "concurrency"):
            add_sheet(
                "Concurrency_Curve",
                ["时间桶", "平均并发会话", "峰值并发会话", "设计容量线", "容量利用率(%)", "是否超容"],
                [
                    [
                        p["bucket"],
                        p["concurrent_sessions"],
                        p["peak_sessions"],
                        p["design_capacity"],
                        p["utilization_pct"],
                        "是" if p["over_capacity"] else "否",
                    ]
                    for p in overview["concurrency"]["points"]
                ],
            )

        if report_type in ("full_cockpit", "qa_summary"):
            qa = overview["qa_summary"]
            add_sheet(
                "QA_Audit_Summary",
                ["排名", "知识缺口主题", "命中次数", "涉及城市", "治理建议"],
                [
                    [g["rank"], g["topic"], g["miss_count"], "、".join(g["affected_cities"]), g["suggested_action"]]
                    for g in qa["top_knowledge_gaps"]
                ],
            )

        # Dedicated provenance watermark audit sheet
        add_sheet(
            "Watermark_Audit",
            ["属性", "值"],
            [
                ["export_id", export_id],
                ["watermark", watermark_text],
                ["actor_id", principal.user_id],
                ["actor_role", principal.role.value],
                ["exported_at_utc", ts_str],
                ["report_type", report_type],
                ["filters_json", json.dumps(filters_dict, ensure_ascii=False, sort_keys=True)],
                ["zero_pii_verified", "true"],
            ],
        )

        out = io.BytesIO()
        wb.save(out)
        return out.getvalue(), row_count
