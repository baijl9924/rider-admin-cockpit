"""Contract tests for AC #5 (llm_visible=False -> FORBID_LLM in Task 1 JSON) & Signed Webhooks."""

from __future__ import annotations

import copy
import datetime
import json
import pytest

from app.security.auth import compute_webhook_signature, verify_webhook_signature
from tests.conftest import make_auth_headers


@pytest.mark.asyncio
async def test_task1_export_marks_non_llm_visible_fields_as_forbid_llm_by_default(app_env):
    """AC #5 baseline contract test."""
    client, settings, _ = app_env
    alice = make_auth_headers(settings)

    resp = await client.get("/api/v1/config/export/task1", headers=alice)
    assert resp.status_code == 200
    bundle = resp.json()
    assert bundle["contract_version"] == "v1"
    assert bundle["llm_guardrails"]["mask_before_llm"] is True

    by_key = {f["field_key"]: f for f in bundle["collection_fields"]}
    for forbidden_key in ("name", "phone", "birth_ym"):
        f = by_key[forbidden_key]
        assert f["llm_visible"] is False
        assert f["send_to_llm"] is False
        assert f["forbid_llm"] is True
        assert f["llm_policy"] == "FORBID_LLM"
        assert f["redaction_required"] is True
        assert forbidden_key in bundle["llm_guardrails"]["forbidden_llm_fields"]
        assert forbidden_key not in bundle["llm_guardrails"]["allowed_llm_fields"]

    for allowed_key in ("area_text", "job_type", "has_ebike", "start_text"):
        f = by_key[allowed_key]
        assert f["llm_visible"] is True
        assert f["send_to_llm"] is True
        assert f["forbid_llm"] is False
        assert f["llm_policy"] == "ALLOW_LLM"
        assert allowed_key in bundle["llm_guardrails"]["allowed_llm_fields"]

    # Also confirm dialog_flow carries end_minor branch for Task 1
    assert bundle["dialog_flow"]["minor_age_threshold"] == 18
    assert any(n["trigger_action"] == "end_minor" for n in bundle["dialog_flow"]["nodes"])


@pytest.mark.asyncio
async def test_toggling_llm_visible_false_updates_task1_export_and_signed_webhook_payload(app_env):
    """AC #5 dynamic contract test: toggling llm_visible=False propagates to Task 1 JSON & signed webhook."""
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")
    bob = make_auth_headers(settings, user_id="ops_bob", role="ops")

    # Toggle `area_text` and `health_cert` to llm_visible=False
    r_v1 = await client.get("/api/v1/config/collection_fields/published", headers=alice)
    payload = copy.deepcopy(r_v1.json()["payload"])
    for f in payload["fields"]:
        if f["field_key"] in ("area_text", "health_cert"):
            f["llm_visible"] = False

    r_draft = await client.post(
        "/api/v1/config/collection_fields/drafts",
        json={
            "scope_key": "global",
            "payload": payload,
            "change_summary": "将 area_text 和 health_cert 设为大模型不可见（禁止送模型）",
            "submit_immediately": True,
        },
        headers=alice,
    )
    rev_id = r_draft.json()["id"]
    r_pub = await client.post(
        f"/api/v1/config/revisions/{rev_id}/review",
        json={"decision": "approve", "comment": "同意收紧大模型可见字段"},
        headers=bob,
    )
    assert r_pub.status_code == 200

    # 1. Inspect GET /api/v1/config/export/task1
    r_t1 = await client.get("/api/v1/config/export/task1", headers=alice)
    assert r_t1.status_code == 200
    bundle = r_t1.json()
    by_key = {f["field_key"]: f for f in bundle["collection_fields"]}
    for key in ("area_text", "health_cert"):
        assert by_key[key]["llm_visible"] is False
        assert by_key[key]["send_to_llm"] is False
        assert by_key[key]["forbid_llm"] is True
        assert by_key[key]["llm_policy"] == "FORBID_LLM"
        assert key in bundle["llm_guardrails"]["forbidden_llm_fields"]
        assert key not in bundle["llm_guardrails"]["allowed_llm_fields"]

    # 2. Inspect Outbox HMAC-SHA256 signature & Mock Task 1 delivery receipt
    r_outbox = await client.get("/api/v1/webhooks/outbox", headers=alice)
    assert r_outbox.status_code == 200
    events = r_outbox.json()
    assert len(events) >= 1
    ev = events[0]
    assert ev["event_type"] == "config.published"
    assert ev["status"] == "delivered"

    # Re-verify HMAC-SHA256 signature independently
    canonical = json.dumps(ev["payload"], sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    assert verify_webhook_signature(
        settings.webhook_signing_secret,
        ev["timestamp_iso"],
        canonical,
        f"sha256={ev['signature_hex']}",
    )

    r_deliv = await client.get("/api/v1/webhooks/mock-task1/deliveries", headers=alice)
    assert r_deliv.status_code == 200
    deliveries = r_deliv.json()
    assert len(deliveries) >= 1
    latest = deliveries[0]
    assert latest["signature_valid"] is True
    assert latest["config_domain"] == "collection_fields"
    assert latest["version_number"] == 2
    assert "area_text" in latest["forbidden_llm_fields"]
    assert "health_cert" in latest["forbidden_llm_fields"]


@pytest.mark.asyncio
async def test_contract_v1_webhook_event_ingestion_and_hmac_verification(app_env):
    """Verify HMAC-SHA256 signed Contract v1 event ingestion from Task 3 / Task 1."""
    client, settings, _ = app_env
    alice = make_auth_headers(settings)

    events_payload = {
        "events": [
            {
                "event_id": "evt_contract_001",
                "event_type": "lead.inbound",
                "candidate_id": "cand_contract_01",
                "channel": "wechat_qr",
                "city": "hangzhou",
                "station_id": "st_hz_xihu_01",
                "ai_handled": False,
                "occurred_at": "2026-12-26T08:00:00Z",
            },
            {
                "event_id": "evt_contract_002",
                "event_type": "ai.session_started",
                "candidate_id": "cand_contract_01",
                "session_id": "sess_contract_01",
                "channel": "wechat_qr",
                "city": "hangzhou",
                "station_id": "st_hz_xihu_01",
                "ai_handled": True,
                "first_response_ms": 640,
                "occurred_at": "2026-12-26T08:00:02Z",
            },
        ]
    }
    raw = json.dumps(events_payload).encode("utf-8")
    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    sig = compute_webhook_signature(settings.webhook_signing_secret, ts, raw)

    # Missing signature -> 401
    r_no_sig = await client.post("/api/v1/webhooks/ingest", content=raw, headers={"Content-Type": "application/json"})
    assert r_no_sig.status_code == 401
    assert r_no_sig.json()["code"] == "MISSING_WEBHOOK_SIGNATURE"

    # Bad signature -> 401
    r_bad_sig = await client.post(
        "/api/v1/webhooks/ingest",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Webhook-Timestamp": ts,
            "X-Webhook-Signature": "sha256=deadbeef",
        },
    )
    assert r_bad_sig.status_code == 401
    assert r_bad_sig.json()["code"] == "INVALID_WEBHOOK_SIGNATURE"

    # Valid signature -> 202 and reflected in KPIs
    r_ok = await client.post(
        "/api/v1/webhooks/ingest",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Webhook-Timestamp": ts,
            "X-Webhook-Signature": f"sha256={sig}",
        },
    )
    assert r_ok.status_code == 202
    assert r_ok.json()["ingested"] == 2

    # Idempotent replay does not double count
    r_replay = await client.post(
        "/api/v1/webhooks/ingest",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Webhook-Timestamp": ts,
            "X-Webhook-Signature": f"sha256={sig}",
        },
    )
    assert r_replay.status_code == 202

    r_kpi = await client.get("/api/v1/cockpit/kpis", params={"city": "hangzhou"}, headers=alice)
    assert r_kpi.status_code == 200
    assert r_kpi.json()["inbound_leads"] == 1
    assert r_kpi.json()["ai_first_response_ms_mean"] == 640.0
