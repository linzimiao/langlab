"""Reading domain SQL."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

from .schemas import PassageOut


def list_passages(conn: Connection, limit: int = 20) -> list[PassageOut]:
    rows = conn.execute(
        text(
            """
            SELECT id, segment_id, title, body, language, level, source, created_at
            FROM reading.passages
            WHERE status = 'published'
            ORDER BY created_at DESC
            LIMIT :limit
            """
        ),
        {"limit": limit},
    )
    return [PassageOut(**dict(row._mapping)) for row in rows]
