-- Independent Reference SQL for the 7 Core Cockpit Metrics (AC #1).
-- Works identically on both SQLite (>=3.25) and PostgreSQL 16.
-- Parameters: channel, city, station_id, date_from, date_to (NULL means unfiltered).

WITH scoped AS (
    SELECT candidate_id, event_type, first_response_ms
    FROM recruitment_events
    WHERE (:channel IS NULL OR channel = :channel)
      AND (:city IS NULL OR city = :city)
      AND (:station_id IS NULL OR station_id = :station_id)
      AND (:date_from IS NULL OR event_date >= :date_from)
      AND (:date_to IS NULL OR event_date <= :date_to)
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
),
counts AS (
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
            ROUND(AVG(CASE WHEN event_type = 'ai.session_started' THEN first_response_ms END), 2),
            0.0
        ) AS ai_first_response_ms_mean
    FROM scoped
)
SELECT
    c.total_events_scanned,
    c.inbound_leads,
    c.ai_received_leads,
    CASE WHEN c.inbound_leads > 0 THEN ROUND(CAST(c.ai_received_leads AS REAL) / c.inbound_leads, 4) ELSE 0.0 END AS ai_reception_rate,
    c.completed_leads,
    CASE WHEN c.inbound_leads > 0 THEN ROUND(CAST(c.completed_leads AS REAL) / c.inbound_leads, 4) ELSE 0.0 END AS signup_completion_rate,
    c.ai_first_response_ms_mean,
    CAST(p.p95_ms AS REAL) AS ai_first_response_ms_p95,
    c.booked_leads,
    c.interviewed_leads,
    CASE WHEN c.booked_leads > 0 THEN ROUND(CAST(c.interviewed_leads AS REAL) / c.booked_leads, 4) ELSE 0.0 END AS booking_to_interview_rate,
    c.handoff_leads,
    CASE WHEN c.ai_received_leads > 0 THEN ROUND(CAST(c.handoff_leads AS REAL) / c.ai_received_leads, 4) ELSE 0.0 END AS handoff_rate,
    c.hired_count,
    CASE WHEN c.inbound_leads > 0 THEN ROUND(CAST(c.hired_count AS REAL) / c.inbound_leads, 4) ELSE 0.0 END AS hire_conversion_rate
FROM counts c
CROSS JOIN p95_val p;
