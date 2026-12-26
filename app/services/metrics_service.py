"""Metrics & Aggregation Service (AC #1, AC #2, AC #3).

Computes all 7 core cockpit metrics, recruitment funnel, channel performance table,
station quota gap table, session concurrency curve vs design capacity, and AI QA audit summary.

Mathematical formulas match `scripts/sql/verify_core_metrics.sql` 1:1 on both SQLite and PostgreSQL 16.
Strictly aggregated outputs ONLY — zero individual PII fields are ever queried or returned.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.contracts import (
    AppliedFilters,
    ChannelPerformanceResponse,
    ChannelPerformanceRow,
    CockpitOverviewResponse,
    ConcurrencyCurveResponse,
    ConcurrencyPoint,
    CoreKPIsResponse,
    FilterOptionsResponse,
    FunnelResponse,
    FunnelStage,
    KnowledgeGapItem,
    OptionItem,
    QASummaryResponse,
    QAViolationItem,
    StationQuotaResponse,
    StationQuotaRow,
)
from app.security.auth import AppError, StaffPrincipal
from app.services.seed_service import CHANNEL_LABELS, CITY_LABELS, VIOLATION_LABELS

GAP_RECOMMENDATIONS: dict[str, str] = {
    "雨季补贴标准": "补充各城市雨雪时段补贴阶梯表及生效日期至政策知识库",
    "健康证报销流程": "在入职指引文档补充健康证报销条件、票据要求与时效",
    "电动车租赁押金": "明确站点合作租车押金标准、退还周期及免押条件",
    "跨区转站规则": "补充入职后跨商圈/跨站调岗审批流程与最短在岗期",
    "夜班单价政策": "细化 22:00-06:00 夜宵单补贴金额与适用城市清单",
    "高温津贴发放": "更新高温预警触发温度阈值与发放结算周期说明",
    "新骑手保底薪资": "明确新手保护期阶梯单量要求，严禁 AI 违规口头承诺保底",
    "未成年人入职限制": "强化年龄校验话术并确保 end_minor 分支即时触发",
}


def _safe_rate(num: int | float, den: int | float) -> float:
    if not den or den <= 0:
        return 0.0
    return round(min(1.0, max(0.0, float(num) / float(den))), 4)


def _enforce_and_build_filters(
    principal: StaffPrincipal,
    *,
    channel: str | None = None,
    city: str | None = None,
    station_id: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    table_alias: str = "",
) -> tuple[str, dict[str, Any], AppliedFilters]:
    """Build parameterized SQL WHERE clause enforcing StaffPrincipal RBAC scope."""
    if not principal.can_access_scope(city, station_id):
        raise AppError(
            403,
            "SCOPE_DENIED",
            f"User '{principal.user_id}' ({principal.role.value}) is not authorized for city={city}, station_id={station_id}.",
        )

    prefix = f"{table_alias}." if table_alias else ""
    clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if channel:
        clauses.append(f"{prefix}channel = :channel")
        params["channel"] = channel
    if city:
        clauses.append(f"{prefix}city = :city")
        params["city"] = city
    if station_id:
        clauses.append(f"{prefix}station_id = :station_id")
        params["station_id"] = station_id
    if date_from:
        clauses.append(f"{prefix}event_date >= :date_from")
        params["date_from"] = date_from
    if date_to:
        clauses.append(f"{prefix}event_date <= :date_to")
        params["date_to"] = date_to

    # Scope restriction for non-global users when filters are broad
    if not principal.is_global_scope:
        if "*" not in principal.cities and principal.cities:
            city_keys = sorted(principal.cities)
            placeholders = ", ".join(f":scope_city_{i}" for i in range(len(city_keys)))
            clauses.append(f"{prefix}city IN ({placeholders})")
            for i, c in enumerate(city_keys):
                params[f"scope_city_{i}"] = c
        if principal.role.value != "ops" and "*" not in principal.stations and principal.stations:
            st_keys = sorted(principal.stations)
            placeholders = ", ".join(f":scope_st_{i}" for i in range(len(st_keys)))
            clauses.append(f"{prefix}station_id IN ({placeholders})")
            for i, s in enumerate(st_keys):
                params[f"scope_st_{i}"] = s

    applied = AppliedFilters(
        channel=channel,
        city=city,
        station_id=station_id,
        date_from=date_from,
        date_to=date_to,
    )
    return " AND ".join(clauses), params, applied


class MetricsService:
    """Aggregates recruitment telemetry and QA audit events with strict SQL parity."""

    async def get_core_kpis(
        self,
        session: AsyncSession,
        principal: StaffPrincipal,
        *,
        channel: str | None = None,
        city: str | None = None,
        station_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> CoreKPIsResponse:
        where_sql, params, applied = _enforce_and_build_filters(
            principal,
            channel=channel,
            city=city,
            station_id=station_id,
            date_from=date_from,
            date_to=date_to,
        )

        # Single-pass deterministic SQL matching scripts/sql/verify_core_metrics.sql identically
        agg_query = text(
            f"""
            WITH scoped AS (
                SELECT candidate_id, event_type, first_response_ms
                FROM recruitment_events
                WHERE {where_sql}
            ),
            latencies AS (
                SELECT
                    first_response_ms,
                    ROW_NUMBER() OVER (ORDER BY first_response_ms ASC) AS rn,
                    COUNT(*) OVER () AS total_n
                FROM scoped
                WHERE event_type = 'ai.session_started'
                  AND first_response_ms IS NOT NULL
            ),
            p95_val AS (
                SELECT COALESCE(MAX(first_response_ms), 0) AS p95_ms
                FROM latencies
                WHERE rn = ((total_n * 95 + 99) / 100)
            )
            SELECT
                COUNT(*) AS total_events_scanned,
                COUNT(DISTINCT CASE WHEN event_type = 'lead.inbound' THEN candidate_id END) AS inbound_leads,
                COUNT(DISTINCT CASE WHEN event_type = 'ai.session_started' THEN candidate_id END) AS ai_received_leads,
                COUNT(DISTINCT CASE WHEN event_type = 'candidate.completed' THEN candidate_id END) AS completed_leads,
                COUNT(DISTINCT CASE WHEN event_type = 'booking.created' THEN candidate_id END) AS booked_leads,
                COUNT(DISTINCT CASE WHEN event_type = 'interview.done' THEN candidate_id END) AS interviewed_leads,
                COUNT(DISTINCT CASE WHEN event_type = 'handoff.requested' THEN candidate_id END) AS handoff_leads,
                COUNT(DISTINCT CASE WHEN event_type = 'candidate.hired' THEN candidate_id END) AS hired_count,
                COALESCE(
                    ROUND(
                        AVG(CASE WHEN event_type = 'ai.session_started' THEN first_response_ms END),
                        2
                    ),
                    0.0
                ) AS mean_ms,
                (SELECT p95_ms FROM p95_val) AS p95_ms
            FROM scoped
            """
        )

        row = (await session.execute(agg_query, params)).mappings().one()
        inbound = int(row["inbound_leads"] or 0)
        ai_received = int(row["ai_received_leads"] or 0)
        completed = int(row["completed_leads"] or 0)
        booked = int(row["booked_leads"] or 0)
        interviewed = int(row["interviewed_leads"] or 0)
        handoff = int(row["handoff_leads"] or 0)
        hired = int(row["hired_count"] or 0)
        mean_ms = round(float(row["mean_ms"] or 0.0), 2)
        p95_ms = round(float(row["p95_ms"] or 0.0), 2)

        return CoreKPIsResponse(
            inbound_leads=inbound,
            ai_received_leads=ai_received,
            ai_reception_rate=_safe_rate(ai_received, inbound),
            completed_leads=completed,
            signup_completion_rate=_safe_rate(completed, inbound),
            ai_first_response_ms_mean=mean_ms,
            ai_first_response_ms_p95=p95_ms,
            booked_leads=booked,
            interviewed_leads=interviewed,
            booking_to_interview_rate=_safe_rate(interviewed, booked),
            handoff_leads=handoff,
            handoff_rate=_safe_rate(handoff, ai_received),
            hired_count=hired,
            hire_conversion_rate=_safe_rate(hired, inbound),
            total_events_scanned=int(row["total_events_scanned"] or 0),
            filters=applied,
        )

    async def get_funnel(
        self,
        session: AsyncSession,
        principal: StaffPrincipal,
        *,
        channel: str | None = None,
        city: str | None = None,
        station_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> FunnelResponse:
        kpis = await self.get_core_kpis(
            session,
            principal,
            channel=channel,
            city=city,
            station_id=station_id,
            date_from=date_from,
            date_to=date_to,
        )
        raw_stages = [
            ("inbound", "进线线索", kpis.inbound_leads),
            ("completed", "完成 7 项报名", kpis.completed_leads),
            ("booked", "预约到站面试", kpis.booked_leads),
            ("interviewed", "实际到站面试", kpis.interviewed_leads),
            ("hired", "确认入职", kpis.hired_count),
        ]
        stages: list[FunnelStage] = []
        inbound_total = kpis.inbound_leads
        prev_count = kpis.inbound_leads
        for idx, (key, label, count) in enumerate(raw_stages):
            conv_prev = 1.0 if idx == 0 and count > 0 else _safe_rate(count, prev_count)
            conv_in = 1.0 if idx == 0 and count > 0 else _safe_rate(count, inbound_total)
            stages.append(
                FunnelStage(
                    stage_key=key,  # type: ignore[arg-type]
                    stage_label=label,
                    count=count,
                    conversion_from_prev=conv_prev,
                    conversion_from_inbound=conv_in,
                )
            )
            prev_count = count
        return FunnelResponse(stages=stages, filters=kpis.filters)

    async def get_channel_performance(
        self,
        session: AsyncSession,
        principal: StaffPrincipal,
        *,
        channel: str | None = None,
        city: str | None = None,
        station_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> ChannelPerformanceResponse:
        where_sql, params, applied = _enforce_and_build_filters(
            principal,
            channel=channel,
            city=city,
            station_id=station_id,
            date_from=date_from,
            date_to=date_to,
        )

        query = text(
            f"""
            WITH scoped AS (
                SELECT channel, candidate_id, event_type, first_response_ms
                FROM recruitment_events
                WHERE {where_sql}
            ),
            lat AS (
                SELECT
                    channel,
                    first_response_ms,
                    ROW_NUMBER() OVER (PARTITION BY channel ORDER BY first_response_ms ASC) AS rn,
                    COUNT(*) OVER (PARTITION BY channel) AS total_n
                FROM scoped
                WHERE event_type = 'ai.session_started'
                  AND first_response_ms IS NOT NULL
            ),
            p95_by_ch AS (
                SELECT channel, MAX(first_response_ms) AS p95_ms
                FROM lat
                WHERE rn = ((total_n * 95 + 99) / 100)
                GROUP BY channel
            )
            SELECT
                s.channel AS channel,
                COUNT(DISTINCT CASE WHEN s.event_type = 'lead.inbound' THEN s.candidate_id END) AS inbound_leads,
                COUNT(DISTINCT CASE WHEN s.event_type = 'ai.session_started' THEN s.candidate_id END) AS ai_received_leads,
                COUNT(DISTINCT CASE WHEN s.event_type = 'candidate.completed' THEN s.candidate_id END) AS completed_leads,
                COUNT(DISTINCT CASE WHEN s.event_type = 'booking.created' THEN s.candidate_id END) AS booked_leads,
                COUNT(DISTINCT CASE WHEN s.event_type = 'interview.done' THEN s.candidate_id END) AS interviewed_leads,
                COUNT(DISTINCT CASE WHEN s.event_type = 'handoff.requested' THEN s.candidate_id END) AS handoff_leads,
                COUNT(DISTINCT CASE WHEN s.event_type = 'candidate.hired' THEN s.candidate_id END) AS hired_count,
                COALESCE(ROUND(AVG(CASE WHEN s.event_type = 'ai.session_started' THEN s.first_response_ms END), 2), 0.0) AS mean_ms,
                COALESCE(p.p95_ms, 0) AS p95_ms
            FROM scoped s
            LEFT JOIN p95_by_ch p ON p.channel = s.channel
            GROUP BY s.channel, p.p95_ms
            ORDER BY inbound_leads DESC, s.channel ASC
            """
        )

        result_rows = (await session.execute(query, params)).mappings().all()
        rows: list[ChannelPerformanceRow] = []
        for r in result_rows:
            ch = str(r["channel"])
            inbound = int(r["inbound_leads"] or 0)
            ai_recv = int(r["ai_received_leads"] or 0)
            completed = int(r["completed_leads"] or 0)
            booked = int(r["booked_leads"] or 0)
            interviewed = int(r["interviewed_leads"] or 0)
            handoff = int(r["handoff_leads"] or 0)
            hired = int(r["hired_count"] or 0)
            rows.append(
                ChannelPerformanceRow(
                    channel=ch,
                    channel_label=CHANNEL_LABELS.get(ch, ch),
                    inbound_leads=inbound,
                    ai_received_leads=ai_recv,
                    ai_reception_rate=_safe_rate(ai_recv, inbound),
                    completed_leads=completed,
                    signup_completion_rate=_safe_rate(completed, inbound),
                    ai_first_response_ms_mean=round(float(r["mean_ms"] or 0.0), 2),
                    ai_first_response_ms_p95=round(float(r["p95_ms"] or 0.0), 2),
                    booked_leads=booked,
                    interviewed_leads=interviewed,
                    booking_to_interview_rate=_safe_rate(interviewed, booked),
                    handoff_leads=handoff,
                    handoff_rate=_safe_rate(handoff, ai_recv),
                    hired_count=hired,
                    hire_conversion_rate=_safe_rate(hired, inbound),
                )
            )
        return ChannelPerformanceResponse(rows=rows, filters=applied)

    async def get_station_quotas(
        self,
        session: AsyncSession,
        principal: StaffPrincipal,
        *,
        channel: str | None = None,
        city: str | None = None,
        station_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> StationQuotaResponse:
        ev_where_sql, ev_params, applied = _enforce_and_build_filters(
            principal,
            channel=channel,
            city=city,
            station_id=station_id,
            date_from=date_from,
            date_to=date_to,
        )

        # Station scope filter
        st_clauses = ["active = TRUE"]
        st_params: dict[str, Any] = dict(ev_params)
        if city:
            st_clauses.append("city = :st_city")
            st_params["st_city"] = city
        if station_id:
            st_clauses.append("id = :st_id")
            st_params["st_id"] = station_id
        if not principal.is_global_scope:
            if "*" not in principal.cities and principal.cities:
                city_keys = sorted(principal.cities)
                ph = ", ".join(f":st_sc_c_{i}" for i in range(len(city_keys)))
                st_clauses.append(f"city IN ({ph})")
                for i, c in enumerate(city_keys):
                    st_params[f"st_sc_c_{i}"] = c
            if principal.role.value != "ops" and "*" not in principal.stations and principal.stations:
                st_keys = sorted(principal.stations)
                ph = ", ".join(f":st_sc_s_{i}" for i in range(len(st_keys)))
                st_clauses.append(f"id IN ({ph})")
                for i, s in enumerate(st_keys):
                    st_params[f"st_sc_s_{i}"] = s

        st_where_sql = " AND ".join(st_clauses)

        query = text(
            f"""
            WITH ev_agg AS (
                SELECT
                    station_id,
                    COUNT(DISTINCT CASE WHEN event_type = 'lead.inbound' THEN candidate_id END) AS inbound_leads,
                    COUNT(DISTINCT CASE WHEN event_type = 'booking.created' THEN candidate_id END) AS booked_count,
                    COUNT(DISTINCT CASE WHEN event_type = 'interview.done' THEN candidate_id END) AS interviewed_count,
                    COUNT(DISTINCT CASE WHEN event_type = 'candidate.hired' THEN candidate_id END) AS hired_count
                FROM recruitment_events
                WHERE {ev_where_sql}
                GROUP BY station_id
            )
            SELECT
                st.id AS station_id,
                st.name AS station_name,
                st.city AS city,
                st.lat AS lat,
                st.lng AS lng,
                st.open_quota AS open_quota,
                st.design_capacity AS design_capacity,
                COALESCE(e.inbound_leads, 0) AS inbound_leads,
                COALESCE(e.booked_count, 0) AS booked_count,
                COALESCE(e.interviewed_count, 0) AS interviewed_count,
                COALESCE(e.hired_count, 0) AS hired_count
            FROM stations st
            LEFT JOIN ev_agg e ON e.station_id = st.id
            WHERE {st_where_sql}
            ORDER BY (st.open_quota - COALESCE(e.hired_count, 0)) DESC, st.id ASC
            """
        )

        rows_raw = (await session.execute(query, st_params)).mappings().all()
        rows: list[StationQuotaRow] = []
        total_quota = 0
        total_hired = 0
        total_gap = 0

        for r in rows_raw:
            quota = int(r["open_quota"])
            hired = int(r["hired_count"])
            gap = max(0, quota - hired)
            total_quota += quota
            total_hired += hired
            total_gap += gap
            city_key = str(r["city"])
            rows.append(
                StationQuotaRow(
                    station_id=str(r["station_id"]),
                    station_name=str(r["station_name"]),
                    city=city_key,
                    city_label=CITY_LABELS.get(city_key, city_key),
                    lat=float(r["lat"]),
                    lng=float(r["lng"]),
                    open_quota=quota,
                    design_capacity=int(r["design_capacity"]),
                    inbound_leads=int(r["inbound_leads"]),
                    booked_count=int(r["booked_count"]),
                    interviewed_count=int(r["interviewed_count"]),
                    hired_count=hired,
                    quota_gap=gap,
                    fill_rate=min(1.0, _safe_rate(hired, quota)),
                )
            )

        return StationQuotaResponse(
            rows=rows,
            total_open_quota=total_quota,
            total_hired=total_hired,
            total_quota_gap=total_gap,
            filters=applied,
        )

    async def get_concurrency_curve(
        self,
        session: AsyncSession,
        principal: StaffPrincipal,
        *,
        channel: str | None = None,
        city: str | None = None,
        station_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        granularity: str = "auto",
    ) -> ConcurrencyCurveResponse:
        where_sql, params, applied = _enforce_and_build_filters(
            principal,
            channel=channel,
            city=city,
            station_id=station_id,
            date_from=date_from,
            date_to=date_to,
        )

        # Compute dynamic design capacity matching active station/city filter
        cap_clauses = ["active = TRUE"]
        cap_params: dict[str, Any] = {}
        if city:
            cap_clauses.append("city = :cap_city")
            cap_params["cap_city"] = city
        if station_id:
            cap_clauses.append("id = :cap_station")
            cap_params["cap_station"] = station_id
        if not principal.is_global_scope:
            if "*" not in principal.cities and principal.cities:
                ck = sorted(principal.cities)
                ph = ", ".join(f":cap_sc_c_{i}" for i in range(len(ck)))
                cap_clauses.append(f"city IN ({ph})")
                for i, c in enumerate(ck):
                    cap_params[f"cap_sc_c_{i}"] = c
            if principal.role.value != "ops" and "*" not in principal.stations and principal.stations:
                sk = sorted(principal.stations)
                ph = ", ".join(f":cap_sc_s_{i}" for i in range(len(sk)))
                cap_clauses.append(f"id IN ({ph})")
                for i, s in enumerate(sk):
                    cap_params[f"cap_sc_s_{i}"] = s

        cap_row = (
            await session.execute(
                text(f"SELECT COALESCE(SUM(design_capacity), 100) AS cap FROM stations WHERE {' AND '.join(cap_clauses)}"),
                cap_params,
            )
        ).mappings().one()
        design_capacity = max(1, int(cap_row["cap"] or 100))

        # Check distinct date span to pick day vs hour when granularity='auto'
        day_count_row = (
            await session.execute(
                text(f"SELECT COUNT(DISTINCT event_date) AS dcnt FROM recruitment_events WHERE {where_sql} AND event_type = 'ai.session_started'"),
                params,
            )
        ).mappings().one()
        distinct_days = int(day_count_row["dcnt"] or 0)
        resolved_gran: str = granularity if granularity in ("hour", "day") else ("hour" if distinct_days <= 3 else "day")

        if resolved_gran == "hour":
            curve_query = text(
                f"""
                SELECT
                    event_hour AS bucket,
                    COUNT(DISTINCT COALESCE(session_id, candidate_id)) AS concurrent_sessions,
                    COUNT(DISTINCT COALESCE(session_id, candidate_id)) AS peak_sessions
                FROM recruitment_events
                WHERE {where_sql} AND event_type = 'ai.session_started'
                GROUP BY event_hour
                ORDER BY event_hour ASC
                """
            )
        else:
            curve_query = text(
                f"""
                WITH hourly AS (
                    SELECT
                        event_date,
                        event_hour,
                        COUNT(DISTINCT COALESCE(session_id, candidate_id)) AS hour_sessions
                    FROM recruitment_events
                    WHERE {where_sql} AND event_type = 'ai.session_started'
                    GROUP BY event_date, event_hour
                )
                SELECT
                    event_date AS bucket,
                    CAST(ROUND(AVG(hour_sessions), 0) AS INTEGER) AS concurrent_sessions,
                    MAX(hour_sessions) AS peak_sessions
                FROM hourly
                GROUP BY event_date
                ORDER BY event_date ASC
                """
            )

        rows = (await session.execute(curve_query, params)).mappings().all()
        points: list[ConcurrencyPoint] = []
        peak_overall = 0
        over_cnt = 0

        for r in rows:
            conc = int(r["concurrent_sessions"] or 0)
            peak = int(r["peak_sessions"] or 0)
            peak_overall = max(peak_overall, peak)
            util_pct = round((peak / design_capacity) * 100.0, 2)
            over = peak > design_capacity
            if over:
                over_cnt += 1
            points.append(
                ConcurrencyPoint(
                    bucket=str(r["bucket"]),
                    concurrent_sessions=conc,
                    peak_sessions=peak,
                    design_capacity=design_capacity,
                    utilization_pct=util_pct,
                    over_capacity=over,
                )
            )

        return ConcurrencyCurveResponse(
            granularity=resolved_gran,  # type: ignore[arg-type]
            design_capacity=design_capacity,
            peak_concurrent_sessions=peak_overall,
            peak_utilization_pct=round((peak_overall / design_capacity) * 100.0, 2),
            over_capacity_buckets=over_cnt,
            points=points,
            filters=applied,
        )

    async def get_qa_summary(
        self,
        session: AsyncSession,
        principal: StaffPrincipal,
        *,
        channel: str | None = None,
        city: str | None = None,
        station_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        top_n: int = 8,
    ) -> QASummaryResponse:
        where_sql, params, applied = _enforce_and_build_filters(
            principal,
            channel=channel,
            city=city,
            station_id=station_id,
            date_from=date_from,
            date_to=date_to,
        )

        totals = (
            await session.execute(
                text(
                    f"""
                    SELECT
                        COUNT(CASE WHEN sampled = TRUE THEN 1 END) AS sampled_count,
                        COUNT(CASE WHEN has_violation = TRUE THEN 1 END) AS violation_count
                    FROM qa_audit_events
                    WHERE {where_sql}
                    """
                ),
                params,
            )
        ).mappings().one()
        sampled = int(totals["sampled_count"] or 0)
        violations = int(totals["violation_count"] or 0)

        v_rows = (
            await session.execute(
                text(
                    f"""
                    SELECT violation_type, COUNT(*) AS cnt
                    FROM qa_audit_events
                    WHERE {where_sql} AND has_violation = TRUE AND violation_type IS NOT NULL
                    GROUP BY violation_type
                    ORDER BY cnt DESC, violation_type ASC
                    """
                ),
                params,
            )
        ).mappings().all()

        violations_by_type = [
            QAViolationItem(
                violation_type=str(r["violation_type"]),
                violation_label=VIOLATION_LABELS.get(str(r["violation_type"]), str(r["violation_type"])),
                count=int(r["cnt"]),
                share=_safe_rate(int(r["cnt"]), violations),
            )
            for r in v_rows
        ]

        gap_rows = (
            await session.execute(
                text(
                    f"""
                    SELECT knowledge_gap_topic, city, COUNT(*) AS cnt
                    FROM qa_audit_events
                    WHERE {where_sql} AND knowledge_gap_topic IS NOT NULL AND knowledge_gap_topic <> ''
                    GROUP BY knowledge_gap_topic, city
                    """
                ),
                params,
            )
        ).mappings().all()

        topic_counts: dict[str, int] = {}
        topic_cities: dict[str, set[str]] = {}
        for r in gap_rows:
            topic = str(r["knowledge_gap_topic"])
            topic_counts[topic] = topic_counts.get(topic, 0) + int(r["cnt"])
            topic_cities.setdefault(topic, set()).add(CITY_LABELS.get(str(r["city"]), str(r["city"])))

        ranked = sorted(topic_counts.items(), key=lambda x: (-x[1], x[0]))[:top_n]
        top_gaps = [
            KnowledgeGapItem(
                rank=idx + 1,
                topic=topic,
                miss_count=cnt,
                affected_cities=sorted(topic_cities[topic]),
                suggested_action=GAP_RECOMMENDATIONS.get(topic, "补充对应主题的权威城市政策知识库条目并发布"),
            )
            for idx, (topic, cnt) in enumerate(ranked)
        ]

        return QASummaryResponse(
            sampled_count=sampled,
            violation_count=violations,
            violation_rate=_safe_rate(violations, sampled),
            violations_by_type=violations_by_type,
            top_knowledge_gaps=top_gaps,
            filters=applied,
        )

    async def get_filter_options(
        self,
        session: AsyncSession,
        principal: StaffPrincipal,
    ) -> FilterOptionsResponse:
        ch_rows = (
            await session.execute(text("SELECT DISTINCT channel FROM recruitment_events ORDER BY channel"))
        ).scalars().all()
        channels = [OptionItem(value=c, label=CHANNEL_LABELS.get(c, c)) for c in ch_rows]
        if not channels:
            channels = [OptionItem(value=k, label=v) for k, v in CHANNEL_LABELS.items()]

        st_rows = (
            await session.execute(text("SELECT id, name, city FROM stations WHERE active = TRUE ORDER BY city, id"))
        ).mappings().all()
        cities_seen: dict[str, str] = {}
        stations: list[OptionItem] = []
        for s in st_rows:
            c = str(s["city"])
            sid = str(s["id"])
            if not principal.can_access_scope(c, sid):
                continue
            cities_seen[c] = CITY_LABELS.get(c, c)
            stations.append(OptionItem(value=sid, label=str(s["name"]), city=c))

        cities = [OptionItem(value=k, label=v) for k, v in sorted(cities_seen.items())]

        dt_row = (
            await session.execute(
                text("SELECT MIN(event_date) AS min_d, MAX(event_date) AS max_d FROM recruitment_events")
            )
        ).mappings().one()

        return FilterOptionsResponse(
            channels=channels,
            cities=cities,
            stations=stations,
            date_min=dt_row["min_d"],
            date_max=dt_row["max_d"],
        )

    async def get_overview(
        self,
        session: AsyncSession,
        principal: StaffPrincipal,
        *,
        channel: str | None = None,
        city: str | None = None,
        station_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        granularity: str = "auto",
    ) -> CockpitOverviewResponse:
        kpis = await self.get_core_kpis(
            session, principal, channel=channel, city=city, station_id=station_id, date_from=date_from, date_to=date_to
        )
        funnel = await self.get_funnel(
            session, principal, channel=channel, city=city, station_id=station_id, date_from=date_from, date_to=date_to
        )
        channels = await self.get_channel_performance(
            session, principal, channel=channel, city=city, station_id=station_id, date_from=date_from, date_to=date_to
        )
        stations = await self.get_station_quotas(
            session, principal, channel=channel, city=city, station_id=station_id, date_from=date_from, date_to=date_to
        )
        concurrency = await self.get_concurrency_curve(
            session,
            principal,
            channel=channel,
            city=city,
            station_id=station_id,
            date_from=date_from,
            date_to=date_to,
            granularity=granularity,
        )
        qa_summary = await self.get_qa_summary(
            session, principal, channel=channel, city=city, station_id=station_id, date_from=date_from, date_to=date_to
        )
        filter_options = await self.get_filter_options(session, principal)
        return CockpitOverviewResponse(
            kpis=kpis,
            funnel=funnel,
            channels=channels,
            stations=stations,
            concurrency=concurrency,
            qa_summary=qa_summary,
            filter_options=filter_options,
        )
