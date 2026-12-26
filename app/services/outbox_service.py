"""Transactional Outbox + HMAC-SHA256 Webhook Dispatcher & Contract v1 Event Ingest."""

from __future__ import annotations

import datetime
import json
import uuid
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    MockTask1Delivery,
    OutboxEvent,
    RecruitmentEvent,
    WebhookSubscription,
    utcnow,
)
from app.schemas.contracts import ContractEventIngestItem
from app.security.auth import compute_webhook_signature, verify_webhook_signature

CONTRACT_EVENTS = (
    "candidate.created",
    "candidate.updated",
    "candidate.completed",
    "booking.created",
    "booking.cancelled",
    "handoff.requested",
    "config.published",
    "config.rolled_back",
)


class OutboxService:
    """Enqueues HMAC-SHA256 signed Contract v1 events transactionally and dispatches them."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def enqueue(
        self,
        session: AsyncSession,
        *,
        event_type: str,
        payload: dict[str, Any],
    ) -> OutboxEvent:
        ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        envelope = {
            "contract_version": "v1",
            "event_type": event_type,
            "timestamp": ts,
            "data": payload,
        }
        body = json.dumps(envelope, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        sig = compute_webhook_signature(self.settings.webhook_signing_secret, ts, body.encode("utf-8"))
        ev = OutboxEvent(
            event_type=event_type,
            timestamp_iso=ts,
            payload_json=body,
            signature_hex=sig,
            status="pending",
        )
        session.add(ev)
        await session.flush()
        return ev

    async def dispatch_pending(
        self,
        session: AsyncSession,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, int]:
        pending = (
            await session.execute(
                select(OutboxEvent).where(OutboxEvent.status == "pending").order_by(OutboxEvent.created_at)
            )
        ).scalars().all()
        subs = (
            await session.execute(select(WebhookSubscription).where(WebhookSubscription.active.is_(True)))
        ).scalars().all()

        delivered = 0
        failed = 0
        skipped = 0

        for ev in pending:
            matching_subs = []
            for sub in subs:
                events = json.loads(sub.events_json)
                if "*" in events or ev.event_type in events:
                    matching_subs.append(sub)

            if not matching_subs:
                ev.status = "skipped"
                skipped += 1
                continue

            ev.attempts += 1
            all_ok = True
            last_err: str | None = None
            raw_body = ev.payload_json.encode("utf-8")

            for sub in matching_subs:
                secret = sub.secret_override or self.settings.webhook_signing_secret
                sig = compute_webhook_signature(secret, ev.timestamp_iso, raw_body)

                if sub.target_url.startswith("local://mock-task1"):
                    sig_ok = verify_webhook_signature(secret, ev.timestamp_iso, raw_body, f"sha256={sig}")
                    parsed = json.loads(ev.payload_json)
                    data = parsed.get("data", {})
                    sync_bundle = data.get("task1_sync_payload", {})
                    guardrails = sync_bundle.get("llm_guardrails", {})
                    forbidden_fields = guardrails.get("forbidden_llm_fields", [])

                    session.add(
                        MockTask1Delivery(
                            outbox_event_id=ev.id,
                            event_type=ev.event_type,
                            signature_valid=sig_ok,
                            config_domain=str(data.get("domain", "unknown")),
                            version_number=int(data.get("version_number", 0)),
                            forbidden_llm_fields_json=json.dumps(forbidden_fields, ensure_ascii=False),
                            payload_json=ev.payload_json,
                            received_at=utcnow(),
                        )
                    )
                    if not sig_ok:
                        all_ok = False
                        last_err = "Mock Task 1 signature verification failed"
                else:
                    headers = {
                        "Content-Type": "application/json",
                        "X-Webhook-Event": ev.event_type,
                        "X-Webhook-Timestamp": ev.timestamp_iso,
                        "X-Webhook-Signature": f"sha256={sig}",
                        "X-Contract-Version": "v1",
                    }
                    try:
                        if http_client is not None:
                            resp = await http_client.post(sub.target_url, content=raw_body, headers=headers)
                        else:
                            async with httpx.AsyncClient(timeout=5.0) as client:
                                resp = await client.post(sub.target_url, content=raw_body, headers=headers)
                        if resp.status_code >= 400:
                            all_ok = False
                            last_err = f"HTTP {resp.status_code} from {sub.target_url}"
                    except Exception as exc:
                        all_ok = False
                        last_err = str(exc)

            if all_ok:
                ev.status = "delivered"
                ev.delivered_at = utcnow()
                ev.last_error = None
                delivered += 1
            else:
                ev.status = "failed"
                ev.last_error = last_err
                failed += 1

        await session.flush()
        return {"delivered": delivered, "failed": failed, "skipped": skipped}

    async def ingest_event(
        self,
        session: AsyncSession,
        item: ContractEventIngestItem,
    ) -> RecruitmentEvent:
        """Ingest a Contract v1 recruitment event cleanly without storing any raw PII."""
        occ = item.occurred_at or utcnow()
        if occ.tzinfo is not None:
            occ = occ.astimezone(datetime.timezone.utc).replace(tzinfo=None)

        ev_id = item.event_id or f"evt_{uuid.uuid4().hex}"
        existing = (
            await session.execute(select(RecruitmentEvent).where(RecruitmentEvent.event_id == ev_id))
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        row = RecruitmentEvent(
            event_id=ev_id,
            candidate_id=item.candidate_id,
            session_id=item.session_id,
            event_type=item.event_type,
            channel=item.channel,
            city=item.city,
            station_id=item.station_id,
            ai_handled=item.ai_handled,
            first_response_ms=item.first_response_ms,
            duration_sec=item.duration_sec,
            event_date=occ.strftime("%Y-%m-%d"),
            event_hour=occ.strftime("%Y-%m-%d %H:00"),
            occurred_at=occ,
            metadata_json="{}",
        )
        session.add(row)
        await session.flush()
        return row
