"""Append-only activity event ledger with module-scoped idempotency."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import text

from .content_registry import content_item_uuid

ActivityEventType = Literal[
    "subtitle_fold",
    "subtitle_layer",
    "subtitle_anchor_click",
    "subtitle_mode",
    "module_open",
    "speaking_practice_open",
    "speaking_target_select",
    "speaking_direction_change",
    "speaking_record_start",
    "speaking_record_stop",
    "speaking_attempt_scored",
    "speaking_self_assess",
    "speaking_compare_open",
    "speaking_feedback_action",
]


class ActivityEventIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=80)
    event_type: ActivityEventType
    schema_version: str = Field(default="2.0", min_length=1, max_length=16)
    client_ts: datetime | None = None
    experiment_id: str | None = Field(default=None, max_length=120)
    variant: str | None = Field(default=None, max_length=120)
    content_item_id: str | None = Field(default=None, max_length=120)
    annotation_id: str | None = Field(default=None, max_length=120)
    model_version: str | None = Field(default=None, max_length=120)
    payload: dict = Field(default_factory=dict)

    @field_validator("schema_version")
    @classmethod
    def _known_schema(cls, value: str) -> str:
        if value not in {"1.0", "2.0"}:
            raise ValueError("schema_version must be 1.0 or 2.0")
        return value

    @model_validator(mode="after")
    def _v2_requires_client_ts(self) -> ActivityEventIn:
        if self.schema_version == "2.0" and self.client_ts is None:
            raise ValueError("client_ts is required for event schema 2.0")
        return self


class ActivityEventBatchIn(BaseModel):
    session_id: UUID
    anonymous_id: UUID | None = None
    events: list[ActivityEventIn] = Field(min_length=1, max_length=100)


class ActivityEventBatchOut(BaseModel):
    accepted: int
    duplicates: int
    event_ids: list[UUID]


class ActivityEventSink:
    """Small PostgreSQL-backed event sink used by support modules."""

    def append(
        self,
        conn,
        module_id: str,
        batch: ActivityEventBatchIn,
        research_id: str | None = None,
    ) -> ActivityEventBatchOut:
        accepted = 0
        duplicates = 0
        event_ids: list[UUID] = []
        for event in batch.events:
            registry_id = content_item_uuid(
                conn,
                module=module_id,
                kind="activity_content",
                source_id=event.content_item_id,
            )
            row = conn.execute(
                text(
                    """
                    INSERT INTO core.activity_events
                        (schema_version, module_id, session_id, anonymous_id,
                         research_id, client_event_id, event_type, experiment_id, variant,
                         content_item_id, content_item_uuid, annotation_id,
                         model_version, client_ts, payload)
                    VALUES
                        (:schema_version, :module_id, :session_id, :anonymous_id,
                         :research_id, :client_event_id, :event_type, :experiment_id, :variant,
                         :content_item_id, :content_item_uuid, :annotation_id, :model_version,
                         :client_ts, CAST(:payload AS jsonb))
                    ON CONFLICT (module_id, session_id, client_event_id) DO NOTHING
                    RETURNING id
                    """
                ),
                {
                    "schema_version": event.schema_version,
                    "module_id": module_id,
                    "session_id": batch.session_id,
                    "anonymous_id": batch.anonymous_id,
                    "research_id": research_id,
                    "client_event_id": event.client_event_id,
                    "event_type": event.event_type,
                    "experiment_id": event.experiment_id,
                    "variant": event.variant,
                    "content_item_id": event.content_item_id,
                    "content_item_uuid": registry_id,
                    "annotation_id": event.annotation_id,
                    "model_version": event.model_version,
                    "client_ts": event.client_ts,
                    "payload": json.dumps(event.payload, ensure_ascii=False),
                },
            ).first()
            if row is None:
                duplicates += 1
                continue
            accepted += 1
            event_ids.append(row[0])
        record_ingest(conn, module_id, accepted, duplicates)
        conn.commit()
        return ActivityEventBatchOut(accepted=accepted, duplicates=duplicates, event_ids=event_ids)


def record_ingest(
    conn,
    module_id: str,
    accepted: int,
    duplicates: int,
    rejected: int = 0,
) -> None:
    """Persist per-day ingestion counters for the duplicate-rate quality check."""

    if not (accepted or duplicates or rejected):
        return
    conn.execute(
        text(
            """
            INSERT INTO research.ingest_counters (day, module_id, accepted, duplicates, rejected)
            VALUES (CURRENT_DATE, :module_id, :accepted, :duplicates, :rejected)
            ON CONFLICT (day, module_id)
            DO UPDATE SET accepted = research.ingest_counters.accepted + EXCLUDED.accepted,
                          duplicates = research.ingest_counters.duplicates + EXCLUDED.duplicates,
                          rejected = research.ingest_counters.rejected + EXCLUDED.rejected,
                          updated_at = now()
            """
        ),
        {
            "module_id": module_id,
            "accepted": accepted,
            "duplicates": duplicates,
            "rejected": rejected,
        },
    )
