"""Speaking domain: shadowing prompts derived from verified sentence anchors.

The speaking MVP is intentionally read-only. Recording, scoring and
pronunciation events are already modelled (``speaking.sessions`` and
``core.pronunciation_events``) but upload/scoring endpoints arrive in phase 2.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class SpeakingPromptOut(BaseModel):
    id: UUID
    segment_id: UUID
    source_title: str
    text: str
    spoken_text: str | None
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    speaker: str
    level: str


class SpeakingSessionOut(BaseModel):
    id: UUID
    user_id: UUID
    segment_id: UUID | None
    mode: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    metrics: dict
