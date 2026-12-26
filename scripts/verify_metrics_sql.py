#!/usr/bin/env python3
"""Independent SQL vs Cockpit API parity verifier (AC #1).

Runs `scripts/sql/verify_core_metrics.sql` directly against the database across global and
filtered slices (channel / city / station / date range) and asserts 100% exact equality
against the FastAPI `/api/v1/cockpit/kpis` endpoint on all 7 core metrics.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import httpx
from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings, get_settings
from app.db.session import create_engine_and_sessionmaker
from app.main import create_app
from app.security.auth import create_staff_jwt

SQL_FILE = ROOT / "scripts" / "sql" / "verify_core_metrics.sql"

COMPARE_FIELDS = (
    "inbound_leads",
    "ai_reception_rate",
    "signup_completion_rate",
    "ai_first_response_ms_mean",
    "ai_first_response_ms_p95",
    "booking_to_interview_rate",
    "handoff_rate",
    "hired_count",
    "hire_conversion_rate",
)

SLICE_CASES = [
    ("global_all", {}),
    ("channel_douyin", {"channel": "douyin"}),
    ("city_shanghai", {"city": "shanghai"}),
    ("station_pudong", {"station_id": "st_sh_pudong_01"}),
    ("date_window", {"date_from": "2026-12-15", "date_to": "2026-12-22"}),
    ("combined_4d", {"channel": "wechat_qr", "city": "beijing", "station_id": "st_bj_chaoyang_01", "date_from": "2026-12-14", "date_to": "2026-12-25"}),
]


async def run_verification(database_url: str) -> dict:
    sql_text = SQL_FILE.read_text(encoding="utf-8")
    settings = Settings(database_url=database_url, auto_seed_on_empty=False)
    app = create_app(settings)
    engine, session_factory = create_engine_and_sessionmaker(database_url)
    token = create_staff_jwt(secret=settings.jwt_secret, user_id="admin_alice", role="admin", cities=["*"], stations=["*"])
    headers = {"Authorization": f"Bearer {token}"}

    results = []
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            async with session_factory() as session:
                for label, filt in SLICE_CASES:
                    sql_params = {
                        "channel": filt.get("channel"),
                        "city": filt.get("city"),
                        "station_id": filt.get("station_id"),
                        "date_from": filt.get("date_from"),
                        "date_to": filt.get("date_to"),
                    }
                    sql_row = dict((await session.execute(text(sql_text), sql_params)).mappings().one())

                    resp = await client.get("/api/v1/cockpit/kpis", params=filt, headers=headers)
                    assert resp.status_code == 200, f"API error for {label}: {resp.status_code} {resp.text}"
                    api_data = resp.json()

                    mismatches = []
                    for field in COMPARE_FIELDS:
                        v_sql = round(float(sql_row[field]), 4)
                        v_api = round(float(api_data[field]), 4)
                        if abs(v_sql - v_api) > 1e-6:
                            mismatches.append({"field": field, "sql": v_sql, "api": v_api})

                    if mismatches:
                        raise AssertionError(f"Metric mismatch in slice '{label}': {mismatches}")

                    results.append(
                        {
                            "slice": label,
                            "filters": filt,
                            "events_scanned": int(api_data["total_events_scanned"]),
                            "inbound_leads": int(api_data["inbound_leads"]),
                            "ai_reception_rate": api_data["ai_reception_rate"],
                            "signup_completion_rate": api_data["signup_completion_rate"],
                            "ai_first_response_ms_mean": api_data["ai_first_response_ms_mean"],
                            "ai_first_response_ms_p95": api_data["ai_first_response_ms_p95"],
                            "booking_to_interview_rate": api_data["booking_to_interview_rate"],
                            "handoff_rate": api_data["handoff_rate"],
                            "hired_count": int(api_data["hired_count"]),
                            "status": "EXACT_MATCH",
                        }
                    )

    await engine.dispose()
    return {"verified_slices": len(results), "results": results}


async def _main() -> None:
    parser = argparse.ArgumentParser(description="Verify all 7 core cockpit metrics match raw SQL exactly.")
    parser.add_argument("--database-url", type=str, default=None)
    args = parser.parse_args()
    db_url = args.database_url or get_settings().database_url
    report = await run_verification(db_url)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(_main())
