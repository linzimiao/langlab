"""Add the listening research envelope marker and the global lemma/form layer.

Revision ID: 0016_envelope_lexicon
Revises: 0015_content_registry
Create Date: 2026-12-07

The migration is additive:

* ``listening.events`` gets ``envelope_version`` (``1`` marks events written by
  the 2B dual-write path) and ``content_version_id`` (logical pointer to
  ``core.alignment_versions``); historical rows stay ``NULL``.
* ``core.activity_events`` gets ``content_version_id`` and its event-type
  whitelist is widened with the listening vocabulary.
* ``core.lemmas`` / ``core.word_forms`` provide stable global word identity.
  Existing ``words`` rows are backfilled with deterministic UUIDv5 ids and
  ``word_occurrences.word_form_id`` is filled from the word link.

Old processes keep working: every new column is nullable, ``words`` keeps its
primary key and ``(language, normalized)`` uniqueness, and no module row is
rewritten.
"""

from __future__ import annotations

from uuid import UUID, uuid5

from alembic import op
from sqlalchemy import text

revision = "0016_envelope_lexicon"
down_revision = "0015_content_registry"
branch_labels = None
depends_on = None

# Mirrors api/platform/lexicon.py.  Kept local so the migration stays stable
# even if the runtime helper is refactored later.
LEXICON_NAMESPACE = UUID("0f4b6f6e-6f4e-5f4a-9d6b-2f3c8a7e1b90")

LISTENING_EVENTS = (
    "session_start",
    "preview_open",
    "preview_section",
    "preview_quiz_answer",
    "preview_skip",
    "preview_complete",
    "play",
    "pause",
    "seek",
    "rate_change",
    "subtitle_mode",
    "level_mode",
    "unit_click",
    "loop_start",
    "loop_complete",
    "replay",
    "sentence_complete",
    "feedback",
    "session_end",
)

LEGACY_ACTIVITY_EVENTS = (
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
)


def lemma_uuid(language: str, normalized: str) -> UUID:
    return uuid5(LEXICON_NAMESPACE, f"lemma:{language}:{normalized}")


def word_form_uuid(language: str, normalized: str) -> UUID:
    return uuid5(LEXICON_NAMESPACE, f"form:{language}:{normalized}")


def _activity_event_check(events: tuple[str, ...]) -> str:
    listed = ", ".join(f"'{event}'" for event in events)
    return f"CHECK (event_type IN ({listed}))"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE listening.events ADD COLUMN envelope_version smallint "
        "CHECK (envelope_version = 1)"
    )
    op.execute(
        "ALTER TABLE listening.events ADD COLUMN content_version_id uuid"
    )
    op.execute(
        "CREATE INDEX idx_listening_events_envelope "
        "ON listening.events (session_id, client_event_id) "
        "WHERE envelope_version = 1"
    )
    op.execute(
        "CREATE INDEX idx_listening_events_content_version "
        "ON listening.events (content_version_id) "
        "WHERE content_version_id IS NOT NULL"
    )
    op.execute(
        "COMMENT ON COLUMN listening.events.envelope_version IS "
        "'1 = written by the 2B dual-write path and expected in core.activity_events; NULL = pre-2B'"
    )
    op.execute(
        "COMMENT ON COLUMN listening.events.content_version_id IS "
        "'Logical pointer to core.alignment_versions.id; no FK so events stay append-only'"
    )

    op.execute("ALTER TABLE core.activity_events ADD COLUMN content_version_id uuid")
    op.execute(
        "CREATE INDEX idx_activity_events_content_version "
        "ON core.activity_events (content_version_id) "
        "WHERE content_version_id IS NOT NULL"
    )
    op.execute(
        "COMMENT ON COLUMN core.activity_events.content_version_id IS "
        "'Logical pointer to core.alignment_versions.id; no FK so events stay append-only'"
    )
    op.execute(
        "ALTER TABLE core.activity_events "
        "DROP CONSTRAINT IF EXISTS activity_events_event_type_check"
    )
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _activity_event_check(tuple(dict.fromkeys(LEGACY_ACTIVITY_EVENTS + LISTENING_EVENTS)))
    )

    op.execute(
        """
        CREATE TABLE core.lemmas (
            id               uuid PRIMARY KEY,
            language         text NOT NULL DEFAULT 'en' CHECK (length(language) BETWEEN 2 AND 16),
            lemma            text NOT NULL CHECK (length(lemma) BETWEEN 1 AND 200),
            normalized       text NOT NULL CHECK (length(normalized) BETWEEN 1 AND 200),
            part_of_speech   text,
            frequency        integer NOT NULL DEFAULT 0 CHECK (frequency >= 0),
            metadata         jsonb NOT NULL DEFAULT '{}'::jsonb,
            rule_set_version text,
            model_version    text,
            created_at       timestamptz NOT NULL DEFAULT now(),
            updated_at       timestamptz NOT NULL DEFAULT now(),
            UNIQUE (language, normalized)
        )
        """
    )
    op.execute("CREATE INDEX idx_lemmas_normalized ON core.lemmas (normalized)")
    op.execute(
        "CREATE TRIGGER trg_lemmas_updated_at BEFORE UPDATE ON core.lemmas "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        """
        CREATE TABLE core.word_forms (
            id               uuid PRIMARY KEY,
            lemma_id         uuid NOT NULL REFERENCES core.lemmas(id) ON DELETE CASCADE,
            language         text NOT NULL DEFAULT 'en' CHECK (length(language) BETWEEN 2 AND 16),
            form             text NOT NULL CHECK (length(form) BETWEEN 1 AND 200),
            normalized       text NOT NULL CHECK (length(normalized) BETWEEN 1 AND 200),
            features         jsonb NOT NULL DEFAULT '{}'::jsonb,
            frequency        integer NOT NULL DEFAULT 0 CHECK (frequency >= 0),
            metadata         jsonb NOT NULL DEFAULT '{}'::jsonb,
            rule_set_version text,
            model_version    text,
            created_at       timestamptz NOT NULL DEFAULT now(),
            updated_at       timestamptz NOT NULL DEFAULT now(),
            UNIQUE (language, normalized)
        )
        """
    )
    op.execute("CREATE INDEX idx_word_forms_lemma ON core.word_forms (lemma_id)")
    op.execute("CREATE INDEX idx_word_forms_normalized ON core.word_forms (normalized)")
    op.execute(
        "CREATE TRIGGER trg_word_forms_updated_at BEFORE UPDATE ON core.word_forms "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    op.execute(
        "ALTER TABLE words ADD COLUMN lemma_id uuid "
        "REFERENCES core.lemmas(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE words ADD COLUMN word_form_id uuid "
        "REFERENCES core.word_forms(id) ON DELETE SET NULL"
    )
    op.execute("CREATE INDEX idx_words_lemma_id ON words (lemma_id)")
    op.execute("CREATE INDEX idx_words_word_form_id ON words (word_form_id)")
    op.execute(
        "ALTER TABLE word_occurrences ADD COLUMN word_form_id uuid "
        "REFERENCES core.word_forms(id) ON DELETE SET NULL"
    )
    op.execute(
        "CREATE INDEX idx_word_occurrences_word_form ON word_occurrences (word_form_id)"
    )

    bind = op.get_bind()
    words = bind.execute(
        text(
            """
            SELECT id, language, lemma, normalized, display_form,
                   part_of_speech, frequency
            FROM words
            ORDER BY language, normalized
            """
        )
    ).mappings()
    word_rows = list(words)
    if word_rows:
        bind.execute(
            text(
                """
                INSERT INTO core.lemmas
                    (id, language, lemma, normalized, part_of_speech,
                     frequency, rule_set_version)
                VALUES
                    (:id, :language, :lemma, :normalized, :part_of_speech,
                     :frequency, 'baseline-v1')
                ON CONFLICT (language, normalized) DO NOTHING
                """
            ),
            [
                {
                    "id": lemma_uuid(row["language"], row["normalized"]),
                    "language": row["language"],
                    "lemma": row["lemma"],
                    "normalized": row["normalized"],
                    "part_of_speech": row["part_of_speech"],
                    "frequency": row["frequency"],
                }
                for row in word_rows
            ],
        )
        bind.execute(
            text(
                """
                INSERT INTO core.word_forms
                    (id, lemma_id, language, form, normalized, frequency,
                     rule_set_version)
                VALUES
                    (:id, :lemma_id, :language, :form, :normalized, :frequency,
                     'baseline-v1')
                ON CONFLICT (language, normalized) DO NOTHING
                """
            ),
            [
                {
                    "id": word_form_uuid(row["language"], row["normalized"]),
                    "lemma_id": lemma_uuid(row["language"], row["normalized"]),
                    "language": row["language"],
                    "form": row["display_form"] or row["lemma"],
                    "normalized": row["normalized"],
                    "frequency": row["frequency"],
                }
                for row in word_rows
            ],
        )
        bind.execute(
            text(
                """
                UPDATE words w
                SET lemma_id = l.id, word_form_id = f.id
                FROM core.lemmas l
                JOIN core.word_forms f
                  ON f.language = l.language AND f.normalized = l.normalized
                WHERE l.language = w.language AND l.normalized = w.normalized
                """
            )
        )
        bind.execute(
            text(
                """
                UPDATE word_occurrences wo
                SET word_form_id = w.word_form_id
                FROM words w
                WHERE w.id = wo.word_id AND wo.word_form_id IS NULL
                """
            )
        )


def downgrade() -> None:
    # Module tables stay authoritative; only the mirrored listening copies are
    # removed so the old event-type whitelist can be restored.
    op.execute(
        "ALTER TABLE core.activity_events DISABLE TRIGGER trg_activity_events_immutable"
    )
    op.execute("DELETE FROM core.activity_events WHERE module_id = 'listening'")
    op.execute(
        "ALTER TABLE core.activity_events ENABLE TRIGGER trg_activity_events_immutable"
    )
    op.execute(
        "ALTER TABLE core.activity_events "
        "DROP CONSTRAINT IF EXISTS activity_events_event_type_check"
    )
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _activity_event_check(LEGACY_ACTIVITY_EVENTS)
    )
    op.execute("DROP INDEX IF EXISTS core.idx_activity_events_content_version")
    op.execute("ALTER TABLE core.activity_events DROP COLUMN content_version_id")

    op.execute("DROP INDEX IF EXISTS public.idx_word_occurrences_word_form")
    op.execute("ALTER TABLE word_occurrences DROP COLUMN word_form_id")
    op.execute("DROP INDEX IF EXISTS public.idx_words_word_form_id")
    op.execute("DROP INDEX IF EXISTS public.idx_words_lemma_id")
    op.execute("ALTER TABLE words DROP COLUMN word_form_id")
    op.execute("ALTER TABLE words DROP COLUMN lemma_id")
    op.execute("DROP TABLE IF EXISTS core.word_forms")
    op.execute("DROP TABLE IF EXISTS core.lemmas")

    op.execute(
        "ALTER TABLE core.activity_events DISABLE TRIGGER trg_activity_events_immutable"
    )
    op.execute("DELETE FROM core.activity_events WHERE module_id = 'listening'")
    op.execute(
        "ALTER TABLE core.activity_events ENABLE TRIGGER trg_activity_events_immutable"
    )

    op.execute("DROP INDEX IF EXISTS listening.idx_listening_events_content_version")
    op.execute("DROP INDEX IF EXISTS listening.idx_listening_events_envelope")
    op.execute("ALTER TABLE listening.events DROP COLUMN content_version_id")
    op.execute("ALTER TABLE listening.events DROP COLUMN envelope_version")
