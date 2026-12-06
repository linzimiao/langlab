"""Daily data-quality checks for the event ledger and research tables.

The checks are idempotent per ``(check_key, check_date, module)``. A check is
persisted rather than computed on every dashboard read so the admin page can
show the exact run that produced a warning.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..settings import settings


def _one(conn: Connection, sql: str, params: dict | None = None) -> dict | None:
    row = conn.execute(text(sql), params or {}).first()
    return dict(row._mapping) if row else None


def _all(conn: Connection, sql: str, params: dict | None = None) -> list[dict]:
    return [dict(row._mapping) for row in conn.execute(text(sql), params or {})]


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=UTC)
    return start, start + timedelta(days=1)


def _rate(observed: float, total: float) -> float:
    return (observed / total) if total else 0.0


def _upsert(
    conn: Connection,
    *,
    day: date,
    key: str,
    module: str = "platform",
    severity: str,
    status: str,
    observed: float | None,
    expected: float | None,
    details: dict[str, Any],
) -> None:
    conn.execute(
        text(
            """
            INSERT INTO research.data_quality_checks
                (check_key, check_date, module, severity, status, observed, expected, details)
            VALUES
                (:key, :day, :module, :severity, :status, :observed, :expected,
                 CAST(:details AS jsonb))
            ON CONFLICT (check_key, check_date, module)
            DO UPDATE SET severity = EXCLUDED.severity, status = EXCLUDED.status,
                          observed = EXCLUDED.observed, expected = EXCLUDED.expected,
                          details = EXCLUDED.details, run_at = now()
            """
        ),
        {
            "key": key,
            "day": day,
            "module": module,
            "severity": severity,
            "status": status,
            "observed": observed,
            "expected": expected,
            "details": json.dumps(details, ensure_ascii=False),
        },
    )


def run_checks(conn: Connection, day: date) -> list[dict]:
    start, end = _day_bounds(day)
    totals = _one(
        conn,
        """
        SELECT count(*)::int AS total,
               count(*) FILTER (WHERE research_id IS NULL)::int AS missing_research,
               count(*) FILTER (WHERE session_id IS NULL)::int AS missing_session,
               count(*) FILTER (WHERE schema_version IS NULL
                                  OR schema_version NOT IN ('1.0', '2.0'))::int AS invalid_schema,
               count(*) FILTER (
                   WHERE client_ts IS NOT NULL
                     AND abs(extract(epoch FROM (client_ts - created_at))) > :skew
               )::int AS clock_skew,
               count(*) FILTER (WHERE client_ts > now() + make_interval(secs => :skew))::int
                   AS future_ts,
               count(*) FILTER (WHERE schema_version = '2.0' AND client_ts IS NULL)::int
                   AS v2_missing_ts
        FROM core.activity_events
        WHERE created_at >= :start AND created_at < :end
        """,
        {"start": start, "end": end, "skew": settings.research_clock_skew_seconds},
    )
    assert totals is not None
    total = int(totals["total"])

    _upsert(
        conn,
        day=day,
        key="events.volume",
        severity="info",
        status="pass" if total > 0 else "warn",
        observed=total,
        expected=1,
        details={"note": "no events recorded" if total == 0 else "events recorded"},
    )

    missing_rate = _rate(totals["missing_research"], total)
    _upsert(
        conn,
        day=day,
        key="events.missing_research_id",
        severity="warn",
        status="fail" if missing_rate > 0.5 else "warn" if missing_rate > 0.1 else "pass",
        observed=totals["missing_research"],
        expected=0,
        details={"rate": round(missing_rate, 4), "total": total},
    )
    _upsert(
        conn,
        day=day,
        key="events.missing_session",
        severity="block",
        status="pass" if int(totals["missing_session"]) == 0 else "fail",
        observed=totals["missing_session"],
        expected=0,
        details={"total": total},
    )
    _upsert(
        conn,
        day=day,
        key="events.invalid_schema",
        severity="warn",
        status="pass" if int(totals["invalid_schema"]) == 0 else "warn",
        observed=totals["invalid_schema"],
        expected=0,
        details={"accepted": ["1.0", "2.0"]},
    )
    skew_rate = _rate(totals["clock_skew"], total)
    _upsert(
        conn,
        day=day,
        key="events.clock_skew",
        severity="warn",
        status="fail" if skew_rate > 0.25 else "warn" if skew_rate > 0.05 else "pass",
        observed=totals["clock_skew"],
        expected=0,
        details={
            "rate": round(skew_rate, 4),
            "threshold_seconds": settings.research_clock_skew_seconds,
            "future_timestamps": int(totals["future_ts"]),
        },
    )
    _upsert(
        conn,
        day=day,
        key="events.v2_missing_client_ts",
        severity="warn",
        status="pass" if int(totals["v2_missing_ts"]) == 0 else "warn",
        observed=totals["v2_missing_ts"],
        expected=0,
        details={"total": total},
    )

    orphan_content = _one(
        conn,
        """
        SELECT count(*)::int AS count
        FROM core.activity_events e
        WHERE e.created_at >= :start AND e.created_at < :end
          AND e.content_item_id ~* '^[0-9a-f]{8}-[0-9a-f-]{27}$'
          AND NOT EXISTS (SELECT 1 FROM segments s WHERE s.id::text = e.content_item_id)
          AND NOT EXISTS (SELECT 1 FROM core.alignment_units a WHERE a.id::text = e.content_item_id)
          AND NOT EXISTS (SELECT 1 FROM speaking.segments sg WHERE sg.id::text = e.content_item_id)
          AND NOT EXISTS (SELECT 1 FROM reading.passages p WHERE p.id::text = e.content_item_id)
          AND NOT EXISTS (SELECT 1 FROM writing.prompts wp WHERE wp.id::text = e.content_item_id)
        """,
        {"start": start, "end": end},
    )
    _upsert(
        conn,
        day=day,
        key="events.orphan_content",
        severity="warn",
        status="pass" if int(orphan_content["count"]) == 0 else "warn",
        observed=orphan_content["count"],
        expected=0,
        details={"note": "UUID-like content_item_id not present in known content tables"},
    )

    orphan_annotation = _one(
        conn,
        """
        SELECT count(*)::int AS count
        FROM core.activity_events e
        WHERE e.created_at >= :start AND e.created_at < :end
          AND e.annotation_id ~* '^[0-9a-f]{8}-[0-9a-f-]{27}$'
          AND NOT EXISTS (SELECT 1 FROM core.alignment_units a WHERE a.id::text = e.annotation_id)
          AND NOT EXISTS (SELECT 1 FROM speaking.segments sg WHERE sg.id::text = e.annotation_id)
          AND NOT EXISTS (SELECT 1 FROM words w WHERE w.id::text = e.annotation_id)
          AND NOT EXISTS (SELECT 1 FROM phrases p WHERE p.id::text = e.annotation_id)
        """,
        {"start": start, "end": end},
    )
    _upsert(
        conn,
        day=day,
        key="events.orphan_annotation",
        severity="warn",
        status="pass" if int(orphan_annotation["count"]) == 0 else "warn",
        observed=orphan_annotation["count"],
        expected=0,
        details={"note": "UUID-like annotation_id not present in known annotation tables"},
    )

    counters = _one(
        conn,
        """
        SELECT COALESCE(sum(accepted), 0)::int AS accepted,
               COALESCE(sum(duplicates), 0)::int AS duplicates,
               COALESCE(sum(rejected), 0)::int AS rejected
        FROM research.ingest_counters WHERE day = :day
        """,
        {"day": day},
    )
    attempts = int(counters["accepted"]) + int(counters["duplicates"]) if counters else 0
    duplicate_rate = _rate(counters["duplicates"], attempts) if counters else 0.0
    _upsert(
        conn,
        day=day,
        key="events.duplicate_attempts",
        severity="warn",
        status="fail" if duplicate_rate > 0.05 else "warn" if duplicate_rate > 0.01 else "pass",
        observed=counters["duplicates"] if counters else 0,
        expected=0,
        details={
            "rate": round(duplicate_rate, 4),
            "accepted": counters["accepted"] if counters else 0,
            "rejected": counters["rejected"] if counters else 0,
        },
    )

    history = _one(
        conn,
        """
        SELECT count(*)::int AS days,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY events) AS median
        FROM (
            SELECT created_at::date AS day, count(*)::int AS events
            FROM core.activity_events
            WHERE created_at >= :history_start AND created_at < :start
            GROUP BY 1
        ) daily
        """,
        {"history_start": start - timedelta(days=7), "start": start},
    )
    median = float(history["median"]) if history and history["median"] is not None else 0.0
    if history and int(history["days"]) >= 3 and median > 0:
        ratio = total / median
        outlier = ratio > 3 or ratio < 0.33
        _upsert(
            conn,
            day=day,
            key="events.volume_outlier",
            severity="warn",
            status="warn" if outlier else "pass",
            observed=total,
            expected=round(median, 2),
            details={"ratio": round(ratio, 3), "history_days": int(history["days"])},
        )
    else:
        _upsert(
            conn,
            day=day,
            key="events.volume_outlier",
            severity="info",
            status="pass",
            observed=total,
            expected=round(median, 2),
            details={"note": "not enough history for an outlier comparison"},
        )

    consent_day = _one(
        conn,
        """
        SELECT count(*)::int AS total,
               count(*) FILTER (WHERE action = 'withdraw')::int AS withdrawals,
               count(*) FILTER (WHERE policy_version IS NULL OR policy_version = '')::int
                   AS missing_policy
        FROM research.consents
        WHERE created_at >= :start AND created_at < :end
        """,
        {"start": start, "end": end},
    )
    _upsert(
        conn,
        day=day,
        key="consent.policy_metadata",
        severity="warn",
        status="pass" if int(consent_day["missing_policy"]) == 0 else "fail",
        observed=consent_day["missing_policy"],
        expected=0,
        details={"actions": int(consent_day["total"])},
    )
    trailing = _one(
        conn,
        """
        SELECT avg(daily) AS average FROM (
            SELECT created_at::date AS day, count(*) AS daily
            FROM research.consents
            WHERE action = 'withdraw'
              AND created_at >= :history_start AND created_at < :start
            GROUP BY 1
        ) rows
        """,
        {"history_start": start - timedelta(days=7), "start": start},
    )
    average_withdrawals = float(trailing["average"]) if trailing and trailing["average"] else 0.0
    spike = (
        int(consent_day["withdrawals"]) >= 3
        and average_withdrawals > 0
        and int(consent_day["withdrawals"]) > average_withdrawals * 3
    )
    _upsert(
        conn,
        day=day,
        key="consent.withdrawal_spike",
        severity="warn",
        status="warn" if spike else "pass",
        observed=consent_day["withdrawals"],
        expected=round(average_withdrawals, 2),
        details={"trailing_average": round(average_withdrawals, 2)},
    )

    export_issue = _one(
        conn,
        """
        SELECT count(*)::int AS count FROM research.data_exports
        WHERE status = 'completed' AND (sha256 IS NULL OR sha256 = '')
        """,
    )
    _upsert(
        conn,
        day=day,
        key="exports.missing_checksum",
        severity="warn",
        status="pass" if int(export_issue["count"]) == 0 else "warn",
        observed=export_issue["count"],
        expected=0,
        details={"note": "all completed exports must carry a sha256"},
    )

    conn.commit()
    return _all(
        conn,
        """
        SELECT check_key, check_date, module, severity, status, observed, expected,
               details, run_at
        FROM research.data_quality_checks
        WHERE check_date = :day
        ORDER BY check_key, module
        """,
        {"day": day},
    )


def report(conn: Connection, days: int) -> dict:
    start = date.today() - timedelta(days=days - 1)
    checks = _all(
        conn,
        """
        SELECT check_key, check_date, module, severity, status, observed, expected,
               details, run_at
        FROM research.data_quality_checks
        WHERE check_date >= :start
        ORDER BY check_date DESC, check_key
        """,
        {"start": start},
    )
    summary = {"pass": 0, "warn": 0, "fail": 0}
    by_key: dict[str, dict[str, int]] = {}
    for check in checks:
        summary[check["status"]] = summary.get(check["status"], 0) + 1
        bucket = by_key.setdefault(check["check_key"], {"pass": 0, "warn": 0, "fail": 0})
        bucket[check["status"]] += 1
    volume = _all(
        conn,
        """
        SELECT day, module_id, SUM(events)::int AS events
        FROM research.daily_event_volume
        WHERE day >= :start
        GROUP BY day, module_id
        ORDER BY day DESC, module_id
        """,
        {"start": start},
    )
    return {
        "days": days,
        "checks": checks,
        "event_volume": volume,
        "summary": {
            "by_status": summary,
            "by_check": by_key,
            "latest_run_at": max((check["run_at"] for check in checks), default=None),
        },
    }
