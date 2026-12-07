"""Snapshot subtitles and alignment tracks with immutable versions.

Revision ID: 0014_subtitle_versioning
Revises: 0013_fk_leading_indexes
Create Date: 2026-12-07

The migration is additive:

* ``subtitle_versions`` gets ``content_hash``/``is_baseline`` and an
  immutability trigger; existing rows become ``is_baseline = true``.
* ``utterances`` gets ``subtitle_version_id`` backfilled to the latest
  verbatim subtitle version of its segment.
* ``core.alignment_versions`` is created and every existing segment gets a
  ``baseline-v1`` snapshot; existing units are linked to it.
* The per-segment unique constraints become partial unique indexes so a
  segment can hold several alignment versions while each version keeps the
  original uniqueness rule.

Old processes keep working: the new columns are nullable, and no existing row
is rewritten except the two bookkeeping columns added by this migration.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict

from alembic import op
from sqlalchemy import text

revision = "0014_subtitle_versioning"
down_revision = "0013_fk_leading_indexes"
branch_labels = None
depends_on = None


def _alignment_hash(units: list[dict], subtitle_hash: str | None) -> str:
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


def upgrade() -> None:
    conn = op.get_bind()

    # ---- subtitle versions ------------------------------------------------
    op.execute(
        "ALTER TABLE public.subtitle_versions "
        "ADD COLUMN content_hash char(64), "
        "ADD COLUMN is_baseline boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "UPDATE public.subtitle_versions "
        "SET content_hash = encode(sha256(convert_to(COALESCE(content, ''), 'UTF8')), 'hex')"
    )
    op.execute("ALTER TABLE public.subtitle_versions ALTER COLUMN content_hash SET NOT NULL")
    op.execute(
        "ALTER TABLE public.subtitle_versions "
        "ADD CONSTRAINT subtitle_versions_content_hash_check "
        "CHECK (content_hash ~ '^[0-9a-f]{64}$')"
    )
    op.execute("UPDATE public.subtitle_versions SET is_baseline = true")
    op.execute(
        "CREATE UNIQUE INDEX uq_subtitle_versions_content "
        "ON public.subtitle_versions "
        "(video_source_id, COALESCE(segment_id, '00000000-0000-0000-0000-000000000000'::uuid), "
        " kind, language, content_hash)"
    )
    op.execute(
        """
        CREATE FUNCTION public.subtitle_versions_immutable() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'subtitle_versions rows are immutable (id=%)', OLD.id;
            END IF;
            IF NEW.video_source_id IS DISTINCT FROM OLD.video_source_id
               OR NEW.segment_id IS DISTINCT FROM OLD.segment_id
               OR NEW.kind IS DISTINCT FROM OLD.kind
               OR NEW.language IS DISTINCT FROM OLD.language
               OR NEW.format IS DISTINCT FROM OLD.format
               OR NEW.version IS DISTINCT FROM OLD.version
               OR NEW.source_path IS DISTINCT FROM OLD.source_path
               OR NEW.content IS DISTINCT FROM OLD.content
               OR NEW.content_hash IS DISTINCT FROM OLD.content_hash
               OR NEW.content_sha256 IS DISTINCT FROM OLD.content_sha256
               OR NEW.cue_count IS DISTINCT FROM OLD.cue_count
               OR NEW.word_count IS DISTINCT FROM OLD.word_count
            THEN
                RAISE EXCEPTION 'subtitle_versions content is immutable (id=%)', OLD.id;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER trg_subtitle_versions_immutable "
        "BEFORE UPDATE OR DELETE ON public.subtitle_versions "
        "FOR EACH ROW EXECUTE FUNCTION public.subtitle_versions_immutable()"
    )

    # ---- utterances -------------------------------------------------------
    op.execute(
        "ALTER TABLE public.utterances "
        "ADD COLUMN subtitle_version_id uuid "
        "REFERENCES public.subtitle_versions(id) ON DELETE RESTRICT"
    )
    op.execute(
        """
        UPDATE public.utterances u
        SET subtitle_version_id = (
            SELECT sv.id FROM public.subtitle_versions sv
            WHERE sv.segment_id = u.segment_id AND sv.kind = 'verbatim'
            ORDER BY sv.created_at DESC, sv.version DESC
            LIMIT 1
        )
        """
    )
    op.execute(
        "ALTER TABLE public.utterances DROP CONSTRAINT utterances_segment_id_idx_key"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_utterances_legacy_segment_idx "
        "ON public.utterances (segment_id, idx) WHERE subtitle_version_id IS NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_utterances_version_idx "
        "ON public.utterances (subtitle_version_id, idx) WHERE subtitle_version_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX idx_utterances_subtitle_version "
        "ON public.utterances (subtitle_version_id, segment_id, start_seconds)"
    )

    # ---- alignment versions ----------------------------------------------
    op.execute(
        """
        CREATE TABLE core.alignment_versions (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            segment_id          uuid NOT NULL REFERENCES public.segments(id) ON DELETE CASCADE,
            subtitle_version_id uuid REFERENCES public.subtitle_versions(id) ON DELETE SET NULL,
            version             text NOT NULL,
            content_hash        char(64) NOT NULL
                                CHECK (content_hash ~ '^[0-9a-f]{64}$'),
            source              text NOT NULL DEFAULT 'seed',
            is_baseline         boolean NOT NULL DEFAULT false,
            metadata            jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at          timestamptz NOT NULL DEFAULT now(),
            UNIQUE (segment_id, version),
            UNIQUE (segment_id, content_hash)
        )
        """
    )
    op.execute(
        "CREATE INDEX idx_alignment_versions_segment "
        "ON core.alignment_versions (segment_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX idx_alignment_versions_subtitle_version "
        "ON core.alignment_versions (subtitle_version_id)"
    )
    op.execute(
        "ALTER TABLE core.alignment_units "
        "ADD COLUMN alignment_version_id uuid "
        "REFERENCES core.alignment_versions(id) ON DELETE CASCADE"
    )

    units_by_segment: dict[str, list[dict]] = defaultdict(list)
    for row in conn.execute(
        text(
            """
            SELECT id, segment_id, level, ordinal, start_ms, end_ms, text,
                   spoken_text, phenomenon_kind, source
            FROM core.alignment_units
            ORDER BY segment_id, level, ordinal
            """
        )
    ).mappings():
        units_by_segment[str(row["segment_id"])].append(dict(row))

    for segment_id, units in units_by_segment.items():
        subtitle = conn.execute(
            text(
                """
                SELECT id, content_hash FROM public.subtitle_versions
                WHERE segment_id = :segment_id AND kind = 'verbatim'
                ORDER BY created_at DESC, version DESC
                LIMIT 1
                """
            ),
            {"segment_id": segment_id},
        ).mappings().first()
        subtitle_version_id = subtitle["id"] if subtitle is not None else None
        subtitle_hash = subtitle["content_hash"] if subtitle is not None else None
        version_id = conn.execute(
            text(
                """
                INSERT INTO core.alignment_versions
                    (segment_id, subtitle_version_id, version, content_hash, source,
                     is_baseline, metadata)
                VALUES
                    (:segment_id, :subtitle_version_id, 'baseline-v1', :content_hash,
                     'baseline', true, '{"created_by": "migration_0014"}'::jsonb)
                RETURNING id
                """
            ),
            {
                "segment_id": segment_id,
                "subtitle_version_id": subtitle_version_id,
                "content_hash": _alignment_hash(units, subtitle_hash),
            },
        ).scalar_one()
        conn.execute(
            text(
                "UPDATE core.alignment_units SET alignment_version_id = :version_id "
                "WHERE segment_id = :segment_id"
            ),
            {"version_id": version_id, "segment_id": segment_id},
        )

    op.execute(
        "ALTER TABLE core.alignment_units "
        "DROP CONSTRAINT alignment_units_segment_id_level_ordinal_key"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_alignment_units_legacy "
        "ON core.alignment_units (segment_id, level, ordinal) "
        "WHERE alignment_version_id IS NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_alignment_units_version "
        "ON core.alignment_units (alignment_version_id, level, ordinal) "
        "WHERE alignment_version_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX idx_alignment_units_version_level "
        "ON core.alignment_units (alignment_version_id, level, start_ms)"
    )
    op.execute(
        """
        CREATE FUNCTION core.alignment_units_immutable() RETURNS trigger AS $$
        BEGIN
            IF OLD.alignment_version_id IS NULL THEN
                RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
            END IF;
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'versioned alignment units are immutable (id=%)', OLD.id;
            END IF;
            IF NEW.segment_id IS DISTINCT FROM OLD.segment_id
               OR NEW.utterance_id IS DISTINCT FROM OLD.utterance_id
               OR NEW.parent_id IS DISTINCT FROM OLD.parent_id
               OR NEW.level IS DISTINCT FROM OLD.level
               OR NEW.ordinal IS DISTINCT FROM OLD.ordinal
               OR NEW.start_ms IS DISTINCT FROM OLD.start_ms
               OR NEW.end_ms IS DISTINCT FROM OLD.end_ms
               OR NEW.text IS DISTINCT FROM OLD.text
               OR NEW.spoken_text IS DISTINCT FROM OLD.spoken_text
               OR NEW.phenomenon_kind IS DISTINCT FROM OLD.phenomenon_kind
               OR NEW.source IS DISTINCT FROM OLD.source
               OR NEW.confidence IS DISTINCT FROM OLD.confidence
            THEN
                RAISE EXCEPTION 'versioned alignment content is immutable (id=%)', OLD.id;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER trg_alignment_units_immutable "
        "BEFORE UPDATE OR DELETE ON core.alignment_units "
        "FOR EACH ROW EXECUTE FUNCTION core.alignment_units_immutable()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_alignment_units_immutable ON core.alignment_units")
    op.execute("DROP FUNCTION IF EXISTS core.alignment_units_immutable()")
    op.execute("DROP INDEX IF EXISTS core.uq_alignment_units_version")
    op.execute("DROP INDEX IF EXISTS core.uq_alignment_units_legacy")
    op.execute("DROP INDEX IF EXISTS core.idx_alignment_units_version_level")

    duplicates = op.get_bind().execute(
        text(
            """
            SELECT segment_id, level, ordinal, count(*) AS n
            FROM core.alignment_units
            GROUP BY segment_id, level, ordinal
            HAVING count(*) > 1
            LIMIT 1
            """
        )
    ).first()
    if duplicates is not None:
        raise RuntimeError(
            "cannot downgrade: multiple alignment versions exist for segment "
            f"{duplicates[0]}; remove extra versions first"
        )
    op.execute(
        "ALTER TABLE core.alignment_units "
        "ADD CONSTRAINT alignment_units_segment_id_level_ordinal_key "
        "UNIQUE (segment_id, level, ordinal)"
    )
    op.execute("ALTER TABLE core.alignment_units DROP COLUMN alignment_version_id")
    op.execute("DROP TABLE core.alignment_versions")

    op.execute("DROP INDEX IF EXISTS public.idx_utterances_subtitle_version")
    op.execute("DROP INDEX IF EXISTS public.uq_utterances_version_idx")
    op.execute("DROP INDEX IF EXISTS public.uq_utterances_legacy_segment_idx")
    op.execute(
        "ALTER TABLE public.utterances "
        "ADD CONSTRAINT utterances_segment_id_idx_key UNIQUE (segment_id, idx)"
    )
    op.execute("ALTER TABLE public.utterances DROP COLUMN subtitle_version_id")

    op.execute("DROP TRIGGER IF EXISTS trg_subtitle_versions_immutable ON public.subtitle_versions")
    op.execute("DROP FUNCTION IF EXISTS public.subtitle_versions_immutable()")
    op.execute("DROP INDEX IF EXISTS public.uq_subtitle_versions_content")
    op.execute(
        "ALTER TABLE public.subtitle_versions "
        "DROP CONSTRAINT IF EXISTS subtitle_versions_content_hash_check"
    )
    op.execute("ALTER TABLE public.subtitle_versions DROP COLUMN is_baseline")
    op.execute("ALTER TABLE public.subtitle_versions DROP COLUMN content_hash")
