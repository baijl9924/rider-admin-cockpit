"""Management Cockpit & Zero-PII Aggregation API endpoints (AC #1, AC #2, AC #3)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.contracts import (
    ChannelPerformanceResponse,
    CockpitOverviewResponse,
    ConcurrencyCurveResponse,
    CoreKPIsResponse,
    FilterOptionsResponse,
    FunnelResponse,
    QASummaryResponse,
    StationQuotaResponse,
)
from app.security.auth import StaffPrincipal, require_staff

router = APIRouter(prefix="/cockpit", tags=["Management Cockpit & Zero-PII Metrics"])

DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"


@router.get("/overview", response_model=CockpitOverviewResponse)
async def get_cockpit_overview(
    request: Request,
    channel: str | None = Query(default=None),
    city: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None, pattern=DATE_PATTERN),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
    granularity: str = Query(default="auto", pattern=r"^(auto|hour|day)$"),
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> CockpitOverviewResponse:
    """Return full aggregated cockpit payload across all 5 modules + 7 core KPIs (strictly zero-PII)."""
    return await request.app.state.metrics_service.get_overview(
        session,
        principal,
        channel=channel,
        city=city,
        station_id=station_id,
        date_from=date_from,
        date_to=date_to,
        granularity=granularity,
    )


@router.get("/kpis", response_model=CoreKPIsResponse)
async def get_core_kpis(
    request: Request,
    channel: str | None = Query(default=None),
    city: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None, pattern=DATE_PATTERN),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> CoreKPIsResponse:
    """Return the 7 core aggregated KPIs matching `scripts/sql/verify_core_metrics.sql`."""
    return await request.app.state.metrics_service.get_core_kpis(
        session,
        principal,
        channel=channel,
        city=city,
        station_id=station_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/funnel", response_model=FunnelResponse)
async def get_recruitment_funnel(
    request: Request,
    channel: str | None = Query(default=None),
    city: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None, pattern=DATE_PATTERN),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> FunnelResponse:
    """Return 5-stage recruitment funnel (Inbound -> Completed -> Booked -> Interviewed -> Hired)."""
    return await request.app.state.metrics_service.get_funnel(
        session,
        principal,
        channel=channel,
        city=city,
        station_id=station_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/channels", response_model=ChannelPerformanceResponse)
async def get_channel_performance(
    request: Request,
    channel: str | None = Query(default=None),
    city: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None, pattern=DATE_PATTERN),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> ChannelPerformanceResponse:
    """Return channel performance breakdown across all 7 metrics."""
    return await request.app.state.metrics_service.get_channel_performance(
        session,
        principal,
        channel=channel,
        city=city,
        station_id=station_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/stations", response_model=StationQuotaResponse)
async def get_station_quotas(
    request: Request,
    channel: str | None = Query(default=None),
    city: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None, pattern=DATE_PATTERN),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> StationQuotaResponse:
    """Return station quota gap & fill rate breakdown."""
    return await request.app.state.metrics_service.get_station_quotas(
        session,
        principal,
        channel=channel,
        city=city,
        station_id=station_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/concurrency", response_model=ConcurrencyCurveResponse)
async def get_concurrency_curve(
    request: Request,
    channel: str | None = Query(default=None),
    city: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None, pattern=DATE_PATTERN),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
    granularity: str = Query(default="auto", pattern=r"^(auto|hour|day)$"),
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> ConcurrencyCurveResponse:
    """Return time-bucketed session concurrency curve compared against the design capacity line."""
    return await request.app.state.metrics_service.get_concurrency_curve(
        session,
        principal,
        channel=channel,
        city=city,
        station_id=station_id,
        date_from=date_from,
        date_to=date_to,
        granularity=granularity,
    )


@router.get("/qa-summary", response_model=QASummaryResponse)
async def get_qa_summary(
    request: Request,
    channel: str | None = Query(default=None),
    city: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None, pattern=DATE_PATTERN),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
    top_n: int = Query(default=8, ge=1, le=20),
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> QASummaryResponse:
    """Return AI QA audit summary (sampled count, violation count, violation types, top knowledge gaps)."""
    return await request.app.state.metrics_service.get_qa_summary(
        session,
        principal,
        channel=channel,
        city=city,
        station_id=station_id,
        date_from=date_from,
        date_to=date_to,
        top_n=top_n,
    )


@router.get("/filters", response_model=FilterOptionsResponse)
async def get_filter_options(
    request: Request,
    principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> FilterOptionsResponse:
    return await request.app.state.metrics_service.get_filter_options(session, principal)
