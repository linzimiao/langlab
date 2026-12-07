"""Dual-write new listening events into the unified research envelope.

``listening.events`` stays the authoritative module table.  Every accepted
event written by the 2B path also appends one row to ``core.activity_events`` in
the same transaction.  The mirror runs inside a SAVEPOINT so an envelope
failure cannot roll back the primary module event; the failure is logged and
left for ``scripts/reconcile_activity_events.py`` to surface.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from .content_registry import content_item_uuid

logger = logging.getLogger(__name__)

ENVELOPE_SCHEMA_VERSION = "1.0"
MODULE_ID = "listening"


def _as_uuid(value: str | UUID | None) -> UUID | None:
    if value is None:
        return None
    return value if isinstance(value, UUID) else UUID(str(value))


def _listening_context(
    *,
    level: str | None,
    position_ms: int | None,
    start_ms: int | None,
    end_ms: int | None,
    playback_rate: float | None,
    loop_count: int | None,
    subtitle_mode: str | None,
    level_mode: str | None,
    reason_code: str | None,
) -> dict[str, Any]:
    fields = {
        "level": level,
        "position_ms": position_ms,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "playback_rate": float(playback_rate) if playback_rate is not None else None,
        "loop_count": loop_count,
        "subtitle_mode": subtitle_mode,
        "level_mode": level_mode,
        "reason_code": reason_code,
    }
    return {key: value for key, value in fields.items() if value is not None}


def mirror_listening_event(
    conn: Connection,
    *,
    session_id: UUID,
    anonymous_id: str | UUID | None,
    client_event_id: str,
    event_type: str,
    segment_id: UUID | None,
    alignment_unit_id: UUID | None,
    content_version_id: UUID | None,
    research_id: str | None,
    client_ts: datetime | None,
    payload: dict[str, Any],
    level: str | None,
    position_ms: int | None,
    start_ms: int | None,
    end_ms: int | None,
    playback_rate: float | None,
    loop_count: int | None,
    subtitle_mode: str | None,
    level_mode: str | None,
    reason_code: str | None,
) -> UUID | None:
    """Append the envelope copy; return its id or ``None`` on mirror failure."""

    envelope_payload = dict(payload or {})
    envelope_payload["listening"] = _listening_context(
        level=level,
        position_ms=position_ms,
        start_ms=start_ms,
        end_ms=end_ms,
        playback_rate=playback_rate,
        loop_count=loop_count,
        subtitle_mode=subtitle_mode,
        level_mode=level_mode,
        reason_code=reason_code,
    )
    try:
        with conn.begin_nested():
            registry_id = content_item_uuid(
                conn,
                module=MODULE_ID,
                kind="segment",
                source_id=str(segment_id) if segment_id is not None else None,
            )
            row = conn.execute(
                text(
                    """
                    INSERT INTO core.activity_events
                        (schema_version, module_id, session_id, anonymous_id,
                         research_id, client_event_id, event_type, experiment_id, variant,
                         content_item_id, content_item_uuid, annotation_id,
                         content_version_id, model_version, client_ts, payload)
                    VALUES
                        (:schema_version, :module_id, :session_id, :anonymous_id,
                         :research_id, :client_event_id, :event_type, NULL, NULL,
                         :content_item_id, :content_item_uuid, :annotation_id,
                         :content_version_id, NULL, :client_ts, CAST(:payload AS jsonb))
                    ON CONFLICT (module_id, session_id, client_event_id) DO NOTHING
                    RETURNING id
                    """
                ),
                {
                    "schema_version": ENVELOPE_SCHEMA_VERSION,
                    "module_id": MODULE_ID,
                    "session_id": session_id,
                    "anonymous_id": _as_uuid(anonymous_id),
                    "research_id": research_id,
                    "client_event_id": client_event_id,
                    "event_type": event_type,
                    "content_item_id": str(segment_id) if segment_id is not None else None,
                    "content_item_uuid": registry_id,
                    "annotation_id": (
                        str(alignment_unit_id) if alignment_unit_id is not None else None
                    ),
                    "content_version_id": content_version_id,
                    "client_ts": client_ts,
                    "payload": json.dumps(envelope_payload, ensure_ascii=False),
                },
            ).first()
    except Exception:
        logger.exception(
            "activity envelope mirror failed: session=%s client_event_id=%s event_type=%s",
            session_id,
            client_event_id,
            event_type,
        )
        return None
    return row[0] if row is not None else None


_MIRRORED_PREDICATE = """
    ae.event_type IS NOT DISTINCT FROM le.event_type
    AND ae.research_id IS NOT DISTINCT FROM le.research_id
    AND ae.content_item_id IS NOT DISTINCT FROM le.segment_id::text
    AND ae.content_version_id IS NOT DISTINCT FROM le.content_version_id
    AND ae.annotation_id IS NOT DISTINCT FROM le.alignment_unit_id::text
    AND ae.client_ts IS NOT DISTINCT FROM le.client_ts
    AND (
        le.segment_id IS NULL
        OR EXISTS (
            SELECT 1 FROM core.content_items ci
            WHERE ci.id = ae.content_item_uuid
              AND ci.module = 'listening'
              AND ci.kind = 'segment'
              AND ci.source_id = le.segment_id::text
        )
    )
"""


def reconcile_listening(conn: Connection, sample_limit: int = 20) -> dict[str, Any]:
    """Compare ``envelope_version = 1`` rows with their core mirror copies."""

    def _count(sql: str) -> int:
        return int(conn.execute(text(sql)).scalar_one())

    missing_count = _count(
        """
        SELECT count(*)
        FROM listening.events le
        LEFT JOIN core.activity_events ae
          ON ae.module_id = 'listening'
         AND ae.session_id = le.session_id
         AND ae.client_event_id = le.client_event_id
        WHERE le.envelope_version = 1 AND ae.id IS NULL
        """
    )
    missing = conn.execute(
        text(
            """
            SELECT le.session_id, le.client_event_id, le.event_type, le.seq
            FROM listening.events le
            LEFT JOIN core.activity_events ae
              ON ae.module_id = 'listening'
             AND ae.session_id = le.session_id
             AND ae.client_event_id = le.client_event_id
            WHERE le.envelope_version = 1 AND ae.id IS NULL
            ORDER BY le.seq
            LIMIT :limit
            """
        ),
        {"limit": sample_limit},
    ).mappings()

    mismatched_count = _count(
        f"""
        SELECT count(*)
        FROM listening.events le
        JOIN core.activity_events ae
          ON ae.module_id = 'listening'
         AND ae.session_id = le.session_id
         AND ae.client_event_id = le.client_event_id
        WHERE le.envelope_version = 1 AND NOT ({_MIRRORED_PREDICATE})
        """
    )
    mismatched = conn.execute(
        text(
            f"""
            SELECT le.session_id, le.client_event_id, le.event_type,
                   ae.event_type AS core_event_type,
                   le.research_id, ae.research_id AS core_research_id,
                   le.segment_id, ae.content_item_id AS core_content_item_id,
                   le.content_version_id, ae.content_version_id AS core_content_version_id,
                   le.alignment_unit_id, ae.annotation_id AS core_annotation_id
            FROM listening.events le
            JOIN core.activity_events ae
              ON ae.module_id = 'listening'
             AND ae.session_id = le.session_id
             AND ae.client_event_id = le.client_event_id
            WHERE le.envelope_version = 1 AND NOT ({_MIRRORED_PREDICATE})
            ORDER BY le.seq
            LIMIT :limit
            """
        ),
        {"limit": sample_limit},
    ).mappings()

    core_only_count = _count(
        """
        SELECT count(*)
        FROM core.activity_events ae
        LEFT JOIN listening.events le
          ON le.session_id = ae.session_id
         AND le.client_event_id = ae.client_event_id
        WHERE ae.module_id = 'listening' AND le.id IS NULL
        """
    )
    core_only = conn.execute(
        text(
            """
            SELECT ae.id, ae.session_id, ae.client_event_id, ae.event_type, ae.created_at
            FROM core.activity_events ae
            LEFT JOIN listening.events le
              ON le.session_id = ae.session_id
             AND le.client_event_id = ae.client_event_id
            WHERE ae.module_id = 'listening' AND le.id IS NULL
            ORDER BY ae.created_at
            LIMIT :limit
            """
        ),
        {"limit": sample_limit},
    ).mappings()

    new_events = _count(
        "SELECT count(*) FROM listening.events WHERE envelope_version = 1"
    )
    historical = _count(
        "SELECT count(*) FROM listening.events WHERE envelope_version IS NULL"
    )
    core_total = _count(
        "SELECT count(*) FROM core.activity_events WHERE module_id = 'listening'"
    )

    def _samples(rows) -> list[dict[str, Any]]:
        return [
            {
                key: (value.isoformat() if hasattr(value, "isoformat") else str(value))
                for key, value in dict(row).items()
            }
            for row in rows
        ]

    diff = missing_count + mismatched_count + core_only_count
    return {
        "ok": diff == 0,
        "new_listening_events": new_events,
        "mirrored_listening_events": new_events - missing_count,
        "historical_unmirrored_events": historical,
        "core_listening_events": core_total,
        "missing": {"count": missing_count, "samples": _samples(missing)},
        "mismatched": {"count": mismatched_count, "samples": _samples(mismatched)},
        "core_only": {"count": core_only_count, "samples": _samples(core_only)},
        "diff": diff,
    }
