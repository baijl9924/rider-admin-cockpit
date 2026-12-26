"""Configuration Center, Dual-Review Workflow, Diff, One-Click Rollback & Task 1 Sync (AC #4 & AC #5)."""

from __future__ import annotations

import datetime
import json
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ConfigRevision, StaffAccount, Station, utcnow
from app.schemas.contracts import (
    AccountsRolesPayload,
    CollectionFieldsPayload,
    ConfigDiffResponse,
    ConfigDomain,
    ConfigRevisionDTO,
    DialogFlowPayload,
    DiffChangeItem,
    PolicyKBPayload,
    StationsQuotasPayload,
    Task1CollectionFieldContract,
    Task1ConfigSyncPayload,
    Task1LLMGuardrails,
)
from app.security.auth import AppError, StaffPrincipal, StaffRole
from app.services.outbox_service import OutboxService

DOMAIN_VALIDATORS = {
    "collection_fields": CollectionFieldsPayload,
    "dialog_flow": DialogFlowPayload,
    "policy_kb": PolicyKBPayload,
    "stations_quotas": StationsQuotasPayload,
    "accounts_roles": AccountsRolesPayload,
}

DOMAIN_LIST_KEYS: dict[str, tuple[str, str]] = {
    "collection_fields": ("fields", "field_key"),
    "dialog_flow": ("nodes", "node_key"),
    "policy_kb": ("documents", "doc_id"),
    "stations_quotas": ("stations", "id"),
    "accounts_roles": ("accounts", "user_id"),
}


def _to_dto(rev: ConfigRevision) -> ConfigRevisionDTO:
    return ConfigRevisionDTO(
        id=rev.id,
        domain=rev.domain,  # type: ignore[arg-type]
        scope_key=rev.scope_key,
        version_number=rev.version_number,
        status=rev.status,  # type: ignore[arg-type]
        payload=json.loads(rev.payload_json),
        change_summary=rev.change_summary,
        author_id=rev.author_id,
        author_role=rev.author_role,
        reviewer_id=rev.reviewer_id,
        reviewer_role=rev.reviewer_role,
        review_comment=rev.review_comment,
        rollback_from_version=rev.rollback_from_version,
        created_at=rev.created_at,
        submitted_at=rev.submitted_at,
        reviewed_at=rev.reviewed_at,
        published_at=rev.published_at,
    )


def compute_structured_diff(
    domain: str,
    base_payload: dict[str, Any],
    target_payload: dict[str, Any],
) -> list[DiffChangeItem]:
    """Compute a human-readable, structured diff between two configuration snapshots."""
    changes: list[DiffChangeItem] = []

    list_info = DOMAIN_LIST_KEYS.get(domain)
    all_top_keys = sorted(set(base_payload.keys()) | set(target_payload.keys()))

    for top_key in all_top_keys:
        b_val = base_payload.get(top_key)
        t_val = target_payload.get(top_key)

        if list_info and top_key == list_info[0] and isinstance(b_val, list) and isinstance(t_val, list):
            id_field = list_info[1]
            b_map = {str(item.get(id_field)): item for item in b_val if isinstance(item, dict)}
            t_map = {str(item.get(id_field)): item for item in t_val if isinstance(item, dict)}
            for item_id in sorted(set(b_map.keys()) | set(t_map.keys())):
                if item_id not in b_map:
                    changes.append(
                        DiffChangeItem(
                            path=f"{top_key}[{item_id}]",
                            change_type="added",
                            before=None,
                            after=t_map[item_id],
                        )
                    )
                elif item_id not in t_map:
                    changes.append(
                        DiffChangeItem(
                            path=f"{top_key}[{item_id}]",
                            change_type="removed",
                            before=b_map[item_id],
                            after=None,
                        )
                    )
                else:
                    b_item = b_map[item_id]
                    t_item = t_map[item_id]
                    for attr in sorted(set(b_item.keys()) | set(t_item.keys())):
                        if b_item.get(attr) != t_item.get(attr):
                            changes.append(
                                DiffChangeItem(
                                    path=f"{top_key}[{item_id}].{attr}",
                                    change_type="modified",
                                    before=b_item.get(attr),
                                    after=t_item.get(attr),
                                )
                            )
        else:
            if top_key not in base_payload:
                changes.append(DiffChangeItem(path=top_key, change_type="added", before=None, after=t_val))
            elif top_key not in target_payload:
                changes.append(DiffChangeItem(path=top_key, change_type="removed", before=b_val, after=None))
            elif b_val != t_val:
                changes.append(DiffChangeItem(path=top_key, change_type="modified", before=b_val, after=t_val))

    return changes


class ConfigService:
    """Manages all 5 configuration domains with strict Dual-Review publishing and Task 1 sync."""

    def __init__(self, outbox_service: OutboxService) -> None:
        self.outbox_service = outbox_service

    def _validate_domain_payload(self, domain: ConfigDomain, payload: dict[str, Any]) -> dict[str, Any]:
        validator = DOMAIN_VALIDATORS.get(domain)
        if validator is None:
            raise AppError(400, "UNKNOWN_CONFIG_DOMAIN", f"Unsupported config domain: {domain}")
        try:
            validated = validator.model_validate(payload)
        except ValidationError as exc:
            raise AppError(422, "INVALID_CONFIG_PAYLOAD", f"Validation failed: {exc.errors()[0]['msg']}") from exc
        return validated.model_dump()

    async def _next_version_number(self, session: AsyncSession, domain: str, scope_key: str) -> int:
        max_ver = (
            await session.execute(
                select(func.max(ConfigRevision.version_number)).where(
                    ConfigRevision.domain == domain,
                    ConfigRevision.scope_key == scope_key,
                )
            )
        ).scalar_one_or_none()
        return int(max_ver or 0) + 1

    async def get_published(
        self,
        session: AsyncSession,
        domain: ConfigDomain,
        scope_key: str = "global",
    ) -> ConfigRevisionDTO:
        rev = (
            await session.execute(
                select(ConfigRevision)
                .where(
                    ConfigRevision.domain == domain,
                    ConfigRevision.scope_key == scope_key,
                    ConfigRevision.status == "published",
                )
                .order_by(ConfigRevision.version_number.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if rev is None:
            raise AppError(404, "CONFIG_NOT_FOUND", f"No published config for domain={domain}, scope={scope_key}.")
        return _to_dto(rev)

    async def list_revisions(
        self,
        session: AsyncSession,
        *,
        domain: ConfigDomain | None = None,
        scope_key: str | None = None,
        status: str | None = None,
    ) -> list[ConfigRevisionDTO]:
        stmt = select(ConfigRevision)
        if domain:
            stmt = stmt.where(ConfigRevision.domain == domain)
        if scope_key:
            stmt = stmt.where(ConfigRevision.scope_key == scope_key)
        if status:
            stmt = stmt.where(ConfigRevision.status == status)
        stmt = stmt.order_by(ConfigRevision.created_at.desc(), ConfigRevision.version_number.desc())
        revs = (await session.execute(stmt)).scalars().all()
        return [_to_dto(r) for r in revs]

    async def create_draft(
        self,
        session: AsyncSession,
        *,
        domain: ConfigDomain,
        scope_key: str,
        payload: dict[str, Any],
        change_summary: str,
        author: StaffPrincipal,
        submit_immediately: bool = False,
    ) -> ConfigRevisionDTO:
        clean_payload = self._validate_domain_payload(domain, payload)
        if domain == "policy_kb":
            scope_key = str(clean_payload["city"]).strip().lower()
        next_ver = await self._next_version_number(session, domain, scope_key)
        now = utcnow()
        rev = ConfigRevision(
            domain=domain,
            scope_key=scope_key,
            version_number=next_ver,
            status="pending_review" if submit_immediately else "draft",
            payload_json=json.dumps(clean_payload, ensure_ascii=False, sort_keys=True),
            change_summary=change_summary,
            author_id=author.user_id,
            author_role=author.role.value,
            created_at=now,
            submitted_at=now if submit_immediately else None,
        )
        session.add(rev)
        await session.flush()
        return _to_dto(rev)

    async def submit_for_review(
        self,
        session: AsyncSession,
        *,
        revision_id: str,
        actor: StaffPrincipal,
    ) -> ConfigRevisionDTO:
        rev = (await session.execute(select(ConfigRevision).where(ConfigRevision.id == revision_id))).scalar_one_or_none()
        if rev is None:
            raise AppError(404, "REVISION_NOT_FOUND", f"Config revision '{revision_id}' not found.")
        if rev.status != "draft":
            raise AppError(409, "INVALID_REVISION_STATE", f"Only 'draft' revisions can be submitted (current={rev.status}).")
        rev.status = "pending_review"
        rev.submitted_at = utcnow()
        await session.flush()
        return _to_dto(rev)

    async def _sync_live_tables_for_domain(
        self,
        session: AsyncSession,
        domain: str,
        payload: dict[str, Any],
    ) -> None:
        if domain == "stations_quotas":
            stations = payload.get("stations", [])
            for st_item in stations:
                existing = (
                    await session.execute(select(Station).where(Station.id == st_item["id"]))
                ).scalar_one_or_none()
                if existing is None:
                    session.add(Station(**st_item))
                else:
                    existing.name = st_item["name"]
                    existing.city = st_item["city"]
                    existing.lat = float(st_item["lat"])
                    existing.lng = float(st_item["lng"])
                    existing.open_quota = int(st_item["open_quota"])
                    existing.design_capacity = int(st_item.get("design_capacity", 15))
                    existing.active = bool(st_item.get("active", True))
                    existing.updated_at = utcnow()
            await session.flush()

        elif domain == "accounts_roles":
            accounts = payload.get("accounts", [])
            for acc in accounts:
                existing = (
                    await session.execute(select(StaffAccount).where(StaffAccount.user_id == acc["user_id"]))
                ).scalar_one_or_none()
                if existing is None:
                    session.add(
                        StaffAccount(
                            user_id=acc["user_id"],
                            display_name=acc["display_name"],
                            role=acc["role"],
                            cities_json=json.dumps(acc.get("cities", ["*"]), ensure_ascii=False),
                            stations_json=json.dumps(acc.get("stations", ["*"]), ensure_ascii=False),
                            active=bool(acc.get("active", True)),
                        )
                    )
                else:
                    existing.display_name = acc["display_name"]
                    existing.role = acc["role"]
                    existing.cities_json = json.dumps(acc.get("cities", ["*"]), ensure_ascii=False)
                    existing.stations_json = json.dumps(acc.get("stations", ["*"]), ensure_ascii=False)
                    existing.active = bool(acc.get("active", True))
                    existing.updated_at = utcnow()
            await session.flush()

    async def review_revision(
        self,
        session: AsyncSession,
        *,
        revision_id: str,
        reviewer: StaffPrincipal,
        decision: str,
        comment: str = "",
    ) -> ConfigRevisionDTO:
        if reviewer.role not in (StaffRole.ADMIN, StaffRole.OPS):
            raise AppError(403, "FORBIDDEN_ROLE", "Only 'admin' or 'ops' roles may review configuration revisions.")

        rev = (await session.execute(select(ConfigRevision).where(ConfigRevision.id == revision_id))).scalar_one_or_none()
        if rev is None:
            raise AppError(404, "REVISION_NOT_FOUND", f"Config revision '{revision_id}' not found.")

        if rev.status != "pending_review":
            raise AppError(
                409,
                "INVALID_REVISION_STATE",
                f"Revision must be in 'pending_review' state before review (current='{rev.status}').",
            )

        # MANDATORY AC #4: Strict Second-Person Separation of Duties!
        if reviewer.user_id == rev.author_id:
            raise AppError(
                403,
                "SELF_REVIEW_FORBIDDEN",
                f"Dual-review violation: author '{rev.author_id}' cannot review or publish their own configuration change.",
            )

        now = utcnow()
        rev.reviewer_id = reviewer.user_id
        rev.reviewer_role = reviewer.role.value
        rev.review_comment = comment
        rev.reviewed_at = now

        if decision == "reject":
            rev.status = "rejected"
            await session.flush()
            return _to_dto(rev)

        # Approve & Publish
        prior_published = (
            await session.execute(
                select(ConfigRevision).where(
                    ConfigRevision.domain == rev.domain,
                    ConfigRevision.scope_key == rev.scope_key,
                    ConfigRevision.status == "published",
                )
            )
        ).scalars().all()
        for prev in prior_published:
            prev.status = "superseded"

        rev.status = "published"
        rev.published_at = now
        await session.flush()

        payload_dict = json.loads(rev.payload_json)
        await self._sync_live_tables_for_domain(session, rev.domain, payload_dict)

        # Emit Contract v1 signed notification to Task 1
        task1_bundle = await self.build_task1_sync_payload(session)
        await self.outbox_service.enqueue(
            session,
            event_type="config.published",
            payload={
                "domain": rev.domain,
                "scope_key": rev.scope_key,
                "version_number": rev.version_number,
                "author_id": rev.author_id,
                "reviewer_id": reviewer.user_id,
                "published_at": now.isoformat() + "Z",
                "task1_sync_payload": task1_bundle.model_dump(),
            },
        )
        await self.outbox_service.dispatch_pending(session)
        return _to_dto(rev)

    async def diff_revisions(
        self,
        session: AsyncSession,
        *,
        domain: ConfigDomain,
        scope_key: str,
        base_version: int,
        target_version: int,
    ) -> ConfigDiffResponse:
        base_rev = (
            await session.execute(
                select(ConfigRevision).where(
                    ConfigRevision.domain == domain,
                    ConfigRevision.scope_key == scope_key,
                    ConfigRevision.version_number == base_version,
                )
            )
        ).scalar_one_or_none()
        target_rev = (
            await session.execute(
                select(ConfigRevision).where(
                    ConfigRevision.domain == domain,
                    ConfigRevision.scope_key == scope_key,
                    ConfigRevision.version_number == target_version,
                )
            )
        ).scalar_one_or_none()

        if base_rev is None or target_rev is None:
            raise AppError(
                404,
                "REVISION_NOT_FOUND",
                f"Cannot diff versions {base_version} -> {target_version} for {domain}/{scope_key}.",
            )

        changes = compute_structured_diff(
            domain,
            json.loads(base_rev.payload_json),
            json.loads(target_rev.payload_json),
        )
        return ConfigDiffResponse(
            domain=domain,
            scope_key=scope_key,
            base_version=base_version,
            target_version=target_version,
            added_count=sum(1 for c in changes if c.change_type == "added"),
            removed_count=sum(1 for c in changes if c.change_type == "removed"),
            modified_count=sum(1 for c in changes if c.change_type == "modified"),
            changes=changes,
        )

    async def rollback_to_version(
        self,
        session: AsyncSession,
        *,
        domain: ConfigDomain,
        scope_key: str,
        target_version: int,
        actor: StaffPrincipal,
        reason: str,
    ) -> ConfigRevisionDTO:
        if actor.role not in (StaffRole.ADMIN, StaffRole.OPS):
            raise AppError(403, "FORBIDDEN_ROLE", "Only 'admin' or 'ops' roles may trigger one-click rollback.")

        target_rev = (
            await session.execute(
                select(ConfigRevision).where(
                    ConfigRevision.domain == domain,
                    ConfigRevision.scope_key == scope_key,
                    ConfigRevision.version_number == target_version,
                )
            )
        ).scalar_one_or_none()
        if target_rev is None:
            raise AppError(
                404,
                "REVISION_NOT_FOUND",
                f"Target version v{target_version} not found for {domain}/{scope_key}.",
            )
        if target_rev.status not in ("published", "superseded"):
            raise AppError(
                409,
                "ROLLBACK_TARGET_UNREVIEWED",
                "One-click rollback is only permitted to a previously reviewed & published version.",
            )

        prior_published = (
            await session.execute(
                select(ConfigRevision).where(
                    ConfigRevision.domain == domain,
                    ConfigRevision.scope_key == scope_key,
                    ConfigRevision.status == "published",
                )
            )
        ).scalars().all()
        for prev in prior_published:
            prev.status = "superseded"

        next_ver = await self._next_version_number(session, domain, scope_key)
        now = utcnow()
        new_rev = ConfigRevision(
            domain=domain,
            scope_key=scope_key,
            version_number=next_ver,
            status="published",
            payload_json=target_rev.payload_json,
            change_summary=f"一键回滚至 v{target_version}：{reason}",
            author_id=target_rev.author_id,
            author_role=target_rev.author_role,
            reviewer_id=actor.user_id,
            reviewer_role=actor.role.value,
            review_comment=f"Rollback executed by {actor.user_id} to previously approved v{target_version}: {reason}",
            rollback_from_version=target_version,
            created_at=now,
            submitted_at=now,
            reviewed_at=now,
            published_at=now,
        )
        session.add(new_rev)
        await session.flush()

        payload_dict = json.loads(new_rev.payload_json)
        await self._sync_live_tables_for_domain(session, domain, payload_dict)

        task1_bundle = await self.build_task1_sync_payload(session)
        await self.outbox_service.enqueue(
            session,
            event_type="config.rolled_back",
            payload={
                "domain": domain,
                "scope_key": scope_key,
                "version_number": next_ver,
                "rolled_back_to_version": target_version,
                "actor_id": actor.user_id,
                "reason": reason,
                "published_at": now.isoformat() + "Z",
                "task1_sync_payload": task1_bundle.model_dump(),
            },
        )
        await self.outbox_service.dispatch_pending(session)
        return _to_dto(new_rev)

    async def build_task1_sync_payload(self, session: AsyncSession) -> Task1ConfigSyncPayload:
        """Build the authoritative Task 1 Contract Export JSON (AC #5).

        Every collection field with `llm_visible == False` is explicitly tagged with:
        - `llm_visible: false`
        - `send_to_llm: false`
        - `forbid_llm: true`
        - `llm_policy: "FORBID_LLM"`
        - included in `llm_guardrails.forbidden_llm_fields`
        """
        published = (
            await session.execute(
                select(ConfigRevision)
                .where(ConfigRevision.status == "published")
                .order_by(ConfigRevision.domain, ConfigRevision.scope_key, ConfigRevision.version_number.desc())
            )
        ).scalars().all()

        latest_by_key: dict[tuple[str, str], ConfigRevision] = {}
        for rev in published:
            k = (rev.domain, rev.scope_key)
            if k not in latest_by_key:
                latest_by_key[k] = rev

        bundle_versions: dict[str, Any] = {}
        policy_kb_versions: dict[str, int] = {}
        policy_kb_by_city: dict[str, list[dict[str, Any]]] = {}

        for (domain, scope), rev in latest_by_key.items():
            if domain == "policy_kb":
                policy_kb_versions[scope] = rev.version_number
                policy_kb_by_city[scope] = json.loads(rev.payload_json).get("documents", [])
            else:
                bundle_versions[domain] = rev.version_number
        bundle_versions["policy_kb"] = policy_kb_versions

        fields_rev = latest_by_key.get(("collection_fields", "global"))
        raw_fields = json.loads(fields_rev.payload_json).get("fields", []) if fields_rev else []

        exported_fields: list[Task1CollectionFieldContract] = []
        forbidden_llm_fields: list[str] = []
        allowed_llm_fields: list[str] = []
        vault_tokenized_fields: list[str] = []

        for f in sorted(raw_fields, key=lambda x: int(x.get("sort_order", 999))):
            llm_vis = bool(f.get("llm_visible", False))
            sens = str(f.get("sensitivity_level", "L1"))
            forbid = not llm_vis
            vault_tok = sens == "L3" or f["field_key"] in ("name", "phone")
            if forbid:
                forbidden_llm_fields.append(f["field_key"])
            else:
                allowed_llm_fields.append(f["field_key"])
            if vault_tok:
                vault_tokenized_fields.append(f["field_key"])

            exported_fields.append(
                Task1CollectionFieldContract(
                    field_key=f["field_key"],
                    label=f["label"],
                    required=bool(f.get("required", True)),
                    sensitivity_level=sens,  # type: ignore[arg-type]
                    llm_visible=llm_vis,
                    send_to_llm=llm_vis,
                    forbid_llm=forbid,
                    llm_policy="FORBID_LLM" if forbid else "ALLOW_LLM",
                    redaction_required=forbid or sens in ("L2", "L3"),
                    vault_tokenize=vault_tok,
                    retention_days=int(f.get("retention_days", 90)),
                    mask_rule=str(f.get("mask_rule", "none")),
                    sort_order=int(f.get("sort_order", 1)),
                    enabled=bool(f.get("enabled", True)),
                )
            )

        flow_rev = latest_by_key.get(("dialog_flow", "global"))
        dialog_flow = json.loads(flow_rev.payload_json) if flow_rev else {"nodes": []}

        st_rev = latest_by_key.get(("stations_quotas", "global"))
        stations = json.loads(st_rev.payload_json).get("stations", []) if st_rev else []

        return Task1ConfigSyncPayload(
            contract_version="v1",
            exported_at=datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
            bundle_versions=bundle_versions,
            collection_fields=exported_fields,
            llm_guardrails=Task1LLMGuardrails(
                mask_before_llm=True,
                forbidden_llm_fields=forbidden_llm_fields,
                allowed_llm_fields=allowed_llm_fields,
                vault_tokenized_fields=vault_tokenized_fields,
            ),
            dialog_flow=dialog_flow,
            policy_kb_by_city=policy_kb_by_city,
            stations=stations,
        )
