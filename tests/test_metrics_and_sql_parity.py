"""Tests for AC #1 (7 core metrics SQL parity with >=12,000 events) and AC #3 (5 blocks x 4 filters)."""

from __future__ import annotations

import datetime
import time
from pathlib import Path

import pytest
from sqlalchemy import text

from app.db.models import QAAuditEvent, RecruitmentEvent
from scripts.verify_metrics_sql import COMPARE_FIELDS, SLICE_CASES, SQL_FILE
from tests.conftest import make_auth_headers


@pytest.mark.asyncio
async def test_controlled_math_exact_all_7_core_metrics(app_env):
    """Verify exact arithmetic for all 7 core metrics including discrete nearest-rank P95."""
    client, settings, app = app_env
    headers = make_auth_headers(settings)

    # Insert 20 deterministic candidates with known latencies [100, 200, ..., 2000]
    # 20 inbound, 18 AI received, 14 completed, 10 booked, 8 interviewed, 4 handoff, 5 hired
    base_dt = datetime.datetime(2026, 12, 20, 10, 0, 0)
    rows = []
    for i in range(1, 21):
        cid = f"c_{i:02d}"
        sid = f"s_{i:02d}"
        common = dict(
            candidate_id=cid,
            channel="douyin",
            city="shanghai",
            station_id="st_sh_pudong_01",
            event_date="2026-12-20",
            event_hour="2026-12-20 10:00",
            occurred_at=base_dt,
            metadata_json="{}",
        )
        rows.append(RecruitmentEvent(event_id=f"e_in_{i}", event_type="lead.inbound", ai_handled=False, **common))
        if i <= 18:
            # Latencies: 100, 200, ..., 1800 -> mean=950.0, N=18 -> P95 rank=ceil(0.95*18)=18 -> 1800
            rows.append(
                RecruitmentEvent(
                    event_id=f"e_ai_{i}",
                    event_type="ai.session_started",
                    session_id=sid,
                    ai_handled=True,
                    first_response_ms=i * 100,
                    duration_sec=120,
                    **common,
                )
            )
        if i <= 14:
            rows.append(RecruitmentEvent(event_id=f"e_cmp_{i}", event_type="candidate.completed", session_id=sid, ai_handled=True, **common))
        if i <= 10:
            rows.append(RecruitmentEvent(event_id=f"e_bk_{i}", event_type="booking.created", session_id=sid, ai_handled=True, **common))
        if i <= 8:
            rows.append(RecruitmentEvent(event_id=f"e_iv_{i}", event_type="interview.done", session_id=sid, ai_handled=True, **common))
        if i <= 4:
            rows.append(RecruitmentEvent(event_id=f"e_ho_{i}", event_type="handoff.requested", session_id=sid, ai_handled=True, **common))
        if i <= 5:
            rows.append(RecruitmentEvent(event_id=f"e_hi_{i}", event_type="candidate.hired", session_id=sid, ai_handled=True, **common))

    async with app.state.session_factory() as session:
        session.add_all(rows)
        await session.commit()

    resp = await client.get("/api/v1/cockpit/kpis", headers=headers)
    assert resp.status_code == 200
    d = resp.json()
    assert d["inbound_leads"] == 20
    assert d["ai_received_leads"] == 18
    assert d["ai_reception_rate"] == round(18 / 20, 4)
    assert d["completed_leads"] == 14
    assert d["signup_completion_rate"] == round(14 / 20, 4)
    assert d["ai_first_response_ms_mean"] == 950.0
    assert d["ai_first_response_ms_p95"] == 1800.0
    assert d["booked_leads"] == 10
    assert d["interviewed_leads"] == 8
    assert d["booking_to_interview_rate"] == 0.8
    assert d["handoff_leads"] == 4
    assert d["handoff_rate"] == round(4 / 18, 4)
    assert d["hired_count"] == 5
    assert d["hire_conversion_rate"] == 0.25


@pytest.mark.asyncio
async def test_empty_slice_returns_zero_without_division_error(app_env):
    client, settings, _ = app_env
    headers = make_auth_headers(settings)
    resp = await client.get("/api/v1/cockpit/kpis", params={"date_from": "2099-01-01", "date_to": "2099-01-02"}, headers=headers)
    assert resp.status_code == 200
    d = resp.json()
    assert d["inbound_leads"] == 0
    assert d["ai_reception_rate"] == 0.0
    assert d["ai_first_response_ms_p95"] == 0.0
    assert d["booking_to_interview_rate"] == 0.0
    assert d["handoff_rate"] == 0.0
    assert d["hired_count"] == 0


@pytest.mark.asyncio
async def test_synthetic_generator_exceeds_12000_events_and_matches_sql_all_slices(seeded_12k_env):
    """AC #1: >=10,000 events generated; all 7 core metrics match raw SQL exactly across every slice."""
    client, settings, app, stats, _ = seeded_12k_env
    assert stats["recruitment_events"] >= 12000
    assert stats["qa_events"] >= 500
    assert stats["total_events"] >= 13000

    sql_text = SQL_FILE.read_text(encoding="utf-8")
    headers = make_auth_headers(settings)

    async with app.state.session_factory() as session:
        for label, filt in SLICE_CASES:
            sql_params = {
                "channel": filt.get("channel"),
                "city": filt.get("city"),
                "station_id": filt.get("station_id"),
                "date_from": filt.get("date_from"),
                "date_to": filt.get("date_to"),
            }
            sql_row = dict((await session.execute(text(sql_text), sql_params)).mappings().one())

            t0 = time.perf_counter()
            resp = await client.get("/api/v1/cockpit/kpis", params=filt, headers=headers)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            assert resp.status_code == 200, f"Slice {label} failed: {resp.text}"
            assert elapsed_ms < 500, f"KPI query too slow ({elapsed_ms:.1f}ms) on 12k+ dataset"

            api_data = resp.json()
            for field in COMPARE_FIELDS:
                assert abs(round(float(sql_row[field]), 4) - round(float(api_data[field]), 4)) < 1e-6, (
                    f"Mismatch in {label}.{field}: SQL={sql_row[field]} API={api_data[field]}"
                )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "filters",
    [
        {},
        {"channel": "douyin"},
        {"city": "shanghai"},
        {"station_id": "st_sh_pudong_01"},
        {"date_from": "2026-12-15", "date_to": "2026-12-20"},
        {"channel": "wechat_qr", "city": "beijing", "date_from": "2026-12-14", "date_to": "2026-12-24"},
        {"channel": "meituan_referral", "city": "shenzhen", "station_id": "st_sz_nanshan_01", "date_from": "2026-12-12", "date_to": "2026-12-25"},
    ],
)
async def test_all_five_cockpit_blocks_support_4d_filters(seeded_12k_env, filters):
    """AC #3: Funnel, channels, stations, concurrency curve, and QA summary all filter by channel/city/station/date."""
    client, settings, _, _, _ = seeded_12k_env
    headers = make_auth_headers(settings)

    # 1. Funnel
    r_funnel = await client.get("/api/v1/cockpit/funnel", params=filters, headers=headers)
    assert r_funnel.status_code == 200
    stages = r_funnel.json()["stages"]
    assert [s["stage_key"] for s in stages] == ["inbound", "completed", "booked", "interviewed", "hired"]
    # Funnel counts must be non-increasing
    counts = [s["count"] for s in stages]
    assert counts == sorted(counts, reverse=True)

    # 2. Channels
    r_ch = await client.get("/api/v1/cockpit/channels", params=filters, headers=headers)
    assert r_ch.status_code == 200
    ch_rows = r_ch.json()["rows"]
    if "channel" in filters:
        assert all(r["channel"] == filters["channel"] for r in ch_rows)

    # 3. Stations
    r_st = await client.get("/api/v1/cockpit/stations", params=filters, headers=headers)
    assert r_st.status_code == 200
    st_data = r_st.json()
    if "city" in filters:
        assert all(r["city"] == filters["city"] for r in st_data["rows"])
    if "station_id" in filters:
        assert len(st_data["rows"]) == 1 and st_data["rows"][0]["station_id"] == filters["station_id"]
    for row in st_data["rows"]:
        assert row["quota_gap"] == max(0, row["open_quota"] - row["hired_count"])

    # 4. Concurrency curve vs dynamic design capacity line
    r_conc = await client.get("/api/v1/cockpit/concurrency", params=filters, headers=headers)
    assert r_conc.status_code == 200
    conc = r_conc.json()
    assert conc["design_capacity"] > 0
    for pt in conc["points"]:
        assert pt["design_capacity"] == conc["design_capacity"]
        assert pt["over_capacity"] == (pt["peak_sessions"] > conc["design_capacity"])

    # 5. QA summary
    r_qa = await client.get("/api/v1/cockpit/qa-summary", params=filters, headers=headers)
    assert r_qa.status_code == 200
    qa = r_qa.json()
    assert qa["violation_count"] <= qa["sampled_count"]
    if qa["top_knowledge_gaps"]:
        misses = [g["miss_count"] for g in qa["top_knowledge_gaps"]]
        assert misses == sorted(misses, reverse=True)


@pytest.mark.asyncio
async def test_concurrency_hourly_and_daily_granularity_and_overview_benchmark(seeded_12k_env):
    client, settings, _, _, _ = seeded_12k_env
    headers = make_auth_headers(settings)

    r_hr = await client.get("/api/v1/cockpit/concurrency", params={"granularity": "hour", "city": "shanghai"}, headers=headers)
    assert r_hr.status_code == 200
    assert r_hr.json()["granularity"] == "hour"
    assert r_hr.json()["design_capacity"] == 33  # 18 + 15 for Shanghai's 2 stations

    r_day = await client.get("/api/v1/cockpit/concurrency", params={"granularity": "day"}, headers=headers)
    assert r_day.status_code == 200
    assert r_day.json()["granularity"] == "day"
    assert len(r_day.json()["points"]) == 14

    t0 = time.perf_counter()
    r_ov = await client.get("/api/v1/cockpit/overview", headers=headers)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert r_ov.status_code == 200
    assert elapsed_ms < 1000, f"Full overview exceeded 1s ({elapsed_ms:.1f}ms)"
    ov = r_ov.json()
    assert ov["kpis"]["total_events_scanned"] >= 12000
    assert len(ov["filter_options"]["channels"]) == 6
    assert len(ov["filter_options"]["cities"]) == 5
    assert len(ov["filter_options"]["stations"]) == 10
