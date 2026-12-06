"""Reading domain: published passages over the same source material."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class PassageOut(BaseModel):
    id: UUID
    segment_id: UUID | None
    title: str
    body: str
    language: str
    level: str | None
    source: str
    created_at: datetime
