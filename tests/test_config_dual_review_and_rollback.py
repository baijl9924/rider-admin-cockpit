"""Tests for AC #4: Configuration Center, Mandatory Dual-Review, Structured Diff & One-Click Rollback."""

from __future__ import annotations

import copy
import pytest

from tests.conftest import make_auth_headers


@pytest.mark.asyncio
async def test_dual_review_forbids_self_approval_and_publishes_on_second_person(app_env):
    """AC #4: Author cannot approve own change (403); second person approves -> publishes -> diff & rollback work."""
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")
    bob = make_auth_headers(settings, user_id="ops_bob", role="ops")

    # 1. Read published v1 collection_fields
    r_v1 = await client.get("/api/v1/config/collection_fields/published", headers=alice)
    assert r_v1.status_code == 200
    v1_payload = r_v1.json()["payload"]
    assert r_v1.json()["version_number"] == 1

    # 2. Alice modifies payload: change health_cert required=True and retention_days=60
    v2_payload = copy.deepcopy(v1_payload)
    for f in v2_payload["fields"]:
        if f["field_key"] == "health_cert":
            f["required"] = True
            f["retention_days"] = 60

    r_draft = await client.post(
        "/api/v1/config/collection_fields/drafts",
        json={
            "scope_key": "global",
            "payload": v2_payload,
            "change_summary": "健康证调整为必填并将保留期缩短至60天",
            "submit_immediately": False,
        },
        headers=alice,
    )
    assert r_draft.status_code == 201
    draft = r_draft.json()
    assert draft["status"] == "draft"
    assert draft["version_number"] == 2
    rev_id = draft["id"]

    # Attempting review while still draft -> 409
    r_premature = await client.post(
        f"/api/v1/config/revisions/{rev_id}/review",
        json={"decision": "approve", "comment": "premature"},
        headers=bob,
    )
    assert r_premature.status_code == 409

    # 3. Alice submits for review
    r_sub = await client.post(f"/api/v1/config/revisions/{rev_id}/submit", headers=alice)
    assert r_sub.status_code == 200
    assert r_sub.json()["status"] == "pending_review"

    # 4. Alice tries to self-approve -> MUST FAIL 403 SELF_REVIEW_FORBIDDEN!
    r_self = await client.post(
        f"/api/v1/config/revisions/{rev_id}/review",
        json={"decision": "approve", "comment": "trying self approval"},
        headers=alice,
    )
    assert r_self.status_code == 403
    assert r_self.json()["code"] == "SELF_REVIEW_FORBIDDEN"

    # Verify published version is STILL v1
    r_still_v1 = await client.get("/api/v1/config/collection_fields/published", headers=alice)
    assert r_still_v1.json()["version_number"] == 1

    # 5. Bob (second person) approves & publishes -> v2 becomes active
    r_ok = await client.post(
        f"/api/v1/config/revisions/{rev_id}/review",
        json={"decision": "approve", "comment": "双人复核通过"},
        headers=bob,
    )
    assert r_ok.status_code == 200
    pub_v2 = r_ok.json()
    assert pub_v2["status"] == "published"
    assert pub_v2["reviewer_id"] == "ops_bob"

    # 6. Structured Diff v1 -> v2
    r_diff = await client.get(
        "/api/v1/config/collection_fields/diff",
        params={"scope_key": "global", "base_version": 1, "target_version": 2},
        headers=alice,
    )
    assert r_diff.status_code == 200
    diff = r_diff.json()
    assert diff["modified_count"] == 2
    changed_paths = {c["path"] for c in diff["changes"]}
    assert "fields[health_cert].required" in changed_paths
    assert "fields[health_cert].retention_days" in changed_paths

    # 7. One-click rollback back to v1 -> produces v3 with v1 snapshot
    r_rb = await client.post(
        "/api/v1/config/collection_fields/rollback",
        json={"scope_key": "global", "target_version": 1, "reason": "健康证暂恢复选填"},
        headers=bob,
    )
    assert r_rb.status_code == 200
    rb = r_rb.json()
    assert rb["version_number"] == 3
    assert rb["status"] == "published"
    assert rb["rollback_from_version"] == 1

    # Verify active published snapshot matches v1 identically (0 diff between v1 and v3!)
    r_diff_rb = await client.get(
        "/api/v1/config/collection_fields/diff",
        params={"scope_key": "global", "base_version": 1, "target_version": 3},
        headers=alice,
    )
    assert r_diff_rb.status_code == 200
    assert r_diff_rb.json()["changes"] == []


@pytest.mark.asyncio
async def test_reject_workflow_and_forbid_rollback_to_unreviewed_draft(app_env):
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")
    bob = make_auth_headers(settings, user_id="ops_bob", role="ops")

    r_v1 = await client.get("/api/v1/config/dialog_flow/published", headers=alice)
    flow_v2 = copy.deepcopy(r_v1.json()["payload"])
    flow_v2["minor_age_threshold"] = 19

    r_draft = await client.post(
        "/api/v1/config/dialog_flow/drafts",
        json={
            "scope_key": "global",
            "payload": flow_v2,
            "change_summary": "尝试调整未成年人阈值至19岁",
            "submit_immediately": True,
        },
        headers=alice,
    )
    assert r_draft.status_code == 201
    rev = r_draft.json()

    # Bob rejects
    r_rej = await client.post(
        f"/api/v1/config/revisions/{rev['id']}/review",
        json={"decision": "reject", "comment": "法定成年标准应保持18岁"},
        headers=bob,
    )
    assert r_rej.status_code == 200
    assert r_rej.json()["status"] == "rejected"

    # Attempt to roll back to rejected v2 -> MUST FAIL 409 ROLLBACK_TARGET_UNREVIEWED
    r_rb = await client.post(
        "/api/v1/config/dialog_flow/rollback",
        json={"scope_key": "global", "target_version": 2, "reason": "invalid rollback"},
        headers=bob,
    )
    assert r_rb.status_code == 409
    assert r_rb.json()["code"] == "ROLLBACK_TARGET_UNREVIEWED"


@pytest.mark.asyncio
async def test_stations_quotas_publish_updates_live_cockpit_table(app_env):
    """Updating open_quota via dual-review immediately syncs live `stations` table in cockpit."""
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")
    bob = make_auth_headers(settings, user_id="ops_bob", role="ops")

    r_v1 = await client.get("/api/v1/config/stations_quotas/published", headers=alice)
    st_payload = copy.deepcopy(r_v1.json()["payload"])
    for st in st_payload["stations"]:
        if st["id"] == "st_sh_pudong_01":
            st["open_quota"] = 120
            st["design_capacity"] = 25

    r_draft = await client.post(
        "/api/v1/config/stations_quotas/drafts",
        json={"scope_key": "global", "payload": st_payload, "change_summary": "浦东张江站旺季扩容至120名额", "submit_immediately": True},
        headers=alice,
    )
    rev_id = r_draft.json()["id"]
    r_pub = await client.post(
        f"/api/v1/config/revisions/{rev_id}/review",
        json={"decision": "approve", "comment": "批准旺季扩容"},
        headers=bob,
    )
    assert r_pub.status_code == 200

    # Check cockpit stations endpoint reflects open_quota=120
    r_cockpit = await client.get("/api/v1/cockpit/stations", params={"station_id": "st_sh_pudong_01"}, headers=alice)
    assert r_cockpit.status_code == 200
    row = r_cockpit.json()["rows"][0]
    assert row["open_quota"] == 120
    assert row["design_capacity"] == 25


@pytest.mark.asyncio
async def test_policy_kb_city_upload_dual_review_and_rollback(app_env):
    """Policy KB supports city-scoped Markdown upload -> dual review -> publish -> rollback."""
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")
    bob = make_auth_headers(settings, user_id="ops_bob", role="ops")

    md_content = "# 上海 2026 冬季雨雪补贴政策\n\n雨雪预警期间每单额外补贴 2.5 元。\n".encode("utf-8")
    r_up = await client.post(
        "/api/v1/config/policy-kb/upload",
        data={
            "city": "shanghai",
            "kb_version": "2026.12.1",
            "title": "上海冬季雨雪补贴细则",
            "category": "compensation",
            "source_citation": "《上海配送运营部 2026 冬季公告》第 1.1 条",
            "effective_date": "2026-12-26",
            "change_summary": "补充上海冬季雨雪补贴政策",
            "submit_immediately": "true",
        },
        files={"file": ("shanghai_winter.md", md_content, "text/markdown")},
        headers=alice,
    )
    assert r_up.status_code == 201
    rev = r_up.json()
    assert rev["domain"] == "policy_kb"
    assert rev["scope_key"] == "shanghai"
    assert rev["version_number"] == 2

    # Bob publishes
    r_pub = await client.post(
        f"/api/v1/config/revisions/{rev['id']}/review",
        json={"decision": "approve", "comment": "核对政策出处无误，发布"},
        headers=bob,
    )
    assert r_pub.status_code == 200
    assert len(r_pub.json()["payload"]["documents"]) == 3

    # Roll back Shanghai KB to v1
    r_rb = await client.post(
        "/api/v1/config/policy_kb/rollback",
        json={"scope_key": "shanghai", "target_version": 1, "reason": "回滚至 v2026.10.1 基线"},
        headers=bob,
    )
    assert r_rb.status_code == 200
    assert len(r_rb.json()["payload"]["documents"]) == 2


@pytest.mark.asyncio
async def test_accounts_roles_config_and_non_admin_forbidden(app_env):
    client, settings, _ = app_env
    alice = make_auth_headers(settings, user_id="admin_alice", role="admin")
    bob = make_auth_headers(settings, user_id="ops_bob", role="ops")
    recruiter = make_auth_headers(settings, user_id="recruiter_lin", role="recruiter", cities=["shanghai"], stations=["st_sh_pudong_01"])
    auditor = make_auth_headers(settings, user_id="auditor_chen", role="auditor")

    r_v1 = await client.get("/api/v1/config/accounts_roles/published", headers=alice)
    acc_payload = copy.deepcopy(r_v1.json()["payload"])
    acc_payload["accounts"].append(
        {
            "user_id": "ops_hangzhou",
            "display_name": "韩梅（杭州运营）",
            "role": "ops",
            "cities": ["hangzhou"],
            "stations": ["*"],
            "active": True,
        }
    )

    # Recruiter & Auditor forbidden from creating drafts
    for forbidden_hdr in (recruiter, auditor):
        r_forb = await client.post(
            "/api/v1/config/accounts_roles/drafts",
            json={"scope_key": "global", "payload": acc_payload, "change_summary": "unauthorized"},
            headers=forbidden_hdr,
        )
        assert r_forb.status_code == 403
        assert r_forb.json()["code"] == "FORBIDDEN_ROLE"

    # Alice drafts & Bob publishes -> new account can immediately log in
    r_d = await client.post(
        "/api/v1/config/accounts_roles/drafts",
        json={"scope_key": "global", "payload": acc_payload, "change_summary": "新增杭州运营账号", "submit_immediately": True},
        headers=alice,
    )
    r_p = await client.post(
        f"/api/v1/config/revisions/{r_d.json()['id']}/review",
        json={"decision": "approve", "comment": "审批新增账号"},
        headers=bob,
    )
    assert r_p.status_code == 200

    r_login = await client.post("/api/v1/auth/staff/token", json={"user_id": "ops_hangzhou"})
    assert r_login.status_code == 200
    assert r_login.json()["role"] == "ops"
    assert r_login.json()["cities"] == ["hangzhou"]
