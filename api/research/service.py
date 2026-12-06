"""Research domain service: consent, flags, metrics, assessments and findings.

Everything analytical in this module keys on ``research_id``. The only method
that accepts a direct identifier is :func:`record_consent`, which encrypts an
optional contact email into the vault and never returns it.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import AuthContext
from ..settings import settings
from . import crypto
from .schemas import (
    AssessmentIn,
    AssessmentOut,
    AssessmentPatch,
    ConsentIn,
    ConsentOut,
    ExperimentOut,
    ExperimentUpdate,
    ExposureIn,
    ExposureOut,
    FindingIn,
    FindingOut,
    FindingPatch,
    FlagAdminOut,
    FlagOut,
    FlagUpdate,
    MetricOut,
    OutcomeIn,
    OutcomeOut,
    SnapshotIn,
    SnapshotOut,
)

ALLOWED_DATA_USES = {
    "learning_analytics",
    "research_exports",
    "contact_for_followup",
}

STATUS_BY_ACTION = {
    "opt_in": "opted_in",
    "opt_out": "opted_out",
    "withdraw": "withdrawn",
}


def _one(conn: Connection, sql: str, params: dict | None = None) -> dict | None:
    row = conn.execute(text(sql), params or {}).first()
    return dict(row._mapping) if row else None


def _all(conn: Connection, sql: str, params: dict | None = None) -> list[dict]:
    return [dict(row._mapping) for row in conn.execute(text(sql), params or {})]


def _now() -> datetime:
    return datetime.now(UTC)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _num(value: Any) -> float | None:
    return float(value) if value is not None else None


# ---------------------------------------------------------------------------
# Subjects
# ---------------------------------------------------------------------------


def _subject_by_research_id(conn: Connection, research_id: str) -> dict | None:
    return _one(
        conn,
        "SELECT id, research_id, user_id, anonymous_id, created_at "
        "FROM research.subjects WHERE research_id = :rid",
        {"rid": research_id},
    )


def resolve_subject(
    conn: Connection,
    auth: AuthContext | None,
    anonymous_id: UUID | None = None,
    research_id: str | None = None,
    *,
    create: bool = False,
) -> dict | None:
    """Resolve the pseudonymous subject, optionally linking an anonymous id.

    Signing in upgrades the anonymous subject when possible; if the account
    already has a subject the account-level one wins, because switching
    identities must never merge two learners' histories by accident.
    """

    if research_id:
        subject = _subject_by_research_id(conn, research_id)
        if subject is not None:
            return subject
        if not create:
            return None

    subject = None
    if anonymous_id is not None:
        subject = _one(
            conn,
            "SELECT id, research_id, user_id, anonymous_id, created_at "
            "FROM research.subjects WHERE anonymous_id = :anon",
            {"anon": anonymous_id},
        )
        if subject is not None and auth is not None and subject["user_id"] is None:
            other = _one(
                conn,
                "SELECT id FROM research.subjects WHERE user_id = :uid",
                {"uid": auth.user_id},
            )
            if other is None:
                conn.execute(
                    text("UPDATE research.subjects SET user_id = :uid WHERE id = :sid"),
                    {"uid": auth.user_id, "sid": subject["id"]},
                )
                subject["user_id"] = auth.user_id

    if subject is None and auth is not None:
        subject = _one(
            conn,
            "SELECT id, research_id, user_id, anonymous_id, created_at "
            "FROM research.subjects WHERE user_id = :uid",
            {"uid": auth.user_id},
        )

    if subject is not None or not create:
        return subject

    if auth is None and anonymous_id is None:
        raise HTTPException(status_code=422, detail="anonymous_id is required")

    for _ in range(3):
        inserted = _one(
            conn,
            """
            INSERT INTO research.subjects (research_id, user_id, anonymous_id)
            VALUES (:rid, :uid, :anon)
            ON CONFLICT DO NOTHING
            RETURNING id, research_id, user_id, anonymous_id, created_at
            """,
            {
                "rid": crypto.new_research_id(),
                "uid": auth.user_id if auth else None,
                "anon": anonymous_id,
            },
        )
        if inserted is not None:
            return inserted
        if anonymous_id is not None:
            subject = _one(
                conn,
                "SELECT id, research_id, user_id, anonymous_id, created_at "
                "FROM research.subjects WHERE anonymous_id = :anon",
                {"anon": anonymous_id},
            )
            if subject is not None:
                return subject
        if auth is not None:
            subject = _one(
                conn,
                "SELECT id, research_id, user_id, anonymous_id, created_at "
                "FROM research.subjects WHERE user_id = :uid",
                {"uid": auth.user_id},
            )
            if subject is not None:
                return subject
    raise HTTPException(status_code=409, detail="could not allocate a research identity")


def require_subject(
    conn: Connection,
    auth: AuthContext | None,
    anonymous_id: UUID | None = None,
    research_id: str | None = None,
) -> dict:
    subject = resolve_subject(conn, auth, anonymous_id, research_id, create=False)
    if subject is None:
        raise HTTPException(status_code=404, detail="research identity not found")
    if auth is not None and subject["user_id"] != auth.user_id:
        raise HTTPException(status_code=403, detail="research identity belongs to another account")
    if auth is None:
        if anonymous_id is None:
            raise HTTPException(status_code=422, detail="anonymous_id is required")
        if subject["anonymous_id"] != anonymous_id:
            raise HTTPException(status_code=403, detail="research identity does not match anonymous_id")
    if research_id is not None and subject["research_id"] != research_id:
        raise HTTPException(status_code=403, detail="research identity mismatch")
    return subject


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------


def _latest_consent(conn: Connection, subject_id: UUID) -> dict | None:
    return _one(
        conn,
        """
        SELECT id, action, data_uses, retention_days, policy_version, created_at
        FROM research.consents
        WHERE subject_id = :sid
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        {"sid": subject_id},
    )


def _current_status(conn: Connection, subject_id: UUID) -> str:
    row = _one(
        conn,
        """
        SELECT action FROM research.consents
        WHERE subject_id = :sid AND action IN ('opt_in', 'opt_out', 'withdraw')
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        {"sid": subject_id},
    )
    if row is None:
        return "not_consented"
    return STATUS_BY_ACTION[row["action"]]


def _consent_out(conn: Connection, subject: dict | None) -> ConsentOut:
    if subject is None:
        return ConsentOut(
            research_id=None,
            status="not_consented",
            data_uses=[],
            retention_days=None,
            policy_version=settings.research_consent_policy_version,
            effective_at=None,
            expires_at=None,
        )
    latest = _latest_consent(conn, subject["id"])
    status = _current_status(conn, subject["id"])
    effective_at = latest["created_at"] if latest else None
    retention = latest["retention_days"] if latest else None
    expires_at = (
        effective_at + timedelta(days=retention)
        if effective_at is not None and retention is not None
        else None
    )
    return ConsentOut(
        research_id=subject["research_id"],
        status=status,  # type: ignore[arg-type]
        data_uses=list(latest["data_uses"]) if latest and status == "opted_in" else [],
        retention_days=retention,
        policy_version=latest["policy_version"]
        if latest
        else settings.research_consent_policy_version,
        effective_at=effective_at,
        expires_at=expires_at,
    )


def get_consent(
    conn: Connection,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
    research_id: str | None,
) -> ConsentOut:
    subject = resolve_subject(conn, auth, anonymous_id, research_id, create=False)
    return _consent_out(conn, subject)


def record_consent(conn: Connection, payload: ConsentIn, auth: AuthContext | None) -> ConsentOut:
    subject = resolve_subject(conn, auth, payload.anonymous_id, create=True)
    assert subject is not None

    unknown = set(payload.data_uses) - ALLOWED_DATA_USES
    if unknown:
        raise HTTPException(status_code=422, detail=f"unknown data use: {sorted(unknown)[0]}")
    data_uses = list(dict.fromkeys(payload.data_uses))
    if payload.action == "opt_in" and not data_uses:
        data_uses = ["learning_analytics"]
    if payload.action != "opt_in":
        data_uses = []

    if payload.contact_email:
        if payload.action != "opt_in":
            raise HTTPException(
                status_code=422, detail="contact email is only accepted with opt_in"
            )
        if not crypto.valid_contact_email(payload.contact_email):
            raise HTTPException(status_code=422, detail="contact_email is not a valid address")
        conn.execute(
            text(
                """
                INSERT INTO research.pii_vault (subject_id, field, ciphertext)
                VALUES (:sid, 'email', :ciphertext)
                ON CONFLICT (subject_id, field)
                DO UPDATE SET ciphertext = EXCLUDED.ciphertext, updated_at = now()
                """
            ),
            {
                "sid": subject["id"],
                "ciphertext": crypto.encrypt_pii(
                    subject["id"], "email", payload.contact_email.strip().lower()
                ),
            },
        )

    conn.execute(
        text(
            """
            INSERT INTO research.consents
                (subject_id, action, data_uses, retention_days, policy_version,
                 source, client_event_id)
            VALUES
                (:sid, :action, CAST(:data_uses AS jsonb), :retention_days, :policy_version,
                 :source, :client_event_id)
            ON CONFLICT (subject_id, client_event_id) DO NOTHING
            """
        ),
        {
            "sid": subject["id"],
            "action": payload.action,
            "data_uses": _json(data_uses),
            "retention_days": payload.retention_days,
            "policy_version": payload.policy_version or settings.research_consent_policy_version,
            "source": payload.source,
            "client_event_id": payload.client_event_id,
        },
    )
    conn.commit()
    return _consent_out(conn, subject)


# ---------------------------------------------------------------------------
# Feature flags and experiments
# ---------------------------------------------------------------------------


def bucket_for(salt: str, research_id: str) -> int:
    digest = hashlib.sha256(f"{salt}:{research_id}".encode()).hexdigest()
    return int(digest[:8], 16) % 10_000


def _experiment(conn: Connection, key: str) -> dict | None:
    experiment = _one(
        conn,
        """
        SELECT id, key, name, description, module, status, hypothesis, primary_metric,
               guardrail_metrics, salt, traffic_fraction, start_at, end_at, stop_reason
        FROM research.experiments WHERE key = :key
        """,
        {"key": key},
    )
    if experiment is not None:
        experiment["variants"] = _all(
            conn,
            "SELECT key, name, weight, payload FROM research.variants "
            "WHERE experiment_id = :eid ORDER BY key",
            {"eid": experiment["id"]},
        )
    return experiment


def _assign(experiment: dict, research_id: str) -> tuple[str, int] | None:
    bucket = bucket_for(experiment["salt"], research_id)
    if bucket >= round(float(experiment["traffic_fraction"]) * 10_000):
        return None
    variants = experiment["variants"]
    if not variants:
        return None
    total = sum(int(item["weight"]) for item in variants)
    target = bucket % total
    cursor = 0
    for variant in variants:
        cursor += int(variant["weight"])
        if target < cursor:
            return str(variant["key"]), bucket
    return str(variants[-1]["key"]), bucket


def _variant_enabled(variant: dict, fallback: bool) -> bool:
    payload = variant.get("payload") or {}
    if "enabled" in payload:
        return bool(payload["enabled"])
    if "reverse" in payload:
        return bool(payload["reverse"])
    return fallback


def resolve_flags(conn: Connection, subject: dict | None) -> dict[str, FlagOut]:
    flags = _all(
        conn,
        """
        SELECT key, enabled, rollout, experiment_key, default_variant
        FROM research.feature_flags ORDER BY key
        """,
    )
    resolved: dict[str, FlagOut] = {}
    for flag in flags:
        experiment = _experiment(conn, flag["experiment_key"]) if flag["experiment_key"] else None
        if (
            experiment is not None
            and experiment["status"] == "running"
            and subject is not None
        ):
            assignment = _assign(experiment, subject["research_id"])
            if assignment is not None:
                variant_key, _bucket = assignment
                variant = next(
                    (item for item in experiment["variants"] if item["key"] == variant_key),
                    None,
                )
                if variant is not None:
                    resolved[flag["key"]] = FlagOut(
                        key=flag["key"],
                        enabled=_variant_enabled(variant, bool(flag["enabled"])),
                        variant=variant_key,
                        source="experiment",
                        experiment_key=experiment["key"],
                        rollout=int(flag["rollout"]),
                    )
                    continue
        resolved[flag["key"]] = FlagOut(
            key=flag["key"],
            enabled=bool(flag["enabled"]),
            variant=flag["default_variant"],
            source="flag",
            experiment_key=experiment["key"] if experiment else None,
            rollout=int(flag["rollout"]),
        )
    return resolved


def get_flags(
    conn: Connection,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
) -> tuple[str | None, dict[str, FlagOut]]:
    subject = resolve_subject(conn, auth, anonymous_id, create=False)
    return (subject["research_id"] if subject else None), resolve_flags(conn, subject)


def record_exposure(
    conn: Connection, payload: ExposureIn, auth: AuthContext | None
) -> ExposureOut:
    subject = resolve_subject(conn, auth, payload.anonymous_id, create=False)
    if subject is None:
        return ExposureOut(recorded=False, reason="no_research_subject")
    if _current_status(conn, subject["id"]) != "opted_in":
        return ExposureOut(
            recorded=False, reason="not_consented", research_id=subject["research_id"]
        )

    flag = _one(
        conn,
        "SELECT key, experiment_key FROM research.feature_flags WHERE key = :key",
        {"key": payload.flag_key},
    )
    if flag is None:
        raise HTTPException(status_code=404, detail="feature flag not found")
    if not flag["experiment_key"]:
        return ExposureOut(
            recorded=False,
            reason="no_experiment",
            research_id=subject["research_id"],
        )
    experiment = _experiment(conn, flag["experiment_key"])
    if experiment is None or experiment["status"] != "running":
        return ExposureOut(
            recorded=False,
            reason="experiment_not_running",
            research_id=subject["research_id"],
            experiment_key=flag["experiment_key"],
        )
    assignment = _assign(experiment, subject["research_id"])
    if assignment is None:
        return ExposureOut(
            recorded=False,
            reason="not_in_traffic",
            research_id=subject["research_id"],
            experiment_key=experiment["key"],
        )
    variant_key, bucket = assignment
    conn.execute(
        text(
            """
            INSERT INTO research.assignments
                (experiment_id, research_id, variant_key, bucket)
            VALUES (:eid, :rid, :variant, :bucket)
            ON CONFLICT (experiment_id, research_id) DO NOTHING
            """
        ),
        {
            "eid": experiment["id"],
            "rid": subject["research_id"],
            "variant": variant_key,
            "bucket": bucket,
        },
    )
    inserted = _one(
        conn,
        """
        INSERT INTO research.exposures
            (experiment_id, research_id, variant_key, surface, client_event_id, metadata)
        VALUES (:eid, :rid, :variant, :surface, :client_event_id, CAST(:metadata AS jsonb))
        ON CONFLICT (experiment_id, client_event_id) DO NOTHING
        RETURNING id
        """,
        {
            "eid": experiment["id"],
            "rid": subject["research_id"],
            "variant": variant_key,
            "surface": payload.surface,
            "client_event_id": payload.client_event_id,
            "metadata": _json(payload.metadata),
        },
    )
    conn.commit()
    return ExposureOut(
        recorded=inserted is not None,
        reason="recorded" if inserted else "duplicate",
        research_id=subject["research_id"],
        experiment_key=experiment["key"],
        variant=variant_key,
    )


def _flag_admin_row(conn: Connection, key: str) -> dict | None:
    row = _one(
        conn,
        """
        SELECT f.key, f.description, f.enabled, f.rollout, f.experiment_key,
               f.default_variant, f.updated_by, f.updated_at,
               COALESCE(e.status, 'missing') AS experiment_status
        FROM research.feature_flags f
        LEFT JOIN research.experiments e ON e.key = f.experiment_key
        WHERE f.key = :key
        """,
        {"key": key},
    )
    if row is None:
        return None
    row["source"] = "experiment" if row.pop("experiment_status") == "running" else "flag"
    row["variant"] = row["default_variant"]
    return row


def list_admin_flags(conn: Connection) -> list[FlagAdminOut]:
    keys = [
        row["key"]
        for row in _all(conn, "SELECT key FROM research.feature_flags ORDER BY key")
    ]
    return [FlagAdminOut(**_flag_admin_row(conn, key)) for key in keys]  # type: ignore[arg-type]


def update_flag(conn: Connection, key: str, payload: FlagUpdate) -> FlagAdminOut:
    if _one(conn, "SELECT 1 AS ok FROM research.feature_flags WHERE key = :key", {"key": key}) is None:
        raise HTTPException(status_code=404, detail="feature flag not found")
    if payload.experiment_key is not None:
        if _one(
            conn,
            "SELECT 1 AS ok FROM research.experiments WHERE key = :key",
            {"key": payload.experiment_key},
        ) is None:
            raise HTTPException(status_code=422, detail="experiment_key does not exist")
    sets = ["updated_by = :updated_by", "updated_at = now()"]
    params: dict[str, Any] = {"key": key, "updated_by": payload.updated_by}
    for column in ("enabled", "rollout", "default_variant", "experiment_key"):
        value = getattr(payload, column)
        if value is not None:
            sets.append(f"{column} = :{column}")
            params[column] = value
    conn.execute(
        text(f"UPDATE research.feature_flags SET {', '.join(sets)} WHERE key = :key"), params
    )
    conn.commit()
    return FlagAdminOut(**_flag_admin_row(conn, key))  # type: ignore[arg-type]


def _experiment_out(conn: Connection, row: dict) -> ExperimentOut:
    experiment = _experiment(conn, row["key"])
    assert experiment is not None
    exposures = {
        str(item["variant_key"]): int(item["count"])
        for item in _all(
            conn,
            "SELECT variant_key, count(*) AS count FROM research.exposures "
            "WHERE experiment_id = :eid GROUP BY variant_key",
            {"eid": experiment["id"]},
        )
    }
    assignments = _one(
        conn,
        "SELECT count(*) AS count FROM research.assignments WHERE experiment_id = :eid",
        {"eid": experiment["id"]},
    )
    return ExperimentOut(
        key=experiment["key"],
        name=experiment["name"],
        description=experiment["description"],
        module=experiment["module"],
        status=experiment["status"],
        hypothesis=experiment["hypothesis"],
        primary_metric=experiment["primary_metric"],
        guardrail_metrics=list(experiment["guardrail_metrics"]),
        salt=experiment["salt"],
        traffic_fraction=float(experiment["traffic_fraction"]),
        stop_reason=experiment["stop_reason"],
        variants=[
            {
                "key": variant["key"],
                "name": variant["name"],
                "weight": int(variant["weight"]),
                "payload": variant["payload"],
            }
            for variant in experiment["variants"]
        ],
        exposure_counts=exposures,
        assignment_count=int(assignments["count"]) if assignments else 0,
        start_at=experiment["start_at"],
        end_at=experiment["end_at"],
    )


def list_experiments(conn: Connection) -> list[ExperimentOut]:
    rows = _all(
        conn,
        "SELECT key FROM research.experiments ORDER BY created_at, key",
    )
    return [_experiment_out(conn, row) for row in rows]


def update_experiment(
    conn: Connection, key: str, payload: ExperimentUpdate
) -> ExperimentOut:
    experiment = _experiment(conn, key)
    if experiment is None:
        raise HTTPException(status_code=404, detail="experiment not found")
    sets = ["updated_at = now()"]
    params: dict[str, Any] = {"key": key}
    if payload.status is not None:
        sets.append("status = :status")
        params["status"] = payload.status
        if payload.status == "running" and experiment["start_at"] is None:
            sets.append("start_at = now()")
        if payload.status in {"stopped", "completed"}:
            sets.append("end_at = now()")
    if payload.stop_reason is not None:
        sets.append("stop_reason = :stop_reason")
        params["stop_reason"] = payload.stop_reason
    if payload.traffic_fraction is not None:
        sets.append("traffic_fraction = :traffic_fraction")
        params["traffic_fraction"] = payload.traffic_fraction
    conn.execute(
        text(f"UPDATE research.experiments SET {', '.join(sets)} WHERE key = :key"), params
    )
    conn.commit()
    return _experiment_out(conn, {"key": key})


# ---------------------------------------------------------------------------
# Metric dictionary and snapshots
# ---------------------------------------------------------------------------


def list_metrics(conn: Connection) -> list[MetricOut]:
    rows = _all(
        conn,
        """
        SELECT key, name, description, module, kind, formula, numerator, denominator,
               observation_window AS window, missing_policy, unit, direction, version,
               owner, status, sql
        FROM research.metric_definitions
        ORDER BY CASE kind WHEN 'north_star' THEN 0 WHEN 'module' THEN 1 ELSE 2 END,
                 module, key
        """,
    )
    return [MetricOut(**row) for row in rows]


def compute_snapshots(conn: Connection, period: str, period_start: date, keys: list[str]) -> list[dict]:
    if keys:
        metrics = _all(
            conn,
            """
            SELECT key, module, sql FROM research.metric_definitions
            WHERE key = ANY(:keys) AND sql IS NOT NULL
            """,
            {"keys": keys},
        )
    else:
        metrics = _all(
            conn,
            """
            SELECT key, module, sql FROM research.metric_definitions
            WHERE status = 'active' AND sql IS NOT NULL
            ORDER BY key
            """,
        )
    start = datetime.combine(period_start, time.min, tzinfo=UTC)
    end = start + timedelta(days=1 if period == "daily" else 7)
    results: list[dict] = []
    for metric in metrics:
        try:
            with conn.begin_nested():
                row = conn.execute(
                    text(metric["sql"]), {"start": start, "end": end}
                ).mappings().first()
                if row is None:
                    raise ValueError("metric query returned no row")
                sample_size = int(row.get("sample_size") or 0)
                value = row.get("value")
                status = "insufficient_data" if sample_size == 0 or value is None else "ok"
                snapshot = _one(
                    conn,
                    """
                    INSERT INTO research.metric_snapshots
                        (metric_key, period, period_start, module, value, numerator,
                         denominator, sample_size, ci_low, ci_high, status, dimensions)
                    VALUES
                        (:metric_key, :period, :period_start, :module, :value, :numerator,
                         :denominator, :sample_size, :ci_low, :ci_high, :status,
                         CAST(:dimensions AS jsonb))
                    ON CONFLICT (metric_key, period, period_start, module, dimension_key)
                    DO UPDATE SET value = EXCLUDED.value, numerator = EXCLUDED.numerator,
                                  denominator = EXCLUDED.denominator,
                                  sample_size = EXCLUDED.sample_size,
                                  ci_low = EXCLUDED.ci_low, ci_high = EXCLUDED.ci_high,
                                  status = EXCLUDED.status, computed_at = now()
                    RETURNING id, metric_key, period, period_start, module, dimension_key,
                              value, numerator, denominator, sample_size, ci_low, ci_high,
                              ci_method, status, dimensions, computed_at
                    """,
                    {
                        "metric_key": metric["key"],
                        "period": period,
                        "period_start": period_start,
                        "module": metric["module"],
                        "value": value,
                        "numerator": row.get("numerator"),
                        "denominator": row.get("denominator"),
                        "sample_size": sample_size,
                        "ci_low": row.get("ci_low"),
                        "ci_high": row.get("ci_high"),
                        "status": status,
                        "dimensions": _json({}),
                    },
                )
                assert snapshot is not None
                results.append(
                    {
                        "metric_key": metric["key"],
                        "status": status,
                        "value": _num(snapshot["value"]),
                        "sample_size": int(snapshot["sample_size"]),
                    }
                )
        except Exception as exc:  # noqa: BLE001 - one bad definition must not hide the rest
            results.append(
                {"metric_key": metric["key"], "status": "error", "error": str(exc)[:300]}
            )
    conn.commit()
    return results


def list_snapshots(
    conn: Connection, metric_key: str | None, period: str | None, limit: int
) -> list[SnapshotOut]:
    clauses = ["1 = 1"]
    params: dict[str, Any] = {"limit": limit}
    if metric_key:
        clauses.append("s.metric_key = :metric_key")
        params["metric_key"] = metric_key
    if period:
        clauses.append("s.period = :period")
        params["period"] = period
    rows = _all(
        conn,
        f"""
        SELECT s.id, s.metric_key, s.period, s.period_start, s.module, s.dimension_key,
               s.value, s.numerator, s.denominator, s.sample_size, s.ci_low, s.ci_high,
               s.ci_method, s.status, s.dimensions, s.computed_at
        FROM research.metric_snapshots s
        WHERE {' AND '.join(clauses)}
        ORDER BY s.period_start DESC, s.metric_key
        LIMIT :limit
        """,
        params,
    )
    return [SnapshotOut(**{**row, "value": _num(row["value"]), "numerator": _num(row["numerator"]),
                           "denominator": _num(row["denominator"]), "ci_low": _num(row["ci_low"]),
                           "ci_high": _num(row["ci_high"])}) for row in rows]


def create_snapshot(conn: Connection, payload: SnapshotIn) -> SnapshotOut:
    metric = _one(
        conn,
        "SELECT module FROM research.metric_definitions WHERE key = :key",
        {"key": payload.metric_key},
    )
    if metric is None:
        raise HTTPException(status_code=422, detail="metric_key does not exist")
    module = payload.module or metric["module"]
    row = _one(
        conn,
        """
        INSERT INTO research.metric_snapshots
            (metric_key, period, period_start, module, dimension_key, value, numerator,
             denominator, sample_size, ci_low, ci_high, ci_method, status, dimensions)
        VALUES
            (:metric_key, :period, :period_start, :module, :dimension_key, :value, :numerator,
             :denominator, :sample_size, :ci_low, :ci_high, :ci_method, :status,
             CAST(:dimensions AS jsonb))
        ON CONFLICT (metric_key, period, period_start, module, dimension_key)
        DO UPDATE SET value = EXCLUDED.value, numerator = EXCLUDED.numerator,
                      denominator = EXCLUDED.denominator, sample_size = EXCLUDED.sample_size,
                      ci_low = EXCLUDED.ci_low, ci_high = EXCLUDED.ci_high,
                      ci_method = EXCLUDED.ci_method, status = EXCLUDED.status,
                      dimensions = EXCLUDED.dimensions, computed_at = now()
        RETURNING id, metric_key, period, period_start, module, dimension_key, value,
                  numerator, denominator, sample_size, ci_low, ci_high, ci_method,
                  status, dimensions, computed_at
        """,
        {
            **payload.model_dump(),
            "module": module,
            "dimensions": _json(payload.dimensions),
        },
    )
    conn.commit()
    assert row is not None
    return SnapshotOut(**row)


# ---------------------------------------------------------------------------
# Assessments and outcomes
# ---------------------------------------------------------------------------


def _subject_payload(
    conn: Connection,
    auth: AuthContext | None,
    research_id: str | None,
    anonymous_id: UUID | None,
) -> dict:
    if auth is None and anonymous_id is None:
        raise HTTPException(status_code=422, detail="anonymous_id is required")
    return require_subject(conn, auth, anonymous_id, research_id)


def _assessment_by_client(
    conn: Connection, research_id: str, client_assessment_id: str
) -> dict | None:
    return _one(
        conn,
        """
        SELECT id, research_id, module, kind, instrument, instrument_version, status,
               client_assessment_id, scheduled_for, started_at, completed_at, score,
               max_score, responses, metadata, created_at, updated_at
        FROM research.assessments
        WHERE research_id = :rid AND client_assessment_id = :cid
        """,
        {"rid": research_id, "cid": client_assessment_id},
    )


def create_assessment(
    conn: Connection, payload: AssessmentIn, auth: AuthContext | None
) -> AssessmentOut:
    subject = _subject_payload(conn, auth, payload.research_id, payload.anonymous_id)
    existing = _assessment_by_client(conn, subject["research_id"], payload.client_assessment_id)
    if existing is not None:
        return AssessmentOut(**existing)
    row = _one(
        conn,
        """
        INSERT INTO research.assessments
            (research_id, module, kind, instrument, instrument_version, status,
             client_assessment_id, scheduled_for, metadata)
        VALUES
            (:rid, :module, :kind, :instrument, :instrument_version, 'scheduled',
             :client_assessment_id, :scheduled_for, CAST(:metadata AS jsonb))
        RETURNING id, research_id, module, kind, instrument, instrument_version, status,
                  client_assessment_id, scheduled_for, started_at, completed_at, score,
                  max_score, responses, metadata, created_at, updated_at
        """,
        {
            "rid": subject["research_id"],
            "module": payload.module,
            "kind": payload.kind,
            "instrument": payload.instrument,
            "instrument_version": payload.instrument_version,
            "client_assessment_id": payload.client_assessment_id,
            "scheduled_for": payload.scheduled_for,
            "metadata": _json(payload.metadata),
        },
    )
    conn.commit()
    assert row is not None
    return AssessmentOut(**row)


def update_assessment(
    conn: Connection,
    assessment_id: UUID,
    payload: AssessmentPatch,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
    research_id: str | None,
) -> AssessmentOut:
    subject = _subject_payload(conn, auth, research_id, anonymous_id)
    row = _one(
        conn,
        "SELECT id, research_id FROM research.assessments "
        "WHERE id = :aid AND research_id = :rid",
        {"aid": assessment_id, "rid": subject["research_id"]},
    )
    if row is None:
        raise HTTPException(status_code=404, detail="assessment not found")
    sets: list[str] = ["updated_at = now()"]
    params: dict[str, Any] = {"aid": assessment_id}
    for column in ("status", "started_at", "completed_at", "score", "max_score"):
        value = getattr(payload, column)
        if value is not None:
            sets.append(f"{column} = :{column}")
            params[column] = value
    if payload.responses is not None:
        sets.append("responses = CAST(:responses AS jsonb)")
        params["responses"] = _json(payload.responses)
    if payload.status == "completed" and payload.completed_at is None:
        sets.append("completed_at = COALESCE(completed_at, now())")
    conn.execute(
        text(f"UPDATE research.assessments SET {', '.join(sets)} WHERE id = :aid"), params
    )
    conn.commit()
    updated = _one(
        conn,
        """
        SELECT id, research_id, module, kind, instrument, instrument_version, status,
               client_assessment_id, scheduled_for, started_at, completed_at, score,
               max_score, responses, metadata, created_at, updated_at
        FROM research.assessments WHERE id = :aid
        """,
        {"aid": assessment_id},
    )
    assert updated is not None
    return AssessmentOut(**updated)


def list_assessments(
    conn: Connection,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
    research_id: str | None,
    limit: int,
) -> list[AssessmentOut]:
    subject = _subject_payload(conn, auth, research_id, anonymous_id)
    rows = _all(
        conn,
        """
        SELECT id, research_id, module, kind, instrument, instrument_version, status,
               client_assessment_id, scheduled_for, started_at, completed_at, score,
               max_score, responses, metadata, created_at, updated_at
        FROM research.assessments
        WHERE research_id = :rid
        ORDER BY created_at DESC
        LIMIT :limit
        """,
        {"rid": subject["research_id"], "limit": limit},
    )
    return [AssessmentOut(**row) for row in rows]


def create_outcome(conn: Connection, payload: OutcomeIn, auth: AuthContext | None) -> OutcomeOut:
    subject = _subject_payload(conn, auth, payload.research_id, payload.anonymous_id)
    if payload.assessment_id is not None:
        owned = _one(
            conn,
            "SELECT 1 AS ok FROM research.assessments WHERE id = :aid AND research_id = :rid",
            {"aid": payload.assessment_id, "rid": subject["research_id"]},
        )
        if owned is None:
            raise HTTPException(status_code=422, detail="assessment does not belong to subject")
    if _one(
        conn,
        "SELECT 1 AS ok FROM research.metric_definitions WHERE key = :key",
        {"key": payload.metric_key},
    ) is None:
        raise HTTPException(status_code=422, detail="metric_key does not exist")
    row = _one(
        conn,
        """
        INSERT INTO research.outcomes
            (research_id, assessment_id, module, metric_key, value, unit,
             window_start, window_end, observed_at, source, metadata)
        VALUES
            (:rid, :assessment_id, :module, :metric_key, :value, :unit,
             :window_start, :window_end, COALESCE(:observed_at, now()), :source,
             CAST(:metadata AS jsonb))
        RETURNING id, research_id, assessment_id, module, metric_key, value, unit,
                  window_start, window_end, observed_at, source, metadata, created_at
        """,
        {
            "rid": subject["research_id"],
            "assessment_id": payload.assessment_id,
            "module": payload.module,
            "metric_key": payload.metric_key,
            "value": payload.value,
            "unit": payload.unit,
            "window_start": payload.window_start,
            "window_end": payload.window_end,
            "observed_at": payload.observed_at,
            "source": payload.source,
            "metadata": _json(payload.metadata),
        },
    )
    conn.commit()
    assert row is not None
    return OutcomeOut(**{**row, "value": float(row["value"])})


def list_outcomes(
    conn: Connection,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
    research_id: str | None,
    limit: int,
) -> list[OutcomeOut]:
    subject = _subject_payload(conn, auth, research_id, anonymous_id)
    rows = _all(
        conn,
        """
        SELECT id, research_id, assessment_id, module, metric_key, value, unit,
               window_start, window_end, observed_at, source, metadata, created_at
        FROM research.outcomes
        WHERE research_id = :rid
        ORDER BY observed_at DESC
        LIMIT :limit
        """,
        {"rid": subject["research_id"], "limit": limit},
    )
    return [OutcomeOut(**{**row, "value": float(row["value"])}) for row in rows]


# ---------------------------------------------------------------------------
# Findings and exports
# ---------------------------------------------------------------------------


def list_findings(conn: Connection, status: str | None) -> list[FindingOut]:
    clause = "WHERE status = :status" if status else ""
    rows = _all(
        conn,
        f"""
        SELECT id, finding_key, title, conclusion, effect_size, effect_metric,
               sample_size, ci_low, ci_high, boundaries, citations, experiment_key,
               status, owner, created_at, updated_at
        FROM research.findings
        {clause}
        ORDER BY updated_at DESC, finding_key
        """,
        {"status": status} if status else {},
    )
    return [FindingOut(**row) for row in rows]


def create_finding(conn: Connection, payload: FindingIn) -> FindingOut:
    if payload.effect_metric is not None and _one(
        conn,
        "SELECT 1 AS ok FROM research.metric_definitions WHERE key = :key",
        {"key": payload.effect_metric},
    ) is None:
        raise HTTPException(status_code=422, detail="effect_metric does not exist")
    existing = _one(
        conn,
        "SELECT 1 AS ok FROM research.findings WHERE finding_key = :key",
        {"key": payload.finding_key},
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="finding_key already exists")
    row = _one(
        conn,
        """
        INSERT INTO research.findings
            (finding_key, title, conclusion, effect_size, effect_metric, sample_size,
             ci_low, ci_high, boundaries, citations, experiment_key, status, owner)
        VALUES
            (:finding_key, :title, :conclusion, :effect_size, :effect_metric, :sample_size,
             :ci_low, :ci_high, :boundaries, CAST(:citations AS jsonb), :experiment_key,
             :status, :owner)
        RETURNING id, finding_key, title, conclusion, effect_size, effect_metric,
                  sample_size, ci_low, ci_high, boundaries, citations, experiment_key,
                  status, owner, created_at, updated_at
        """,
        {**payload.model_dump(), "citations": _json(payload.citations)},
    )
    conn.commit()
    assert row is not None
    return FindingOut(**row)


def update_finding(conn: Connection, finding_key: str, payload: FindingPatch) -> FindingOut:
    if _one(
        conn, "SELECT 1 AS ok FROM research.findings WHERE finding_key = :key", {"key": finding_key}
    ) is None:
        raise HTTPException(status_code=404, detail="finding not found")
    sets = ["updated_at = now()"]
    params: dict[str, Any] = {"key": finding_key}
    data = payload.model_dump(exclude_unset=True)
    for column in ("title", "conclusion", "effect_size", "sample_size", "ci_low", "ci_high",
                   "boundaries", "status"):
        if column in data:
            sets.append(f"{column} = :{column}")
            params[column] = data[column]
    if "citations" in data and data["citations"] is not None:
        sets.append("citations = CAST(:citations AS jsonb)")
        params["citations"] = _json(data["citations"])
    conn.execute(
        text(f"UPDATE research.findings SET {', '.join(sets)} WHERE finding_key = :key"), params
    )
    conn.commit()
    row = _one(
        conn,
        """
        SELECT id, finding_key, title, conclusion, effect_size, effect_metric,
               sample_size, ci_low, ci_high, boundaries, citations, experiment_key,
               status, owner, created_at, updated_at
        FROM research.findings WHERE finding_key = :key
        """,
        {"key": finding_key},
    )
    assert row is not None
    return FindingOut(**row)


def list_exports(conn: Connection, limit: int) -> list[dict]:
    return _all(
        conn,
        """
        SELECT export_key, kind, start_date, end_date, modules, row_count, path,
               sha256, duckdb_view, masked, status, created_by, created_at, completed_at
        FROM research.data_exports
        ORDER BY created_at DESC
        LIMIT :limit
        """,
        {"limit": limit},
    )


# ---------------------------------------------------------------------------
# Dashboard aggregates
# ---------------------------------------------------------------------------


def overview(conn: Connection, days: int) -> dict:
    start = _now() - timedelta(days=days)
    event_volume = _all(
        conn,
        """
        SELECT day, module_id, SUM(events)::int AS events
        FROM research.daily_event_volume
        WHERE day >= :start
        GROUP BY day, module_id
        ORDER BY day DESC, module_id
        """,
        {"start": start.date()},
    )
    module_usage = _all(
        conn,
        """
        SELECT 'listening' AS module, count(*)::int AS sessions,
               count(DISTINCT research_id)::int AS subjects
        FROM listening.sessions WHERE created_at >= :start
        UNION ALL
        SELECT 'speaking', count(*), count(DISTINCT research_id) FROM speaking.sessions
        WHERE created_at >= :start
        UNION ALL
        SELECT 'speaking_attempts', count(*), count(DISTINCT research_id) FROM speaking.attempts
        WHERE created_at >= :start
        UNION ALL
        SELECT 'reading', count(*), count(DISTINCT research_id) FROM reading.sessions
        WHERE created_at >= :start
        UNION ALL
        SELECT 'writing', count(*), count(DISTINCT research_id) FROM writing.submissions
        WHERE submitted_at >= :start
        ORDER BY module
        """,
        {"start": start},
    )
    checks = _all(
        conn,
        """
        SELECT DISTINCT ON (check_key, module)
               check_key, check_date, module, severity, status, observed, expected,
               details, run_at
        FROM research.data_quality_checks
        WHERE check_date >= :start
        ORDER BY check_key, module, check_date DESC, run_at DESC
        """,
        {"start": start.date()},
    )
    quality_summary = {"pass": 0, "warn": 0, "fail": 0}
    for check in checks:
        quality_summary[check["status"]] = quality_summary.get(check["status"], 0) + 1
    consent_rows = _all(
        conn,
        "SELECT action, count(*)::int AS count FROM research.current_consents "
        "WHERE action IN ('opt_in', 'opt_out', 'withdraw') GROUP BY action",
    )
    consent_counts = {row["action"]: int(row["count"]) for row in consent_rows}
    subjects = _one(
        conn, "SELECT count(*)::int AS count FROM research.subjects"
    )
    total_subjects = int(subjects["count"]) if subjects else 0
    consented = sum(consent_counts.values())
    exposures = _all(
        conn,
        """
        SELECT e.key AS experiment_key, x.variant_key, count(*)::int AS count
        FROM research.exposures x
        JOIN research.experiments e ON e.id = x.experiment_id
        WHERE x.occurred_at >= :start
        GROUP BY e.key, x.variant_key
        ORDER BY e.key, x.variant_key
        """,
        {"start": start},
    )
    metrics = _all(
        conn,
        """
        SELECT s.metric_key, d.name, d.unit, d.direction, s.period, s.period_start,
               s.module, s.value, s.sample_size, s.status, s.computed_at
        FROM research.metric_snapshots s
        JOIN research.metric_definitions d ON d.key = s.metric_key
        ORDER BY s.period_start DESC, s.metric_key
        LIMIT 24
        """,
    )
    experiments = [
        {
            "key": item.key,
            "name": item.name,
            "status": item.status,
            "module": item.module,
            "exposure_counts": item.exposure_counts,
            "assignment_count": item.assignment_count,
        }
        for item in list_experiments(conn)
    ]
    exports = list_exports(conn, 8)
    finding_rows = _all(
        conn,
        """
        SELECT status, count(*)::int AS count FROM research.findings GROUP BY status
        """,
    )
    published = _all(
        conn,
        """
        SELECT finding_key, title, conclusion, effect_size, sample_size, status, updated_at
        FROM research.findings WHERE status = 'published'
        ORDER BY updated_at DESC LIMIT 5
        """,
    )
    return {
        "days": days,
        "generated_at": _now(),
        "event_volume": event_volume,
        "module_usage": module_usage,
        "quality": {
            "checks": checks,
            "summary": quality_summary,
            "latest_run_at": max((check["run_at"] for check in checks), default=None),
        },
        "consent": {
            "subjects": total_subjects,
            "with_consent_record": consented,
            "opted_in": consent_counts.get("opt_in", 0),
            "opted_out": consent_counts.get("opt_out", 0),
            "withdrawn": consent_counts.get("withdraw", 0),
            "not_consented": max(total_subjects - consented, 0),
            "consent_rate": round(consent_counts.get("opt_in", 0) / consented, 4)
            if consented
            else None,
        },
        "exposures": exposures,
        "metrics": [
            {**row, "value": _num(row["value"])} for row in metrics
        ],
        "experiments": experiments,
        "exports": exports,
        "findings": {
            "by_status": {row["status"]: int(row["count"]) for row in finding_rows},
            "published": published,
        },
    }
