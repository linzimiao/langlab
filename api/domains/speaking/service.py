"""Speaking domain SQL. Kept separate from listening on purpose: the two
domains only share ``core`` contracts, never each other's tables."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

from .schemas import SpeakingPromptOut


def list_prompts(conn: Connection, limit: int = 20) -> list[SpeakingPromptOut]:
    rows = conn.execute(
        text(
            """
            SELECT u.id, u.segment_id, m.source_title, u.text, u.spoken_text,
                   u.start_ms, u.end_ms, s.speaker
            FROM core.alignment_units u
            JOIN core.sentences s ON s.id = u.utterance_id
            JOIN core.materials m ON m.id = u.segment_id
            WHERE u.level = 'sentence'
            ORDER BY u.segment_id, u.ordinal
            LIMIT :limit
            """
        ),
        {"limit": limit},
    )
    return [
        SpeakingPromptOut(
            id=row.id,
            segment_id=row.segment_id,
            source_title=row.source_title,
            text=row.text,
            spoken_text=row.spoken_text,
            start_seconds=row.start_ms / 1000,
            end_seconds=row.end_ms / 1000,
            duration_seconds=(row.end_ms - row.start_ms) / 1000,
            speaker=row.speaker,
            level="sentence",
        )
        for row in rows
    ]
