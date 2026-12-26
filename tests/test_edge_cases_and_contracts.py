"""Additional contract, diff, auth, export report-type, and webhook edge-case tests."""

from __future__ import annotations

import copy
import io
import json

import openpyxl
import pytest

from tests.conftest import make_auth_headers


@pytest.mark.asyncio
async def test_auth_demo_accounts_token_and_me_flow(app_env):
    client, _, _ = app_env

    r_list = await client.get("/api/v1/auth/demo-accounts")
    assert r_list.status_code == 200
    uids = {a["user_id"] for a in r_list.json()}
    assert {"admin_alice", "ops_bob", "ops_shanghai", "manager_pudong", "auditor_chen", "recruiter_lin"}.issubset(uids)

    r_tok = await client.post("/api/v1/auth/staff/token", json={"user_id": "ops_bob"})
    assert r_tok.status_code == 200
    tok = r_tok.json()["access_token"]

    r_me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert r_me.status_code == 200
    assert r_me.json()["user_id"] == "ops_bob"
    assert r_me.json()["role"] == "ops"

    r_unknown = await client.post("/api/v1/auth/staff/token", json={"user_id": "nonexistent_user"})
    assert r_unknown.status_code == 404
    assert r_unknown.json()["code"] == "ACCOUNT_NOT_FOUND"


@pytest.mark.asyncio
async def test_diff_added_removed_modified_and_revision_filtering(app_env):
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")
    bob = make_auth_headers(settings, user_id="ops_bob", role="ops")

    r_v1 = await client.get("/api/v1/config/collection_fields/published", headers=alice)
    p = copy.deepcopy(r_v1.json()["payload"])
    # Remove one optional field, add a new field, modify one field
    p["fields"] = [f for f in p["fields"] if f["field_key"] != "experience_text"]
    p["fields"].append(
        {
            "field_key": "emergency_contact",
            "label": "紧急联系人电话",
            "required": False,
            "sensitivity_level": "L3",
            "llm_visible": False,
            "retention_days": 30,
            "mask_rule": "phone_mask",
            "sort_order": 10,
            "enabled": True,
        }
    )
    for f in p["fields"]:
        if f["field_key"] == "start_text":
            f["required"] = False

    r_d = await client.post(
        "/api/v1/config/collection_fields/drafts",
        json={"scope_key": "global", "payload": p, "change_summary": "新增紧急联系人(L3禁送模型)并移除经验字段", "submit_immediately": True},
        headers=alice,
    )
    assert r_d.status_code == 201

    # Filter pending_review queue
    r_q = await client.get("/api/v1/config/revisions", params={"status": "pending_review"}, headers=bob)
    assert r_q.status_code == 200
    assert any(r["id"] == r_d.json()["id"] for r in r_q.json())

    # Diff v1 -> v2 captures added, removed, modified
    r_diff = await client.get(
        "/api/v1/config/collection_fields/diff",
        params={"scope_key": "global", "base_version": 1, "target_version": 2},
        headers=bob,
    )
    assert r_diff.status_code == 200
    diff = r_diff.json()
    assert diff["added_count"] == 1
    assert diff["removed_count"] == 1
    assert diff["modified_count"] == 1

    # Approve and verify new L3 field is tagged FORBID_LLM in Task 1 export
    r_pub = await client.post(
        f"/api/v1/config/revisions/{r_d.json()['id']}/review",
        json={"decision": "approve", "comment": "核对通过"},
        headers=bob,
    )
    assert r_pub.status_code == 200
    r_t1 = await client.get("/api/v1/config/export/task1", headers=alice)
    assert "emergency_contact" in r_t1.json()["llm_guardrails"]["forbidden_llm_fields"]


@pytest.mark.asyncio
async def test_dialog_flow_reorder_and_end_minor_propagates_to_task1(app_env):
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")
    bob = make_auth_headers(settings, user_id="ops_bob", role="ops")

    r_v1 = await client.get("/api/v1/config/dialog_flow/published", headers=alice)
    flow = copy.deepcopy(r_v1.json()["payload"])
    for n in flow["nodes"]:
        if n["node_key"] == "policy_qa_rag":
            n["sort_order"] = 3
        elif n["node_key"] == "core_7_fields_collect":
            n["sort_order"] = 4

    r_d = await client.post(
        "/api/v1/config/dialog_flow/drafts",
        json={"scope_key": "global", "payload": flow, "change_summary": "将政策答疑前置至第3节点", "submit_immediately": True},
        headers=alice,
    )
    r_p = await client.post(
        f"/api/v1/config/revisions/{r_d.json()['id']}/review",
        json={"decision": "approve", "comment": "确认顺序调整"},
        headers=bob,
    )
    assert r_p.status_code == 200

    r_t1 = await client.get("/api/v1/config/export/task1", headers=alice)
    nodes = {n["node_key"]: n for n in r_t1.json()["dialog_flow"]["nodes"]}
    assert nodes["policy_qa_rag"]["sort_order"] == 3
    assert nodes["age_compliance_check"]["trigger_action"] == "end_minor"


@pytest.mark.asyncio
async def test_policy_kb_json_upload_and_bad_file_rejection(app_env):
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")

    bad_json = b"{not valid json"
    r_bad = await client.post(
        "/api/v1/config/policy-kb/upload",
        data={
            "city": "beijing",
            "kb_version": "2026.12.2",
            "title": "bad",
            "source_citation": "bad",
        },
        files={"file": ("broken.json", bad_json, "application/json")},
        headers=alice,
    )
    assert r_bad.status_code == 400
    assert r_bad.json()["code"] == "INVALID_JSON_FILE"

    good_json = json.dumps(
        {
            "documents": [
                {
                    "doc_id": "kb_bj_winter_v2",
                    "city": "beijing",
                    "kb_version": "2026.12.2",
                    "title": "北京冬季补贴新规",
                    "category": "compensation",
                    "effective_date": "2026-12-26",
                    "source_citation": "《北京配送中心冬季政策 v2026.12.2》第 2 条",
                    "content_markdown": "寒潮蓝色及以上预警自动触发每单 2 元防寒补贴。",
                    "active": True,
                }
            ]
        }
    ).encode("utf-8")
    r_ok = await client.post(
        "/api/v1/config/policy-kb/upload",
        data={
            "city": "beijing",
            "kb_version": "2026.12.2",
            "title": "北京冬季补贴新规",
            "source_citation": "《北京配送中心冬季政策 v2026.12.2》第 2 条",
            "submit_immediately": "true",
        },
        files={"file": ("bj_winter.json", good_json, "application/json")},
        headers=alice,
    )
    assert r_ok.status_code == 201
    assert r_ok.json()["scope_key"] == "beijing"


@pytest.mark.asyncio
@pytest.mark.parametrize("report_type", ["kpis", "channels", "stations", "concurrency", "qa_summary"])
@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
async def test_all_individual_export_report_types_watermarked(seeded_12k_env, report_type, fmt):
    client, settings, _, _, _ = seeded_12k_env
    headers = make_auth_headers(settings, user_id="auditor_chen", role="auditor")

    resp = await client.post(
        "/api/v1/exports/generate",
        json={"format": fmt, "report_type": report_type},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.headers.get("X-Export-Audit-Id")
    if fmt == "csv":
        assert "WATERMARK" in resp.content.decode("utf-8-sig").splitlines()[0]
    else:
        wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        assert "Watermark_Audit" in wb.sheetnames
        assert "WATERMARK" in str(wb.active["A1"].value)


@pytest.mark.asyncio
async def test_webhook_subscription_management(app_env):
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")

    r_list = await client.get("/api/v1/webhooks/subscriptions", headers=alice)
    assert r_list.status_code == 200
    assert any("mock-task1" in s["target_url"] for s in r_list.json())

    r_add = await client.post(
        "/api/v1/webhooks/subscriptions",
        json={
            "name": "External Audit Sink (Mock)",
            "target_url": "local://mock-task1/audit-mirror",
            "events": ["config.published"],
        },
        headers=alice,
    )
    assert r_add.status_code == 201
    r_disp = await client.post("/api/v1/webhooks/dispatch", headers=alice)
    assert r_disp.status_code == 200
    assert set(r_disp.json().keys()) == {"delivered", "failed", "skipped"}
