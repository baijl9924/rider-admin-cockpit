"""Contract v1 Transactional Outbox, Signed Webhooks, Mock Task 1 Receiver & Event Ingestion API."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.db.models import MockTask1Delivery, OutboxEvent, WebhookSubscription
from app.schemas.contracts import (
    ContractEventIngestItem,
    MockTask1DeliveryDTO,
    OutboxEventDTO,
    WebhookSubscriptionCreate,
    WebhookSubscriptionDTO,
)
from app.security.auth import (
    AppError,
    StaffPrincipal,
    StaffRole,
    require_staff,
    require_staff_roles,
    verify_webhook_signature,
)

router = APIRouter(prefix="/webhooks", tags=["Outbox, Signed Webhooks & Contract v1 Event Ingest"])


@router.post("/subscriptions", response_model=WebhookSubscriptionDTO, status_code=201)
async def create_webhook_subscription(
    body: WebhookSubscriptionCreate,
    _principal: StaffPrincipal = Depends(require_staff_roles(StaffRole.ADMIN, StaffRole.OPS)),
    session: AsyncSession = Depends(get_db),
) -> WebhookSubscriptionDTO:
    sub = WebhookSubscription(
        name=body.name,
        target_url=body.target_url,
        events_json=json.dumps(body.events, ensure_ascii=False),
        secret_override=body.secret_override,
        active=True,
    )
    session.add(sub)
    await session.commit()
    return WebhookSubscriptionDTO(
        id=sub.id,
        name=sub.name,
        target_url=sub.target_url,
        events=body.events,
        active=sub.active,
        created_at=sub.created_at,
    )


@router.get("/subscriptions", response_model=list[WebhookSubscriptionDTO])
async def list_webhook_subscriptions(
    _principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> list[WebhookSubscriptionDTO]:
    subs = (
        await session.execute(select(WebhookSubscription).order_by(WebhookSubscription.created_at.desc()))
    ).scalars().all()
    return [
        WebhookSubscriptionDTO(
            id=s.id,
            name=s.name,
            target_url=s.target_url,
            events=json.loads(s.events_json),
            active=s.active,
            created_at=s.created_at,
        )
        for s in subs
    ]


@router.get("/outbox", response_model=list[OutboxEventDTO])
async def list_outbox_events(
    limit: int = Query(default=50, ge=1, le=200),
    _principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> list[OutboxEventDTO]:
    events = (
        await session.execute(select(OutboxEvent).order_by(OutboxEvent.created_at.desc()).limit(limit))
    ).scalars().all()
    return [
        OutboxEventDTO(
            id=e.id,
            event_type=e.event_type,
            timestamp_iso=e.timestamp_iso,
            signature_hex=e.signature_hex,
            status=e.status,
            attempts=e.attempts,
            last_error=e.last_error,
            payload=json.loads(e.payload_json),
            created_at=e.created_at,
            delivered_at=e.delivered_at,
        )
        for e in events
    ]


@router.post("/dispatch")
async def dispatch_outbox(
    request: Request,
    _principal: StaffPrincipal = Depends(require_staff_roles(StaffRole.ADMIN, StaffRole.OPS)),
    session: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    result = await request.app.state.outbox_service.dispatch_pending(session)
    await session.commit()
    return result


@router.get("/mock-task1/deliveries", response_model=list[MockTask1DeliveryDTO])
async def list_mock_task1_deliveries(
    limit: int = Query(default=50, ge=1, le=200),
    _principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> list[MockTask1DeliveryDTO]:
    rows = (
        await session.execute(select(MockTask1Delivery).order_by(MockTask1Delivery.received_at.desc()).limit(limit))
    ).scalars().all()
    return [
        MockTask1DeliveryDTO(
            id=r.id,
            outbox_event_id=r.outbox_event_id,
            event_type=r.event_type,
            signature_valid=r.signature_valid,
            config_domain=r.config_domain,
            version_number=r.version_number,
            forbidden_llm_fields=json.loads(r.forbidden_llm_fields_json),
            received_at=r.received_at,
        )
        for r in rows
    ]


@router.post("/ingest", status_code=202)
async def ingest_contract_events(
    request: Request,
    x_webhook_timestamp: str | None = Header(default=None),
    x_webhook_signature: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    """Ingest HMAC-SHA256 signed Contract v1 events from Task 3 / Task 1 (zero raw PII stored)."""
    raw_body = await request.body()
    if not x_webhook_timestamp or not x_webhook_signature:
        raise AppError(401, "MISSING_WEBHOOK_SIGNATURE", "X-Webhook-Timestamp and X-Webhook-Signature headers required.")

    settings = request.app.state.settings
    if not verify_webhook_signature(
        settings.webhook_signing_secret,
        x_webhook_timestamp,
        raw_body,
        x_webhook_signature,
    ):
        raise AppError(401, "INVALID_WEBHOOK_SIGNATURE", "HMAC-SHA256 webhook signature verification failed.")

    try:
        parsed = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise AppError(400, "INVALID_JSON", "Malformed JSON webhook body.") from exc

    raw_items = parsed if isinstance(parsed, list) else parsed.get("events", [parsed])
    supported_event_types = {
        "lead.inbound",
        "ai.session_started",
        "candidate.created",
        "candidate.updated",
        "candidate.completed",
        "booking.created",
        "booking.cancelled",
        "interview.done",
        "interview.no_show",
        "handoff.requested",
        "candidate.hired",
        "candidate.rejected",
    }
    ingested = 0
    for item_dict in raw_items:
        # Support both flat ContractEventIngestItem and Contract v1 Outbox envelopes ({event_type, occurred_at, data})
        if isinstance(item_dict, dict) and isinstance(item_dict.get("data"), dict) and "candidate_id" not in item_dict:
            data = item_dict["data"]
            ev_type = item_dict.get("event_type")
            if ev_type not in supported_event_types or not data.get("candidate_id"):
                continue
            item_dict = {
                "event_id": item_dict.get("idempotency_key") or item_dict.get("event_id"),
                "event_type": ev_type,
                "candidate_id": str(data["candidate_id"]),
                "session_id": data.get("session_id"),
                "channel": str(data.get("channel") or data.get("source_channel") or "qr_scan"),
                "city": str(data.get("city") or data.get("city_id") or "beijing"),
                "station_id": str(data.get("station_id") or "unassigned"),
                "ai_handled": bool(data.get("ai_handled", True)),
                "first_response_ms": data.get("first_response_ms"),
                "duration_sec": data.get("duration_sec"),
                "occurred_at": item_dict.get("occurred_at") or item_dict.get("timestamp"),
            }
        item = ContractEventIngestItem.model_validate(item_dict)
        await request.app.state.outbox_service.ingest_event(session, item)
        ingested += 1

    await session.commit()
    return {"ingested": ingested}
