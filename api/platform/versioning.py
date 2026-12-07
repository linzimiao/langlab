"""Content hashing and snapshot helpers for subtitles and alignment.

The hash functions are deliberately dependency-free so seeds, migrations and
the API can share the same canonical byte representation.  Database helpers use
SQLAlchemy and are only imported by the API; psycopg-based seed helpers live in
``db/seed_versioning.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4, uuid5

from sqlalchemy import text
from sqlalchemy.engine import Connection

ALIGNMENT_NAMESPACE = UUID("6f1f4c2e-9b7a-5d3c-8e21-4a5b6c7d8e90")


def subtitle_content_hash(content: str | None) -> str:
    return hashlib.sha256((content or "").encode("utf-8")).hexdigest()


def alignment_content_hash(
    units: Iterable[Mapping[str, Any]], subtitle_hash: str | None = None
) -> str:
    ordered = sorted(units, key=lambda unit: (str(unit["level"]), int(unit["ordinal"])))
    payload = [
        subtitle_hash or "",
        [
            [
                str(unit["level"]),
                int(unit["ordinal"]),
                int(unit["start_ms"]),
                int(unit["end_ms"]),
                unit.get("text"),
                unit.get("spoken_text"),
                unit.get("phenomenon_kind"),
                unit.get("source"),
            ]
            for unit in ordered
        ],
    ]
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def next_version_label(versions: Iterable[str], *, start: int = 1) -> str:
    highest = 0
    for value in versions:
        match = re.fullmatch(r"v(\d+)", str(value))
        if match:
            highest = max(highest, int(match.group(1)))
    return f"v{max(start, highest + 1)}"


def _json(value: Any) -> str:
    return json.dumps(value or {}, ensure_ascii=False)


def ensure_subtitle_version(
    conn: Connection,
    *,
    video_source_id: UUID | str,
    segment_id: UUID | str | None,
    kind: str,
    language: str,
    format_: str,
    source_path: str | None,
    content: str | None,
    content_sha256: str | None,
    cue_count: int | None,
    word_count: int | None,
    is_authoritative: bool,
    metadata: dict[str, Any] | None = None,
) -> tuple[UUID, bool]:
    """Return ``(subtitle_version_id, created)``; never updates an existing row."""

    content_hash = subtitle_content_hash(content)
    existing = conn.execute(
        text(
            """
            SELECT id FROM public.subtitle_versions
            WHERE video_source_id = :video_source_id
              AND segment_id IS NOT DISTINCT FROM :segment_id
              AND kind = :kind AND language = :language
              AND content_hash = :content_hash
            """
        ),
        {
            "video_source_id": video_source_id,
            "segment_id": segment_id,
            "kind": kind,
            "language": language,
            "content_hash": content_hash,
        },
    ).first()
    if existing is not None:
        return existing[0], False

    versions = [
        row[0]
        for row in conn.execute(
            text(
                """
                SELECT version FROM public.subtitle_versions
                WHERE video_source_id = :video_source_id
                  AND segment_id IS NOT DISTINCT FROM :segment_id
                  AND kind = :kind AND language = :language
                """
            ),
            {
                "video_source_id": video_source_id,
                "segment_id": segment_id,
                "kind": kind,
                "language": language,
            },
        )
    ]
    version_id = uuid4()
    conn.execute(
        text(
            """
            INSERT INTO public.subtitle_versions
                (id, video_source_id, segment_id, kind, language, format, version,
                 source_path, content, content_hash, content_sha256, cue_count, word_count,
                 is_authoritative, is_baseline, metadata)
            VALUES
                (:id, :video_source_id, :segment_id, :kind, :language, :format, :version,
                 :source_path, :content, :content_hash, :content_sha256, :cue_count, :word_count,
                 :is_authoritative, false, CAST(:metadata AS jsonb))
            """
        ),
        {
            "id": version_id,
            "video_source_id": video_source_id,
            "segment_id": segment_id,
            "kind": kind,
            "language": language,
            "format": format_,
            "version": next_version_label(versions),
            "source_path": source_path,
            "content": content,
            "content_hash": content_hash,
            "content_sha256": content_sha256,
            "cue_count": cue_count,
            "word_count": word_count,
            "is_authoritative": is_authoritative,
            "metadata": _json(metadata),
        },
    )
    return version_id, True


def ensure_alignment_version(
    conn: Connection,
    *,
    segment_id: UUID | str,
    subtitle_version_id: UUID | str | None,
    units: list[dict[str, Any]],
    links: list[tuple[str, str, int]],
    source: str = "seed",
    metadata: dict[str, Any] | None = None,
) -> tuple[UUID, bool]:
    """Return ``(alignment_version_id, created)``; copies the whole track if new."""

    level_order = {"sentence": 0, "chunk": 1, "word": 2, "phenomenon": 3}
    units = sorted(
        units, key=lambda unit: (level_order.get(str(unit["level"]), 9), int(unit["ordinal"]))
    )
    subtitle_hash = None
    if subtitle_version_id is not None:
        row = conn.execute(
            text("SELECT content_hash FROM public.subtitle_versions WHERE id = :id"),
            {"id": subtitle_version_id},
        ).first()
        subtitle_hash = row[0] if row is not None else None
    content_hash = alignment_content_hash(units, subtitle_hash)
    existing = conn.execute(
        text(
            "SELECT id FROM core.alignment_versions "
            "WHERE segment_id = :segment_id AND content_hash = :content_hash"
        ),
        {"segment_id": segment_id, "content_hash": content_hash},
    ).first()
    if existing is not None:
        return existing[0], False

    versions = [
        row[0]
        for row in conn.execute(
            text("SELECT version FROM core.alignment_versions WHERE segment_id = :segment_id"),
            {"segment_id": segment_id},
        )
    ]
    version_id = uuid4()
    conn.execute(
        text(
            """
            INSERT INTO core.alignment_versions
                (id, segment_id, subtitle_version_id, version, content_hash, source,
                 is_baseline, metadata)
            VALUES
                (:id, :segment_id, :subtitle_version_id, :version, :content_hash, :source,
                 false, CAST(:metadata AS jsonb))
            """
        ),
        {
            "id": version_id,
            "segment_id": segment_id,
            "subtitle_version_id": subtitle_version_id,
            "version": next_version_label(versions, start=1 if not versions else 2),
            "content_hash": content_hash,
            "source": source,
            "metadata": _json(metadata),
        },
    )
    unit_map = {
        str(unit["id"]): str(uuid5(ALIGNMENT_NAMESPACE, f"{version_id}:{unit['id']}"))
        for unit in units
    }
    rows = []
    for unit in units:
        rows.append(
            {
                "id": unit_map[str(unit["id"])],
                "segment_id": segment_id,
                "alignment_version_id": version_id,
                "utterance_id": unit.get("utterance_id"),
                "parent_id": unit_map.get(str(unit.get("parent_id")))
                if unit.get("parent_id") is not None
                else None,
                "level": unit["level"],
                "ordinal": unit["ordinal"],
                "start_ms": unit["start_ms"],
                "end_ms": unit["end_ms"],
                "text": unit["text"],
                "spoken_text": unit.get("spoken_text"),
                "phenomenon_kind": unit.get("phenomenon_kind"),
                "source": unit.get("source", "rule"),
                "confidence": unit.get("confidence"),
                "is_verified": bool(unit.get("is_verified", False)),
                "metadata": _json(
                    json.loads(unit["metadata"])
                    if isinstance(unit.get("metadata"), str)
                    else unit.get("metadata")
                ),
            }
        )
    conn.execute(
        text(
            """
            INSERT INTO core.alignment_units
                (id, segment_id, alignment_version_id, utterance_id, parent_id, level,
                 ordinal, start_ms, end_ms, text, spoken_text, phenomenon_kind, source,
                 confidence, is_verified, metadata)
            VALUES
                (:id, :segment_id, :alignment_version_id, :utterance_id, :parent_id, :level,
                 :ordinal, :start_ms, :end_ms, :text, :spoken_text, :phenomenon_kind, :source,
                 :confidence, :is_verified, CAST(:metadata AS jsonb))
            """
        ),
        rows,
    )
    if links:
        conn.execute(
            text(
                """
                INSERT INTO core.alignment_unit_words (unit_id, word_occurrence_id, ordinal)
                VALUES (:unit_id, :word_occurrence_id, :ordinal)
                """
            ),
            [
                {
                    "unit_id": unit_map[str(unit_id)],
                    "word_occurrence_id": word_occurrence_id,
                    "ordinal": ordinal,
                }
                for unit_id, word_occurrence_id, ordinal in links
            ],
        )
    return version_id, True


def clone_alignment_version_for_edit(
    conn: Connection,
    *,
    unit_id: UUID | str,
    edits: dict[str, Any],
    actor_id: UUID | str | None = None,
) -> UUID:
    """Copy the whole alignment track with one unit edited, returning the new unit id."""

    source = conn.execute(
        text(
            """
            SELECT id, segment_id, alignment_version_id
            FROM core.alignment_units
            WHERE id = :id
            """
        ),
        {"id": unit_id},
    ).mappings().first()
    if source is None:
        raise LookupError("alignment unit not found")
    version_id = source["alignment_version_id"]
    if version_id is None:
        raise ValueError("legacy alignment unit has no version")
    version = conn.execute(
        text(
            "SELECT id, segment_id, subtitle_version_id, version, content_hash "
            "FROM core.alignment_versions WHERE id = :id"
        ),
        {"id": version_id},
    ).mappings().first()
    if version is None:
        raise LookupError("alignment version not found")

    units = [
        dict(row)
        for row in conn.execute(
            text(
                """
                SELECT id, utterance_id, parent_id, level, ordinal, start_ms, end_ms,
                       text, spoken_text, phenomenon_kind, source, confidence,
                       is_verified, metadata
                FROM core.alignment_units
                WHERE alignment_version_id = :version_id
                ORDER BY CASE level
                             WHEN 'sentence' THEN 0
                             WHEN 'chunk' THEN 1
                             WHEN 'word' THEN 2
                             ELSE 3
                         END, ordinal
                """
            ),
            {"version_id": version_id},
        ).mappings()
    ]
    target = next((unit for unit in units if str(unit["id"]) == str(unit_id)), None)
    if target is None:
        raise LookupError("alignment unit not found in version")
    for key, value in edits.items():
        if value is not None:
            target[key] = value
    target["source"] = "human"
    target["confidence"] = 1.0

    subtitle_hash = None
    if version["subtitle_version_id"] is not None:
        row = conn.execute(
            text("SELECT content_hash FROM public.subtitle_versions WHERE id = :id"),
            {"id": version["subtitle_version_id"]},
        ).first()
        subtitle_hash = row[0] if row is not None else None
    if alignment_content_hash(units, subtitle_hash) == version["content_hash"]:
        return target["id"]

    versions = [
        row[0]
        for row in conn.execute(
            text("SELECT version FROM core.alignment_versions WHERE segment_id = :segment_id"),
            {"segment_id": version["segment_id"]},
        )
    ]
    new_version_id = uuid4()
    conn.execute(
        text(
            """
            INSERT INTO core.alignment_versions
                (id, segment_id, subtitle_version_id, version, content_hash, source,
                 is_baseline, metadata)
            VALUES
                (:id, :segment_id, :subtitle_version_id, :version, :content_hash, 'human',
                 false, CAST(:metadata AS jsonb))
            """
        ),
        {
            "id": new_version_id,
            "segment_id": version["segment_id"],
            "subtitle_version_id": version["subtitle_version_id"],
            "version": next_version_label(versions, start=1 if not versions else 2),
            "content_hash": alignment_content_hash(units, subtitle_hash),
            "metadata": _json(
                {
                    "parent_version_id": str(version_id),
                    "edited_by": str(actor_id) if actor_id else None,
                    "edited_at": datetime.now(UTC).isoformat(),
                }
            ),
        },
    )
    unit_map = {
        str(unit["id"]): str(uuid5(ALIGNMENT_NAMESPACE, f"{new_version_id}:{unit['id']}"))
        for unit in units
    }
    conn.execute(
        text(
            """
            INSERT INTO core.alignment_units
                (id, segment_id, alignment_version_id, utterance_id, parent_id, level,
                 ordinal, start_ms, end_ms, text, spoken_text, phenomenon_kind, source,
                 confidence, is_verified, metadata)
            VALUES
                (:id, :segment_id, :alignment_version_id, :utterance_id, :parent_id, :level,
                 :ordinal, :start_ms, :end_ms, :text, :spoken_text, :phenomenon_kind, :source,
                 :confidence, :is_verified, CAST(:metadata AS jsonb))
            """
        ),
        [
            {
                "id": unit_map[str(unit["id"])],
                "segment_id": version["segment_id"],
                "alignment_version_id": new_version_id,
                "utterance_id": unit["utterance_id"],
                "parent_id": unit_map.get(str(unit["parent_id"]))
                if unit["parent_id"] is not None
                else None,
                "level": unit["level"],
                "ordinal": unit["ordinal"],
                "start_ms": unit["start_ms"],
                "end_ms": unit["end_ms"],
                "text": unit["text"],
                "spoken_text": unit["spoken_text"],
                "phenomenon_kind": unit["phenomenon_kind"],
                "source": unit["source"],
                "confidence": unit["confidence"],
                "is_verified": unit["is_verified"],
                "metadata": _json(unit["metadata"]),
            }
            for unit in units
        ],
    )
    links = conn.execute(
        text(
            """
            SELECT unit_id, word_occurrence_id, ordinal
            FROM core.alignment_unit_words
            WHERE unit_id = ANY(CAST(:ids AS uuid[]))
            """
        ),
        {"ids": "{" + ",".join(unit_map) + "}"},
    ).all()
    if links:
        conn.execute(
            text(
                """
                INSERT INTO core.alignment_unit_words (unit_id, word_occurrence_id, ordinal)
                VALUES (:unit_id, :word_occurrence_id, :ordinal)
                """
            ),
            [
                {
                    "unit_id": unit_map[str(link[0])],
                    "word_occurrence_id": link[1],
                    "ordinal": link[2],
                }
                for link in links
            ],
        )
    return UUID(unit_map[str(target["id"])])
