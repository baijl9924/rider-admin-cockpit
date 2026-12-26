"""Tests for Contract v1 Auth, RBAC Scopes, Unified Error Envelope `{code, message}`, and OpenAPI 3.1."""

from __future__ import annotations

import datetime
import jwt
import pytest

from tests.conftest import make_auth_headers


@pytest.mark.asyncio
async def test_auth_missing_invalid_expired_and_bad_alg_tokens_return_contract_error(app_env):
    client, settings, _ = app_env

    # Missing token
    r_no = await client.get("/api/v1/cockpit/kpis")
    assert r_no.status_code == 401
    assert set(r_no.json().keys()) == {"code", "message"}
    assert r_no.json()["code"] == "UNAUTHORIZED"

    # Malformed token
    r_bad = await client.get("/api/v1/cockpit/kpis", headers={"Authorization": "Bearer not.a.jwt"})
    assert r_bad.status_code == 401
    assert r_bad.json()["code"] == "INVALID_TOKEN"

    # Expired token
    exp_tok = jwt.encode(
        {
            "sub": "admin_alice",
            "token_type": "staff",
            "role": "admin",
            "cities": ["*"],
            "stations": ["*"],
            "exp": int((datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)).timestamp()),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    r_exp = await client.get("/api/v1/cockpit/kpis", headers={"Authorization": f"Bearer {exp_tok}"})
    assert r_exp.status_code == 401
    assert r_exp.json()["code"] == "TOKEN_EXPIRED"

    # Wrong algorithm (HS384 rejected when HS256 configured)
    wrong_alg = jwt.encode(
        {"sub": "admin_alice", "token_type": "staff", "role": "admin"},
        settings.jwt_secret + "-extra-padding-for-hs384-rfc7518-min-length",
        algorithm="HS384",
    )
    r_alg = await client.get("/api/v1/cockpit/kpis", headers={"Authorization": f"Bearer {wrong_alg}"})
    assert r_alg.status_code == 401
    assert r_alg.json()["code"] == "INVALID_TOKEN_ALG"


@pytest.mark.asyncio
async def test_rbac_city_and_station_scope_enforcement(seeded_12k_env):
    client, settings, _, _, _ = seeded_12k_env

    ops_sh = make_auth_headers(settings, user_id="ops_shanghai", role="ops", cities=["shanghai"], stations=["*"])
    mgr_pd = make_auth_headers(
        settings,
        user_id="manager_pudong",
        role="station_manager",
        cities=["shanghai"],
        stations=["st_sh_pudong_01"],
    )

    # ops_shanghai allowed on Shanghai, blocked on Beijing
    r_ok = await client.get("/api/v1/cockpit/kpis", params={"city": "shanghai"}, headers=ops_sh)
    assert r_ok.status_code == 200
    assert r_ok.json()["inbound_leads"] > 0

    r_denied = await client.get("/api/v1/cockpit/kpis", params={"city": "beijing"}, headers=ops_sh)
    assert r_denied.status_code == 403
    assert r_denied.json()["code"] == "SCOPE_DENIED"

    # Unfiltered query for manager_pudong automatically restricts to st_sh_pudong_01 only
    r_scoped = await client.get("/api/v1/cockpit/stations", headers=mgr_pd)
    assert r_scoped.status_code == 200
    rows = r_scoped.json()["rows"]
    assert len(rows) == 1
    assert rows[0]["station_id"] == "st_sh_pudong_01"

    # Cross-station access blocked
    r_st_denied = await client.get("/api/v1/cockpit/kpis", params={"station_id": "st_sh_xuhui_02"}, headers=mgr_pd)
    assert r_st_denied.status_code == 403
    assert r_st_denied.json()["code"] == "SCOPE_DENIED"


@pytest.mark.asyncio
async def test_unified_validation_error_format_and_openapi_contract(app_env):
    client, settings, _ = app_env
    headers = make_auth_headers(settings)

    # Bad date format returns unified {code, message}
    r_val = await client.get("/api/v1/cockpit/kpis", params={"date_from": "2026/12/01"}, headers=headers)
    assert r_val.status_code == 422
    body = r_val.json()
    assert set(body.keys()) == {"code", "message"}
    assert body["code"] == "VALIDATION_ERROR"

    # Healthcheck works
    r_hz = await client.get("/healthz")
    assert r_hz.status_code == 200
    assert r_hz.json()["status"] == "ok"

    # OpenAPI 3.1 schema exposed with /api/v1 routes
    r_oa = await client.get("/openapi.json")
    assert r_oa.status_code == 200
    spec = r_oa.json()
    assert spec["openapi"].startswith("3.1")
    assert "/api/v1/cockpit/overview" in spec["paths"]
    assert "/api/v1/cockpit/kpis" in spec["paths"]
    assert "/api/v1/config/export/task1" in spec["paths"]
    assert "/api/v1/exports/generate" in spec["paths"]
