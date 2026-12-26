"""SQLAlchemy 2.0 ORM models for analytics aggregation, configuration dual-review, exports, and outbox."""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Station(Base):
    """Delivery station aligned with Contract v1: id, name, lat, lng, open_quota."""

    __tablename__ = "stations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    city: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    open_quota: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    design_capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class RecruitmentEvent(Base):
    """Non-PII operational telemetry & Contract v1 lifecycle events (sourced from Task 3 / synthetic generator).

    Strictly stores opaque candidate UUIDs and operational dimensions only — NEVER raw names, phones, or addresses.
    """

    __tablename__ = "recruitment_events"
    __table_args__ = (
        Index("ix_re_slice", "event_type", "channel", "city", "station_id", "event_date"),
        Index("ix_re_date_hour", "event_date", "event_hour"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    event_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    candidate_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    station_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    ai_handled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    first_response_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    event_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    event_hour: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # YYYY-MM-DD HH:00
    occurred_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, index=True)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")


class QAAuditEvent(Base):
    """Aggregatable AI QA sampling & compliance audit events (sourced from Task 1)."""

    __tablename__ = "qa_audit_events"
    __table_args__ = (
        Index("ix_qa_slice", "channel", "city", "station_id", "event_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    station_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    sampled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    has_violation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    violation_type: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    knowledge_gap_topic: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    occurred_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, index=True)


class ConfigRevision(Base):
    """Versioned configuration snapshots with mandatory Draft -> Second-Person Review -> Publish workflow."""

    __tablename__ = "config_revisions"
    __table_args__ = (
        UniqueConstraint("domain", "scope_key", "version_number", name="uq_config_domain_scope_ver"),
        Index("ix_cfg_domain_status", "domain", "scope_key", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    domain: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    scope_key: Mapped[str] = mapped_column(String(64), nullable=False, default="global", index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", index=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    change_summary: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    author_id: Mapped[str] = mapped_column(String(64), nullable=False)
    author_role: Mapped[str] = mapped_column(String(32), nullable=False)
    reviewer_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewer_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(String(512), nullable=True)
    rollback_from_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    submitted_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    reviewed_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    published_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)


class StaffAccount(Base):
    """Staff RBAC accounts aligned with Task 5 roles & city/station data scopes."""

    __tablename__ = "staff_accounts"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    cities_json: Mapped[str] = mapped_column(Text, nullable=False, default='["*"]')
    stations_json: Mapped[str] = mapped_column(Text, nullable=False, default='["*"]')
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ExportAuditLog(Base):
    """Immutable audit ledger recording every watermarked CSV/Excel aggregated report export."""

    __tablename__ = "export_audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    export_format: Mapped[str] = mapped_column(String(16), nullable=False)  # csv | xlsx
    report_type: Mapped[str] = mapped_column(String(48), nullable=False)
    filters_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    watermark_text: Mapped[str] = mapped_column(String(512), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    filename: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)


class WebhookSubscription(Base):
    """Webhook subscribers for Contract v1 outbox notifications (e.g., Task 1 Agent config sync)."""

    __tablename__ = "webhook_subscriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    target_url: Mapped[str] = mapped_column(String(512), nullable=False)
    events_json: Mapped[str] = mapped_column(Text, nullable=False, default='["*"]')
    secret_override: Mapped[str | None] = mapped_column(String(128), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class OutboxEvent(Base):
    """Transactional Outbox with HMAC-SHA256 signatures per Shared Interface Contract v1."""

    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    timestamp_iso: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    signature_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)
    delivered_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)


class MockTask1Delivery(Base):
    """Built-in mock Task 1 receiver log proving signed config sync notifications take effect."""

    __tablename__ = "mock_task1_deliveries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    outbox_event_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    signature_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config_domain: Mapped[str] = mapped_column(String(48), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    forbidden_llm_fields_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)
