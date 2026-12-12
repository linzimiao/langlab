"""Psycopg helpers that keep subtitle/alignment seeds idempotent and immutable.

The canonical hash functions live in ``api.platform.versioning`` so the API,
seeds and migrations agree on what "content changed" means.  This module only
contains the psycopg-specific INSERT/SELECT plumbing used by ``db/seed_*.py``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4, uuid5

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.platform.versioning import (  # noqa: E402
    ALIGNMENT_NAMESPACE,
    alignment_content_hash,
    next_version_label,
    subtitle_content_hash,
)


def latest_verbatim_version(conn: psycopg.Connection, segment_id: str) -> tuple[str, str] | None:
    row = conn.execute(
        """
        SELECT id, content_hash FROM public.subtitle_versions
        WHERE segment_id = %s AND kind = 'verbatim'
        ORDER BY created_at DESC, version DESC
        LIMIT 1
        """,
        (segment_id,),
    ).fetchone()
    return (str(row[0]), row[1]) if row is not None else None


def ensure_subtitle_version(
    conn: psycopg.Connection,
    *,
    video_source_id: str,
    segment_id: str | None,
    kind: str,
    language: str,
    format: str,
    source_path: str | None,
    content: str | None,
    content_sha256: str | None,
    cue_count: int | None,
    word_count: int | None,
    is_authoritative: bool,
    metadata: dict[str, Any] | None = None,
) -> tuple[UUID, bool]:
    content_hash = subtitle_content_hash(content)
    existing = conn.execute(
        """
        SELECT id FROM public.subtitle_versions
        WHERE video_source_id = %s AND segment_id IS NOT DISTINCT FROM %s
          AND kind = %s AND language = %s AND content_hash = %s
        """,
        (video_source_id, segment_id, kind, language, content_hash),
    ).fetchone()
    if existing is not None:
        return existing[0], False

    versions = [
        row[0]
        for row in conn.execute(
            """
            SELECT version FROM public.subtitle_versions
            WHERE video_source_id = %s AND segment_id IS NOT DISTINCT FROM %s
              AND kind = %s AND language = %s
            """,
            (video_source_id, segment_id, kind, language),
        ).fetchall()
    ]
    version_id = uuid4()
    conn.execute(
        """
        INSERT INTO public.subtitle_versions
            (id, video_source_id, segment_id, kind, language, format, version,
             source_path, content, content_hash, content_sha256, cue_count, word_count,
             is_authoritative, is_baseline, metadata)
        VALUES
            (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            version_id,
            video_source_id,
            segment_id,
            kind,
            language,
            format,
            next_version_label(versions),
            source_path,
            content,
            content_hash,
            content_sha256,
            cue_count,
            word_count,
            is_authoritative,
            not versions,
            Jsonb(metadata or {}),
        ),
    )
    return version_id, True


def ensure_alignment_version(
    conn: psycopg.Connection,
    *,
    segment_id: str,
    subtitle_version_id: str | None,
    subtitle_hash: str | None,
    units: list[dict[str, Any]],
    links: list[tuple[str, str, int]],
    source: str = "seed",
    metadata: dict[str, Any] | None = None,
) -> tuple[UUID, bool]:
    content_hash = alignment_content_hash(units, subtitle_hash)
    existing = conn.execute(
        "SELECT id FROM core.alignment_versions "
        "WHERE segment_id = %s AND content_hash = %s",
        (segment_id, content_hash),
    ).fetchone()
    if existing is not None:
        return existing[0], False

    versions = [
        row[0]
        for row in conn.execute(
            "SELECT version FROM core.alignment_versions WHERE segment_id = %s",
            (segment_id,),
        ).fetchall()
    ]
    version_id = uuid4()
    conn.execute(
        """
        INSERT INTO core.alignment_versions
            (id, segment_id, subtitle_version_id, version, content_hash, source,
             is_baseline, metadata)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            version_id,
            segment_id,
            subtitle_version_id,
            next_version_label(versions, start=1 if not versions else 2),
            content_hash,
            source,
            not versions,
            Jsonb(metadata or {}),
        ),
    )
    unit_map = {
        str(unit["id"]): str(uuid5(ALIGNMENT_NAMESPACE, f"{version_id}:{unit['id']}"))
        for unit in units
    }
    rows = []
    for unit in units:
        meta = unit.get("metadata")
        if isinstance(meta, str):
            meta = json.loads(meta)
        rows.append(
            (
                UUID(unit_map[str(unit["id"])]),
                segment_id,
                version_id,
                unit.get("utterance_id"),
                UUID(unit_map[str(unit["parent_id"])]) if unit.get("parent_id") else None,
                unit["level"],
                unit["ordinal"],
                unit["start_ms"],
                unit["end_ms"],
                unit["text"],
                unit.get("spoken_text"),
                unit.get("phenomenon_kind"),
                unit.get("source", "rule"),
                unit.get("confidence"),
                bool(unit.get("is_verified", False)),
                Jsonb(meta or {}),
            )
        )
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO core.alignment_units
                (id, segment_id, alignment_version_id, utterance_id, parent_id, level,
                 ordinal, start_ms, end_ms, text, spoken_text, phenomenon_kind, source,
                 confidence, is_verified, metadata)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            rows,
        )
        if links:
            cur.executemany(
                """
                INSERT INTO core.alignment_unit_words (unit_id, word_occurrence_id, ordinal)
                VALUES (%s, %s, %s)
                """,
                [
                    (UUID(unit_map[unit_id]), word_occurrence_id, ordinal)
                    for unit_id, word_occurrence_id, ordinal in links
                ],
            )
    return version_id, True
