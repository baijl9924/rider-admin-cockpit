"""Tests for AC #6: Watermarked CSV & Excel (.xlsx) Export + Immutable Export Audit Ledger."""

from __future__ import annotations

import hashlib
import io

import openpyxl
import pytest

from app.middleware.zero_pii import scan_payload_for_pii
from tests.conftest import make_auth_headers


@pytest.mark.asyncio
async def test_watermarked_csv_export_and_audit_record(seeded_12k_env):
    client, settings, _, _, _ = seeded_12k_env
    headers = make_auth_headers(settings, user_id="admin_alice", role="admin")

    resp = await client.post(
        "/api/v1/exports/generate",
        json={"format": "csv", "report_type": "full_cockpit", "city": "shanghai"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert resp.headers.get("X-Zero-PII-Verified") == "true"

    audit_id = resp.headers.get("X-Export-Audit-Id")
    sha_hdr = resp.headers.get("X-Export-SHA256")
    assert audit_id and sha_hdr
    assert hashlib.sha256(resp.content).hexdigest() == sha_hdr

    csv_text = resp.content.decode("utf-8-sig")
    first_line = csv_text.splitlines()[0]
    assert "WATERMARK" in first_line
    assert "admin_alice" in first_line
    assert audit_id in first_line
    assert "ZERO-PII" in first_line

    # Ensure zero PII anywhere in CSV content
    assert scan_payload_for_pii({"csv_text": csv_text}) == []

    # Verify audit ledger persisted
    r_rec = await client.get("/api/v1/exports/records", headers=headers)
    assert r_rec.status_code == 200
    records = r_rec.json()
    matched = [r for r in records if r["id"] == audit_id]
    assert len(matched) == 1
    assert matched[0]["export_format"] == "csv"
    assert matched[0]["actor_id"] == "admin_alice"
    assert matched[0]["sha256_hex"] == sha_hdr
    assert matched[0]["filters"]["city"] == "shanghai"


@pytest.mark.asyncio
async def test_watermarked_xlsx_export_sheets_headers_properties_and_audit_ledger(seeded_12k_env):
    client, settings, _, _, _ = seeded_12k_env
    headers = make_auth_headers(settings, user_id="ops_bob", role="ops")

    resp = await client.post(
        "/api/v1/exports/generate",
        json={"format": "xlsx", "report_type": "full_cockpit", "channel": "douyin"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert "spreadsheetml" in resp.headers["content-type"]
    audit_id = resp.headers.get("X-Export-Audit-Id")
    sha_hdr = resp.headers.get("X-Export-SHA256")
    assert audit_id and sha_hdr
    assert hashlib.sha256(resp.content).hexdigest() == sha_hdr

    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    expected_sheets = {
        "KPI_Summary",
        "Recruitment_Funnel",
        "Channel_Performance",
        "Station_Quotas",
        "Concurrency_Curve",
        "QA_Audit_Summary",
        "Watermark_Audit",
    }
    assert expected_sheets.issubset(set(wb.sheetnames))

    # 1. Workbook metadata watermark
    assert "ops_bob" in (wb.properties.creator or "")
    assert "WATERMARK" in (wb.properties.subject or "")
    assert "ZERO-PII" in (wb.properties.keywords or "")

    # 2. Every sheet has visible banner watermark on Row 1 AND print header/footer watermark
    all_cell_texts = []
    for name in wb.sheetnames:
        ws = wb[name]
        banner = str(ws["A1"].value or "")
        assert "WATERMARK" in banner, f"Missing banner watermark in sheet {name}"
        assert "ops_bob" in banner
        assert audit_id in banner
        assert "WATERMARK" in (ws.oddHeader.center.text or "")
        assert "ops_bob" in (ws.oddFooter.center.text or "")
        for row in ws.iter_rows(values_only=True):
            for val in row:
                if isinstance(val, str):
                    all_cell_texts.append(val)

    # 3. Dedicated Watermark_Audit sheet records exact export_id and zero_pii_verified
    wm_sheet = wb["Watermark_Audit"]
    wm_kv = {str(r[0]): str(r[1]) for r in wm_sheet.iter_rows(min_row=3, values_only=True) if r[0]}
    assert wm_kv["export_id"] == audit_id
    assert wm_kv["actor_id"] == "ops_bob"
    assert wm_kv["zero_pii_verified"] == "true"

    # 4. Zero PII anywhere in workbook cells
    assert scan_payload_for_pii(all_cell_texts) == []

    # 5. Export audit ledger contains exact matching entry
    r_rec = await client.get("/api/v1/exports/records", headers=headers)
    matched = [r for r in r_rec.json() if r["id"] == audit_id]
    assert len(matched) == 1
    assert matched[0]["export_format"] == "xlsx"
    assert matched[0]["actor_id"] == "ops_bob"
    assert matched[0]["file_size_bytes"] == len(resp.content)
