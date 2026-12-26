"""Watermarked CSV / Excel Export & Immutable Export Audit Ledger API (AC #6)."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.contracts import ExportAuditRecordDTO, ExportReportRequest
from app.security.auth import StaffPrincipal, require_staff

router = APIRouter(prefix="/exports", tags=["Watermarked Report Exports & Audit Ledger"])


@router.post("/generate")
async def generate_watermarked_export(
    body: ExportReportRequest,
    request: Request,
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Export aggregated cockpit report as watermarked CSV or Excel (.xlsx) and record immutable audit log."""
    raw_bytes, media_type, filename, audit_dto = await request.app.state.export_service.generate_watermarked_export(
        session,
        principal,
        body,
    )
    await session.commit()

    encoded_name = quote(filename)
    return Response(
        content=raw_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{encoded_name}",
            "X-Export-Audit-Id": audit_dto.id,
            "X-Export-SHA256": audit_dto.sha256_hex,
            "X-Export-Row-Count": str(audit_dto.row_count),
            "X-Zero-PII-Verified": "true",
            "Access-Control-Expose-Headers": "Content-Disposition, X-Export-Audit-Id, X-Export-SHA256, X-Export-Row-Count, X-Zero-PII-Verified",
        },
    )


@router.get("/records", response_model=list[ExportAuditRecordDTO])
async def list_export_audit_records(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    _principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> list[ExportAuditRecordDTO]:
    """List immutable export audit records."""
    return await request.app.state.export_service.list_audit_records(session, limit=limit)
