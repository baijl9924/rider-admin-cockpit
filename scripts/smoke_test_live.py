#!/usr/bin/env python3
"""End-to-end HTTP smoke test against a live running Rider Admin Cockpit server."""

from __future__ import annotations

import argparse
import io
import json
import sys

import httpx
import openpyxl


def run_smoke(base_url: str) -> None:
    base = base_url.rstrip("/")
    with httpx.Client(base_url=base, timeout=15.0) as client:
        # 1. Health check & built SPA root
        r_hz = client.get("/healthz")
        assert r_hz.status_code == 200, f"healthz failed: {r_hz.text}"
        hz = r_hz.json()
        assert hz["status"] == "ok" and hz["events_count"] >= 12000, f"Unexpected healthz: {hz}"

        r_root = client.get("/")
        assert r_root.status_code == 200 and "<div id=\"root\">" in r_root.text

        # 2. Staff JWT authentication (admin_alice + ops_bob)
        tok_alice = client.post("/api/v1/auth/staff/token", json={"user_id": "admin_alice"}).json()["access_token"]
        tok_bob = client.post("/api/v1/auth/staff/token", json={"user_id": "ops_bob"}).json()["access_token"]
        h_alice = {"Authorization": f"Bearer {tok_alice}"}
        h_bob = {"Authorization": f"Bearer {tok_bob}"}

        # 3. Cockpit overview + Zero-PII header
        r_ov = client.get("/api/v1/cockpit/overview", headers=h_alice)
        assert r_ov.status_code == 200
        assert r_ov.headers.get("X-Zero-PII-Verified") == "true"
        ov = r_ov.json()
        assert ov["kpis"]["inbound_leads"] > 0
        assert len(ov["funnel"]["stages"]) == 5
        assert len(ov["channels"]["rows"]) >= 6
        assert len(ov["stations"]["rows"]) >= 10
        assert len(ov["concurrency"]["points"]) >= 1
        assert ov["qa_summary"]["sampled_count"] > 0

        # 4. Task 1 contract export (AC #5)
        r_t1 = client.get("/api/v1/config/export/task1", headers=h_alice)
        assert r_t1.status_code == 200
        t1 = r_t1.json()
        assert {"name", "phone", "birth_ym"}.issubset(set(t1["llm_guardrails"]["forbidden_llm_fields"]))

        # 5. Watermarked Excel export + audit record (AC #6)
        r_xlsx = client.post(
            "/api/v1/exports/generate",
            json={"format": "xlsx", "report_type": "full_cockpit", "city": "shanghai"},
            headers=h_bob,
        )
        assert r_xlsx.status_code == 200
        audit_id = r_xlsx.headers.get("X-Export-Audit-Id")
        assert audit_id
        wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
        assert "WATERMARK" in str(wb["KPI_Summary"]["A1"].value)
        assert "Watermark_Audit" in wb.sheetnames

        r_recs = client.get("/api/v1/exports/records", headers=h_bob)
        assert r_recs.status_code == 200
        assert any(r["id"] == audit_id for r in r_recs.json())

        print(
            json.dumps(
                {
                    "status": "SMOKE_PASS",
                    "base_url": base,
                    "events_count": hz["events_count"],
                    "inbound_leads": ov["kpis"]["inbound_leads"],
                    "hired_count": ov["kpis"]["hired_count"],
                    "forbidden_llm_fields": t1["llm_guardrails"]["forbidden_llm_fields"],
                    "xlsx_export_audit_id": audit_id,
                    "xlsx_bytes": len(r_xlsx.content),
                },
                ensure_ascii=False,
                indent=2,
            )
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    run_smoke(args.base_url)


if __name__ == "__main__":
    main()
