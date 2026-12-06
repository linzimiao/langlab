"""Writing domain SQL."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

from .schemas import WritingPromptOut


def list_prompts(conn: Connection, limit: int = 20) -> list[WritingPromptOut]:
    rows = conn.execute(
        text(
            """
            SELECT id, title, prompt, genre, level, source_segment_id, rubric, created_at
            FROM writing.prompts
            WHERE status = 'published'
            ORDER BY created_at DESC
            LIMIT :limit
            """
        ),
        {"limit": limit},
    )
    return [WritingPromptOut(**dict(row._mapping)) for row in rows]
