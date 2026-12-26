"""Tests for AC #2: Strict Zero-PII Guardrail across all aggregation endpoints and middleware."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI

from app.middleware.zero_pii import (
    ZeroPIIResponseGuardMiddleware,
    assert_zero_pii_payload,
    scan_payload_for_pii,
)
from tests.conftest import make_auth_headers


@pytest.mark.parametrize(
    "leaky_payload",
    [
        {"phone": "13800138000"},
        {"nested": {"name_token": "tok_name_abc123"}},
        {"items": [{"phone_token": "tok_phone_xyz"}]},
        {"candidate_id": "cand_001"},
        {"summary": "联系手机号 13912345678 预约面试"},
        {"summary": "掩码手机号 138****8000 不得出现在汇总接口"},
        {"summary": "身份证号 31011519950618231X"},
        {"summary": "掩码姓名 王**"},
        {"summary": "令牌 tok_phone_99887766"},
        {"real_name": "张三"},
        {"birth_ym": "1998-05"},
        {"area_text": "张江镇高科中路"},
    ],
)
def test_zero_pii_scanner_catches_all_pii_keys_and_patterns(leaky_payload):
    violations = scan_payload_for_pii(leaky_payload)
    assert len(violations) > 0, f"Scanner failed to catch PII in {leaky_payload}"
    with pytest.raises(ValueError):
        assert_zero_pii_payload(leaky_payload)


def test_zero_pii_scanner_allows_clean_aggregated_payload():
    clean = {
        "inbound_leads": 3210,
        "station_id": "st_sh_pudong_01",
        "station_name": "上海浦东张江站",
        "channel_label": "抖音短视频",
        "top_knowledge_gaps": [{"rank": 1, "topic": "雨季补贴标准", "miss_count": 48}],
    }
    assert scan_payload_for_pii(clean) == []


@pytest.mark.asyncio
async def test_middleware_actively_blocks_simulated_pii_leak():
    """Verify ZeroPIIResponseGuardMiddleware returns 500 PII_LEAK_BLOCKED if any handler leaks PII."""
    dummy = FastAPI()
    dummy.add_middleware(ZeroPIIResponseGuardMiddleware)

    @dummy.get("/api/v1/cockpit/leaky")
    async def leaky():
        return {"inbound_leads": 10, "phone": "13812345678"}

    @dummy.get("/api/v1/cockpit/leaky-text")
    async def leaky_text():
        return {"note": "求职者王**（139****2211）已完成报名"}

    @dummy.get("/api/v1/cockpit/clean")
    async def clean():
        return {"inbound_leads": 10, "hired_count": 3}

    transport = httpx.ASGITransport(app=dummy)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r1 = await client.get("/api/v1/cockpit/leaky")
        assert r1.status_code == 500
        assert r1.json()["code"] == "PII_LEAK_BLOCKED"
        assert "13812345678" not in r1.text

        r2 = await client.get("/api/v1/cockpit/leaky-text")
        assert r2.status_code == 500
        assert r2.json()["code"] == "PII_LEAK_BLOCKED"
        assert "139****2211" not in r2.text

        r3 = await client.get("/api/v1/cockpit/clean")
        assert r3.status_code == 200
        assert r3.headers.get("X-Zero-PII-Verified") == "true"


@pytest.mark.asyncio
async def test_all_cockpit_endpoints_fuzz_zero_pii_under_every_parameter(seeded_12k_env):
    """AC #2 automated response scanner: fuzz every cockpit endpoint across 12+ filter slices."""
    client, settings, _, _, _ = seeded_12k_env
    headers = make_auth_headers(settings)

    endpoints = [
        "/api/v1/cockpit/overview",
        "/api/v1/cockpit/kpis",
        "/api/v1/cockpit/funnel",
        "/api/v1/cockpit/channels",
        "/api/v1/cockpit/stations",
        "/api/v1/cockpit/concurrency",
        "/api/v1/cockpit/qa-summary",
        "/api/v1/cockpit/filters",
    ]
    param_sets = [
        {},
        {"channel": "douyin"},
        {"city": "shanghai"},
        {"station_id": "st_sh_pudong_01"},
        {"date_from": "2026-12-25", "date_to": "2026-12-25"},
        {"channel": "kuaishou", "city": "chengdu", "station_id": "st_cd_jinjiang_02", "date_from": "2026-12-20", "date_to": "2026-12-20"},
        {"date_from": "2099-01-01", "date_to": "2099-01-02"},
    ]

    for ep in endpoints:
        for params in param_sets:
            q = params if ep != "/api/v1/cockpit/filters" else {}
            resp = await client.get(ep, params=q, headers=headers)
            assert resp.status_code == 200, f"{ep} {q} failed: {resp.text}"
            assert resp.headers.get("X-Zero-PII-Verified") == "true"
            violations = scan_payload_for_pii(resp.json())
            assert violations == [], f"PII leak detected on {ep} {q}: {violations}"
