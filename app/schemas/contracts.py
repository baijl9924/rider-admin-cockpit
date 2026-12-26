"""Pydantic v2 request/response contracts with strict Zero-PII enforcement (`extra='forbid'`)."""

from __future__ import annotations

import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Unified Error & Auth Contracts (Shared Contract v1)
# ---------------------------------------------------------------------------


class ErrorResponse(BaseModel):
    code: str
    message: str


class StaffTokenRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)
    role: Literal["recruiter", "station_manager", "ops", "admin", "auditor"] | None = None
    cities: list[str] | None = None
    stations: list[str] | None = None


class StaffTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in_seconds: int
    user_id: str
    display_name: str
    role: str
    cities: list[str]
    stations: list[str]


class StaffAccountDTO(BaseModel):
    user_id: str
    display_name: str
    role: Literal["recruiter", "station_manager", "ops", "admin", "auditor"]
    cities: list[str]
    stations: list[str]
    active: bool = True


# ---------------------------------------------------------------------------
# Cockpit & Metrics Aggregation Schemas (STRICT ZERO-PII)
# ---------------------------------------------------------------------------


class AppliedFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str | None = None
    city: str | None = None
    station_id: str | None = None
    date_from: str | None = None
    date_to: str | None = None


class CoreKPIsResponse(BaseModel):
    """The 7 Core Cockpit Metrics (strictly aggregated; zero individual PII)."""

    model_config = ConfigDict(extra="forbid")

    inbound_leads: int = Field(..., ge=0, description="进线数 (distinct candidates with lead.inbound)")
    ai_received_leads: int = Field(..., ge=0, description="AI 接待人数")
    ai_reception_rate: float = Field(..., ge=0.0, le=1.0, description="AI 接待率")
    completed_leads: int = Field(..., ge=0, description="完成报名人数")
    signup_completion_rate: float = Field(..., ge=0.0, le=1.0, description="报名完整率")
    ai_first_response_ms_mean: float = Field(..., ge=0.0, description="AI 首响均值 (ms)")
    ai_first_response_ms_p95: float = Field(..., ge=0.0, description="AI 首响 P95 (ms)")
    booked_leads: int = Field(..., ge=0, description="预约到站人数")
    interviewed_leads: int = Field(..., ge=0, description="实际到面人数")
    booking_to_interview_rate: float = Field(..., ge=0.0, le=1.0, description="预约到面率")
    handoff_leads: int = Field(..., ge=0, description="转人工人数")
    handoff_rate: float = Field(..., ge=0.0, le=1.0, description="转人工率 (handoff / ai_received)")
    hired_count: int = Field(..., ge=0, description="入职人数")
    hire_conversion_rate: float = Field(..., ge=0.0, le=1.0, description="入职转化率 (hired / inbound)")
    total_events_scanned: int = Field(..., ge=0)
    filters: AppliedFilters


class FunnelStage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage_key: Literal["inbound", "completed", "booked", "interviewed", "hired"]
    stage_label: str
    count: int = Field(..., ge=0)
    conversion_from_prev: float = Field(..., ge=0.0, le=1.0)
    conversion_from_inbound: float = Field(..., ge=0.0, le=1.0)


class FunnelResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stages: list[FunnelStage]
    filters: AppliedFilters


class ChannelPerformanceRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str
    channel_label: str
    inbound_leads: int
    ai_received_leads: int
    ai_reception_rate: float
    completed_leads: int
    signup_completion_rate: float
    ai_first_response_ms_mean: float
    ai_first_response_ms_p95: float
    booked_leads: int
    interviewed_leads: int
    booking_to_interview_rate: float
    handoff_leads: int
    handoff_rate: float
    hired_count: int
    hire_conversion_rate: float


class ChannelPerformanceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[ChannelPerformanceRow]
    filters: AppliedFilters


class StationQuotaRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    station_id: str
    station_name: str
    city: str
    city_label: str
    lat: float
    lng: float
    open_quota: int
    design_capacity: int
    inbound_leads: int
    booked_count: int
    interviewed_count: int
    hired_count: int
    quota_gap: int
    fill_rate: float


class StationQuotaResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[StationQuotaRow]
    total_open_quota: int
    total_hired: int
    total_quota_gap: int
    filters: AppliedFilters


class ConcurrencyPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bucket: str
    concurrent_sessions: int
    peak_sessions: int
    design_capacity: int
    utilization_pct: float
    over_capacity: bool


class ConcurrencyCurveResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    granularity: Literal["hour", "day"]
    design_capacity: int
    peak_concurrent_sessions: int
    peak_utilization_pct: float
    over_capacity_buckets: int
    points: list[ConcurrencyPoint]
    filters: AppliedFilters


class QAViolationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    violation_type: str
    violation_label: str
    count: int
    share: float


class KnowledgeGapItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rank: int
    topic: str
    miss_count: int
    affected_cities: list[str]
    suggested_action: str


class QASummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sampled_count: int
    violation_count: int
    violation_rate: float
    violations_by_type: list[QAViolationItem]
    top_knowledge_gaps: list[KnowledgeGapItem]
    filters: AppliedFilters


class OptionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str
    label: str
    city: str | None = None


class FilterOptionsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channels: list[OptionItem]
    cities: list[OptionItem]
    stations: list[OptionItem]
    date_min: str | None = None
    date_max: str | None = None


class CockpitOverviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kpis: CoreKPIsResponse
    funnel: FunnelResponse
    channels: ChannelPerformanceResponse
    stations: StationQuotaResponse
    concurrency: ConcurrencyCurveResponse
    qa_summary: QASummaryResponse
    filter_options: FilterOptionsResponse


# ---------------------------------------------------------------------------
# Configuration Center & Dual-Review Workflow Schemas (AC #4 & AC #5)
# ---------------------------------------------------------------------------

ConfigDomain = Literal[
    "collection_fields",
    "dialog_flow",
    "policy_kb",
    "stations_quotas",
    "accounts_roles",
]


class CollectionFieldItem(BaseModel):
    field_key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=128)
    required: bool = True
    sensitivity_level: Literal["L1", "L2", "L3"] = "L1"
    llm_visible: bool = True
    retention_days: int = Field(default=90, ge=1, le=3650)
    mask_rule: Literal["none", "name_mask", "phone_mask", "id_mask", "date_ym_only"] = "none"
    sort_order: int = Field(default=1, ge=1, le=999)
    enabled: bool = True


class CollectionFieldsPayload(BaseModel):
    fields: list[CollectionFieldItem] = Field(..., min_length=1)


class DialogFlowNodeItem(BaseModel):
    node_key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=128)
    enabled: bool = True
    sort_order: int = Field(..., ge=1, le=999)
    branch_type: Literal["normal", "end_minor", "handoff", "booking"] = "normal"
    trigger_action: Literal["none", "show_stations", "booking_confirmed", "handoff", "end_minor"] = "none"
    minor_age_threshold: int | None = Field(default=None, ge=14, le=25)
    prompt_hint: str = Field(default="", max_length=512)


class DialogFlowPayload(BaseModel):
    minor_age_threshold: int = Field(default=18, ge=16, le=21)
    minor_termination_enabled: bool = True
    nodes: list[DialogFlowNodeItem] = Field(..., min_length=1)


class PolicyKBEntryItem(BaseModel):
    doc_id: str = Field(..., min_length=1, max_length=64)
    city: str = Field(..., min_length=1, max_length=48)
    kb_version: str = Field(..., min_length=1, max_length=32)
    title: str = Field(..., min_length=1, max_length=256)
    category: str = Field(..., min_length=1, max_length=64)
    effective_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    source_citation: str = Field(..., min_length=1, max_length=256)
    content_markdown: str = Field(..., min_length=1)
    active: bool = True


class PolicyKBPayload(BaseModel):
    city: str = Field(..., min_length=1, max_length=48)
    documents: list[PolicyKBEntryItem] = Field(..., min_length=1)


class StationQuotaConfigItem(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    city: str = Field(..., min_length=1, max_length=64)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    open_quota: int = Field(..., ge=0, le=100000)
    design_capacity: int = Field(default=15, ge=1, le=10000)
    active: bool = True


class StationsQuotasPayload(BaseModel):
    stations: list[StationQuotaConfigItem] = Field(..., min_length=1)


class AccountsRolesPayload(BaseModel):
    accounts: list[StaffAccountDTO] = Field(..., min_length=1)


class CreateConfigDraftRequest(BaseModel):
    scope_key: str = Field(default="global", min_length=1, max_length=64)
    payload: dict[str, Any]
    change_summary: str = Field(..., min_length=1, max_length=512)
    submit_immediately: bool = False


class SubmitReviewRequest(BaseModel):
    note: str = Field(default="", max_length=512)


class ReviewDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str = Field(default="", max_length=512)


class RollbackConfigRequest(BaseModel):
    scope_key: str = Field(default="global", min_length=1, max_length=64)
    target_version: int = Field(..., ge=1)
    reason: str = Field(..., min_length=1, max_length=512)


class ConfigRevisionDTO(BaseModel):
    id: str
    domain: ConfigDomain
    scope_key: str
    version_number: int
    status: Literal["draft", "pending_review", "published", "rejected", "superseded"]
    payload: dict[str, Any]
    change_summary: str
    author_id: str
    author_role: str
    reviewer_id: str | None = None
    reviewer_role: str | None = None
    review_comment: str | None = None
    rollback_from_version: int | None = None
    created_at: datetime.datetime
    submitted_at: datetime.datetime | None = None
    reviewed_at: datetime.datetime | None = None
    published_at: datetime.datetime | None = None


class DiffChangeItem(BaseModel):
    path: str
    change_type: Literal["added", "removed", "modified"]
    before: Any = None
    after: Any = None


class ConfigDiffResponse(BaseModel):
    domain: ConfigDomain
    scope_key: str
    base_version: int
    target_version: int
    added_count: int
    removed_count: int
    modified_count: int
    changes: list[DiffChangeItem]


# ---------------------------------------------------------------------------
# Task 1 Config Sync Contract Export (AC #5)
# ---------------------------------------------------------------------------


class Task1CollectionFieldContract(BaseModel):
    field_key: str
    label: str
    required: bool
    sensitivity_level: Literal["L1", "L2", "L3"]
    llm_visible: bool
    send_to_llm: bool
    forbid_llm: bool
    llm_policy: Literal["ALLOW_LLM", "FORBID_LLM"]
    redaction_required: bool
    vault_tokenize: bool
    retention_days: int
    mask_rule: str
    sort_order: int
    enabled: bool


class Task1LLMGuardrails(BaseModel):
    mask_before_llm: bool = True
    forbidden_llm_fields: list[str]
    allowed_llm_fields: list[str]
    vault_tokenized_fields: list[str]


class Task1ConfigSyncPayload(BaseModel):
    contract_version: Literal["v1"] = "v1"
    exported_at: str
    bundle_versions: dict[str, Any]
    collection_fields: list[Task1CollectionFieldContract]
    llm_guardrails: Task1LLMGuardrails
    dialog_flow: dict[str, Any]
    policy_kb_by_city: dict[str, list[dict[str, Any]]]
    stations: list[dict[str, Any]]


# ---------------------------------------------------------------------------
# Watermarked Export & Audit Ledger Schemas (AC #6)
# ---------------------------------------------------------------------------


class ExportReportRequest(BaseModel):
    format: Literal["csv", "xlsx"] = "xlsx"
    report_type: Literal[
        "full_cockpit",
        "kpis",
        "channels",
        "stations",
        "concurrency",
        "qa_summary",
    ] = "full_cockpit"
    channel: str | None = None
    city: str | None = None
    station_id: str | None = None
    date_from: str | None = None
    date_to: str | None = None


class ExportAuditRecordDTO(BaseModel):
    id: str
    export_format: str
    report_type: str
    filters: dict[str, Any]
    watermark_text: str
    actor_id: str
    actor_role: str
    row_count: int
    file_size_bytes: int
    sha256_hex: str
    filename: str
    created_at: datetime.datetime


# ---------------------------------------------------------------------------
# Contract v1 Webhooks, Outbox, Event Ingestion & Mock Task 1 Schemas
# ---------------------------------------------------------------------------


class WebhookSubscriptionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    target_url: str = Field(..., min_length=1, max_length=512)
    events: list[str] = Field(default_factory=lambda: ["config.published", "config.rolled_back"])
    secret_override: str | None = None


class WebhookSubscriptionDTO(BaseModel):
    id: str
    name: str
    target_url: str
    events: list[str]
    active: bool
    created_at: datetime.datetime


class OutboxEventDTO(BaseModel):
    id: str
    event_type: str
    timestamp_iso: str
    signature_hex: str
    status: str
    attempts: int
    last_error: str | None = None
    payload: dict[str, Any]
    created_at: datetime.datetime
    delivered_at: datetime.datetime | None = None


class MockTask1DeliveryDTO(BaseModel):
    id: str
    outbox_event_id: str
    event_type: str
    signature_valid: bool
    config_domain: str
    version_number: int
    forbidden_llm_fields: list[str]
    received_at: datetime.datetime


class ContractEventIngestItem(BaseModel):
    event_id: str | None = None
    event_type: Literal[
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
    ]
    candidate_id: str = Field(..., min_length=1, max_length=64)
    session_id: str | None = None
    channel: str = Field(..., min_length=1, max_length=48)
    city: str = Field(..., min_length=1, max_length=48)
    station_id: str = Field(..., min_length=1, max_length=64)
    ai_handled: bool = True
    first_response_ms: int | None = Field(default=None, ge=0, le=120000)
    duration_sec: int | None = Field(default=None, ge=0, le=86400)
    occurred_at: datetime.datetime | None = None
