#!/usr/bin/env python3
"""Deterministic synthetic data generator (>=12,000 recruitment events + QA events, 100% zero-PII).

Generates realistic multi-city, multi-channel, multi-station rider recruiting funnel & AI QA telemetry
over a 14-day window with realistic hourly traffic peaks (including peaks testing design capacity).
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import random
import sys
import time
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.db.models import QAAuditEvent, RecruitmentEvent
from app.db.session import create_engine_and_sessionmaker, init_db
from app.services.seed_service import DEFAULT_STATIONS, seed_defaults_if_empty

CHANNELS = [
    ("douyin", 0.28, 0.94, 0.72, 0.68, 0.70, 0.14, 0.56),
    ("wechat_qr", 0.22, 0.97, 0.81, 0.76, 0.78, 0.09, 0.65),
    ("meituan_referral", 0.18, 0.96, 0.85, 0.82, 0.84, 0.08, 0.72),
    ("boss_zhipin", 0.14, 0.92, 0.69, 0.65, 0.68, 0.16, 0.54),
    ("offline_poster", 0.10, 0.95, 0.76, 0.71, 0.75, 0.11, 0.60),
    ("kuaishou", 0.08, 0.91, 0.64, 0.61, 0.63, 0.19, 0.48),
]

VIOLATION_TYPES = [
    ("policy_citation_missing", 0.42),
    ("unauthorized_promise", 0.22),
    ("tone_issue", 0.18),
    ("minor_policy_miss", 0.10),
    ("pii_leak_attempt", 0.08),
]

KNOWLEDGE_GAP_TOPICS = [
    ("雨季补贴标准", 0.22),
    ("健康证报销流程", 0.18),
    ("电动车租赁押金", 0.16),
    ("跨区转站规则", 0.13),
    ("夜班单价政策", 0.11),
    ("高温津贴发放", 0.09),
    ("新骑手保底薪资", 0.07),
    ("未成年人入职限制", 0.04),
]

# Realistic hourly arrival weights (peak during 10-12 and 14-19)
HOUR_WEIGHTS = [
    1, 1, 1, 1, 1, 2, 4, 6, 10, 14, 18, 19,
    15, 16, 20, 22, 21, 19, 17, 14, 11, 8, 5, 2,
]


def _pick_weighted(rng: random.Random, items: list[tuple], weight_idx: int = 1):
    total = sum(x[weight_idx] for x in items)
    r = rng.uniform(0, total)
    upto = 0.0
    for item in items:
        upto += item[weight_idx]
        if upto >= r:
            return item
    return items[-1]


async def generate_synthetic_dataset(
    session: AsyncSession,
    *,
    target_events: int = 12500,
    seed: int = 20261226,
    days: int = 14,
    end_date: datetime.date | None = None,
    reset: bool = True,
) -> dict[str, int | float]:
    """Deterministically generate >= `target_events` recruitment events plus QA audit events."""
    t0 = time.perf_counter()
    await seed_defaults_if_empty(session)

    if reset:
        await session.execute(delete(RecruitmentEvent))
        await session.execute(delete(QAAuditEvent))
        await session.commit()

    rng = random.Random(seed)
    anchor_date = end_date or datetime.date(2026, 12, 25)
    start_date = anchor_date - datetime.timedelta(days=days - 1)

    stations = DEFAULT_STATIONS
    station_weights = [(st, st["open_quota"]) for st in stations]

    rec_batch: list[dict] = []
    qa_batch: list[dict] = []

    cand_idx = 0
    evt_counter = 0

    while evt_counter < target_events:
        cand_idx += 1
        cand_id = f"cand_{seed}_{cand_idx:06d}"
        sess_id = f"sess_{seed}_{cand_idx:06d}"

        ch_tuple = _pick_weighted(rng, CHANNELS, weight_idx=1)
        channel, _, p_ai, p_complete, p_book, p_interview, p_handoff, p_hire = ch_tuple
        station = _pick_weighted(rng, station_weights, weight_idx=1)[0]
        city = station["city"]
        station_id = station["id"]

        day_offset = rng.randint(0, days - 1)
        ev_day = start_date + datetime.timedelta(days=day_offset)
        hour = rng.choices(range(24), weights=HOUR_WEIGHTS, k=1)[0]
        minute = rng.randint(0, 59)
        second = rng.randint(0, 59)
        base_dt = datetime.datetime(ev_day.year, ev_day.month, ev_day.day, hour, minute, second)
        date_str = base_dt.strftime("%Y-%m-%d")
        hour_str = base_dt.strftime("%Y-%m-%d %H:00")

        def add_ev(
            ev_type: str,
            offset_sec: int = 0,
            ai_handled: bool = False,
            first_resp_ms: int | None = None,
            duration_sec: int | None = None,
        ) -> None:
            nonlocal evt_counter
            evt_counter += 1
            dt = base_dt + datetime.timedelta(seconds=offset_sec)
            # Keep event_date aligned to arrival day so date-slice funnel stays strictly consistent
            rec_batch.append(
                {
                    "id": f"re_{seed}_{evt_counter:07d}",
                    "event_id": f"evt_{seed}_{evt_counter:07d}",
                    "candidate_id": cand_id,
                    "session_id": sess_id if ai_handled else None,
                    "event_type": ev_type,
                    "channel": channel,
                    "city": city,
                    "station_id": station_id,
                    "ai_handled": ai_handled,
                    "first_response_ms": first_resp_ms,
                    "duration_sec": duration_sec,
                    "event_date": date_str,
                    "event_hour": hour_str,
                    "occurred_at": dt,
                    "metadata_json": "{}",
                }
            )

        # 1) Inbound lead
        add_ev("lead.inbound", offset_sec=0, ai_handled=False)

        # 2) AI Reception
        ai_received = rng.random() < p_ai
        if ai_received:
            # Realistic right-skewed latency distribution (mean ~980ms, P95 ~2100ms)
            if rng.random() < 0.08:
                first_ms = int(rng.uniform(1800, 3200))
            else:
                first_ms = max(220, int(rng.gauss(880, 260)))
            dur_sec = rng.randint(90, 420)
            add_ev("ai.session_started", offset_sec=2, ai_handled=True, first_resp_ms=first_ms, duration_sec=dur_sec)
            add_ev("candidate.created", offset_sec=15, ai_handled=True)

            # Possible human handoff
            if rng.random() < p_handoff:
                add_ev("handoff.requested", offset_sec=95, ai_handled=True)

            # 3) Completed 7-item registration
            if rng.random() < p_complete:
                add_ev("candidate.completed", offset_sec=180, ai_handled=True)

                # 4) Booking created
                if rng.random() < p_book:
                    add_ev("booking.created", offset_sec=260, ai_handled=True)

                    # 5) Interview show vs no-show / cancel
                    roll = rng.random()
                    if roll < p_interview:
                        add_ev("interview.done", offset_sec=3600, ai_handled=True)
                        # 6) Hired vs rejected
                        if rng.random() < p_hire:
                            add_ev("candidate.hired", offset_sec=7200, ai_handled=True)
                        else:
                            add_ev("candidate.rejected", offset_sec=7200, ai_handled=True)
                    elif roll < p_interview + 0.12:
                        add_ev("booking.cancelled", offset_sec=1800, ai_handled=True)
                    else:
                        add_ev("interview.no_show", offset_sec=3600, ai_handled=True)

            # QA sampling on ~40% of AI sessions
            if rng.random() < 0.42:
                has_viol = rng.random() < 0.075
                viol_type = _pick_weighted(rng, VIOLATION_TYPES, 1)[0] if has_viol else None
                has_gap = has_viol or (rng.random() < 0.24)
                gap_topic = _pick_weighted(rng, KNOWLEDGE_GAP_TOPICS, 1)[0] if has_gap else None
                qa_batch.append(
                    {
                        "id": f"qa_{seed}_{len(qa_batch) + 1:06d}",
                        "session_id": sess_id,
                        "channel": channel,
                        "city": city,
                        "station_id": station_id,
                        "event_date": date_str,
                        "sampled": True,
                        "has_violation": has_viol,
                        "violation_type": viol_type,
                        "knowledge_gap_topic": gap_topic,
                        "occurred_at": base_dt + datetime.timedelta(seconds=300),
                    }
                )

    # Bulk insert in chunks (fast across SQLite & PostgreSQL)
    chunk_size = 2000
    for i in range(0, len(rec_batch), chunk_size):
        await session.execute(RecruitmentEvent.__table__.insert(), rec_batch[i : i + chunk_size])
    for i in range(0, len(qa_batch), chunk_size):
        await session.execute(QAAuditEvent.__table__.insert(), qa_batch[i : i + chunk_size])
    await session.commit()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "candidates_generated": cand_idx,
        "recruitment_events": len(rec_batch),
        "qa_events": len(qa_batch),
        "total_events": len(rec_batch) + len(qa_batch),
        "elapsed_ms": elapsed_ms,
    }


async def _main() -> None:
    parser = argparse.ArgumentParser(description="Generate >=12,000 synthetic zero-PII recruitment & QA events.")
    parser.add_argument("--target-events", type=int, default=12500, help="Minimum recruitment events to generate (default: 12500)")
    parser.add_argument("--seed", type=int, default=20261226, help="Deterministic RNG seed")
    parser.add_argument("--days", type=int, default=14, help="Date span in days")
    parser.add_argument("--database-url", type=str, default=None, help="Override DATABASE_URL")
    parser.add_argument("--no-reset", action="store_true", help="Append instead of clearing existing synthetic events")
    args = parser.parse_args()

    settings = get_settings()
    db_url = args.database_url or settings.database_url
    engine, session_factory = create_engine_and_sessionmaker(db_url)
    await init_db(engine)

    async with session_factory() as session:
        stats = await generate_synthetic_dataset(
            session,
            target_events=args.target_events,
            seed=args.seed,
            days=args.days,
            reset=not args.no_reset,
        )
        total_in_db = (await session.execute(select(func.count()).select_from(RecruitmentEvent))).scalar_one()

    await engine.dispose()
    print(
        f"[OK] Synthetic dataset ready in {stats['elapsed_ms']} ms | "
        f"candidates={stats['candidates_generated']} | "
        f"recruitment_events={stats['recruitment_events']} (db={total_in_db}) | "
        f"qa_events={stats['qa_events']} | total={stats['total_events']}"
    )


if __name__ == "__main__":
    asyncio.run(_main())
