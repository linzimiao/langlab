"""Writing domain: prompts and submissions."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class WritingPromptOut(BaseModel):
    id: UUID
    title: str
    prompt: str
    genre: str
    level: str | None
    source_segment_id: UUID | None
    rubric: dict
    created_at: datetime
