"""Append-only activity event ledger with module-scoped idempotency."""

from __future__ import annotations

import json
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import text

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
    schema_version: str = Field(default="1.0", min_length=1, max_length=16)
    experiment_id: str | None = Field(default=None, max_length=120)
    variant: str | None = Field(default=None, max_length=120)
    content_item_id: str | None = Field(default=None, max_length=120)
    annotation_id: str | None = Field(default=None, max_length=120)
    model_version: str | None = Field(default=None, max_length=120)
    payload: dict = Field(default_factory=dict)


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

    def append(self, conn, module_id: str, batch: ActivityEventBatchIn) -> ActivityEventBatchOut:
        accepted = 0
        duplicates = 0
        event_ids: list[UUID] = []
        for event in batch.events:
            row = conn.execute(
                text(
                    """
                    INSERT INTO core.activity_events
                        (schema_version, module_id, session_id, anonymous_id,
                         client_event_id, event_type, experiment_id, variant,
                         content_item_id, annotation_id, model_version, payload)
                    VALUES
                        (:schema_version, :module_id, :session_id, :anonymous_id,
                         :client_event_id, :event_type, :experiment_id, :variant,
                         :content_item_id, :annotation_id, :model_version,
                         CAST(:payload AS jsonb))
                    ON CONFLICT (module_id, session_id, client_event_id) DO NOTHING
                    RETURNING id
                    """
                ),
                {
                    "schema_version": event.schema_version,
                    "module_id": module_id,
                    "session_id": batch.session_id,
                    "anonymous_id": batch.anonymous_id,
                    "client_event_id": event.client_event_id,
                    "event_type": event.event_type,
                    "experiment_id": event.experiment_id,
                    "variant": event.variant,
                    "content_item_id": event.content_item_id,
                    "annotation_id": event.annotation_id,
                    "model_version": event.model_version,
                    "payload": json.dumps(event.payload, ensure_ascii=False),
                },
            ).first()
            if row is None:
                duplicates += 1
                continue
            accepted += 1
            event_ids.append(row[0])
        conn.commit()
        return ActivityEventBatchOut(accepted=accepted, duplicates=duplicates, event_ids=event_ids)
