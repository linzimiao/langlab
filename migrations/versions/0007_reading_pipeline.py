"""Reading document pipeline with faithful / clean / written layers.

Revision ID: 0007_reading_pipeline
Revises: 0006_research_foundation
Create Date: 2026-12-06

Design notes
------------
* A reading document is a persisted derivation of one listening segment. It
  keeps the same ``segment_id`` and word-level ``alignment_unit_id`` anchors as
  the listening player, so every reading token can seek the same audio/video
  time range.
* Tokens are stored once per layer (``faithful`` / ``clean`` / ``written``).
  ``reading.token_links`` maps every clean or written token back to its faithful
  token. The faithful layer is never rewritten by corrections.
* Fold groups are a tree (``parent_group_id``) so fillers, self-repairs,
  repetitions, contractions, connected-speech spans and syntax chunks can be
  nested without inventing a fixed depth.
* Corrections are append-only records. The API applies the latest correction as
  an overlay; the generated layer rows stay untouched.
"""

from __future__ import annotations

from alembic import op

revision = "0007_reading_pipeline"
down_revision = "0006_research_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS reading")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.documents (
            id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            segment_id         uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
            passage_id         uuid REFERENCES reading.passages(id) ON DELETE SET NULL,
            transcript_id      uuid REFERENCES subtitle_versions(id) ON DELETE SET NULL,
            title              text NOT NULL,
            language           text NOT NULL DEFAULT 'en',
            level              text CHECK (level IN ('A1', 'A2', 'B1', 'B2', 'C1', 'C2')),
            status             text NOT NULL DEFAULT 'published'
                               CHECK (status IN ('draft', 'published', 'archived')),
            source_kind        text NOT NULL DEFAULT 'bilibili_demo'
                               CHECK (source_kind IN ('bilibili_demo', 'import', 'editorial')),
            source_url         text,
            license_status     text,
            license_note       text,
            generation_version text NOT NULL,
            metadata           jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at         timestamptz NOT NULL DEFAULT now(),
            updated_at         timestamptz NOT NULL DEFAULT now(),
            UNIQUE (segment_id, generation_version)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_documents_segment "
        "ON reading.documents(segment_id, status)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.layers (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id       uuid NOT NULL REFERENCES reading.documents(id) ON DELETE CASCADE,
            layer             text NOT NULL
                              CHECK (layer IN ('faithful', 'clean', 'written')),
            status            text NOT NULL DEFAULT 'published'
                              CHECK (status IN ('draft', 'published', 'archived')),
            source            text NOT NULL DEFAULT 'rule'
                              CHECK (source IN ('rule', 'gold', 'llm', 'human')),
            generator_version text NOT NULL,
            stats             jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now(),
            UNIQUE (document_id, layer)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.sentences (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id       uuid NOT NULL REFERENCES reading.documents(id) ON DELETE CASCADE,
            ordinal           integer NOT NULL CHECK (ordinal >= 0),
            utterance_id      uuid REFERENCES utterances(id) ON DELETE SET NULL,
            alignment_unit_id uuid REFERENCES core.alignment_units(id) ON DELETE SET NULL,
            speaker           text NOT NULL,
            start_ms          integer NOT NULL CHECK (start_ms >= 0),
            end_ms            integer NOT NULL CHECK (end_ms > start_ms),
            faithful_text     text NOT NULL,
            clean_text        text NOT NULL,
            written_text      text NOT NULL,
            metadata          jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at        timestamptz NOT NULL DEFAULT now(),
            UNIQUE (document_id, ordinal),
            UNIQUE (id, document_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_sentences_document "
        "ON reading.sentences(document_id, ordinal)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.tokens (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id         uuid NOT NULL REFERENCES reading.documents(id) ON DELETE CASCADE,
            sentence_id         uuid NOT NULL REFERENCES reading.sentences(id) ON DELETE CASCADE,
            layer               text NOT NULL
                                CHECK (layer IN ('faithful', 'clean', 'written')),
            ordinal             integer NOT NULL CHECK (ordinal >= 0),
            alignment_unit_id   uuid REFERENCES core.alignment_units(id) ON DELETE SET NULL,
            word_occurrence_id  uuid REFERENCES word_occurrences(id) ON DELETE SET NULL,
            source_token_id     uuid REFERENCES reading.tokens(id) ON DELETE CASCADE,
            text                text NOT NULL,
            normalized          text NOT NULL,
            start_ms            integer NOT NULL CHECK (start_ms >= 0),
            end_ms              integer NOT NULL CHECK (end_ms > start_ms),
            flags               jsonb NOT NULL DEFAULT '[]'::jsonb,
            tone                text NOT NULL DEFAULT 'neutral'
                                CHECK (tone IN ('neutral', 'rise', 'fall')),
            stress              text NOT NULL DEFAULT 'none'
                                CHECK (stress IN ('none', 'primary', 'secondary')),
            linking             text NOT NULL DEFAULT 'none'
                                CHECK (linking IN ('none', 'connected', 'weak')),
            syntax_depth        integer NOT NULL DEFAULT 1 CHECK (syntax_depth >= 0),
            pause_after_ms      integer NOT NULL DEFAULT 0 CHECK (pause_after_ms >= 0),
            is_fold_leader      boolean NOT NULL DEFAULT false,
            omitted             boolean NOT NULL DEFAULT false,
            metadata            jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at          timestamptz NOT NULL DEFAULT now(),
            UNIQUE (document_id, layer, ordinal)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_tokens_layer "
        "ON reading.tokens(document_id, layer, sentence_id, ordinal)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_tokens_source "
        "ON reading.tokens(source_token_id) WHERE source_token_id IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.fold_groups (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id       uuid NOT NULL REFERENCES reading.documents(id) ON DELETE CASCADE,
            sentence_id       uuid REFERENCES reading.sentences(id) ON DELETE CASCADE,
            parent_group_id   uuid REFERENCES reading.fold_groups(id) ON DELETE CASCADE,
            kind              text NOT NULL
                              CHECK (kind IN (
                                  'filler', 'self_repair', 'repetition', 'contraction',
                                  'linking', 'weak_form', 'syntax', 'discourse'
                              )),
            label             text NOT NULL,
            level             text NOT NULL DEFAULT 'token'
                              CHECK (level IN ('token', 'phrase', 'chunk', 'sentence', 'clause', 'document')),
            start_ms          integer NOT NULL CHECK (start_ms >= 0),
            end_ms            integer NOT NULL CHECK (end_ms > start_ms),
            anchor_token_id   uuid REFERENCES reading.tokens(id) ON DELETE SET NULL,
            leader_token_id   uuid REFERENCES reading.tokens(id) ON DELETE SET NULL,
            default_collapsed boolean NOT NULL DEFAULT false,
            expand_mode       text NOT NULL DEFAULT 'hide'
                              CHECK (expand_mode IN ('hide', 'replace', 'annotate')),
            expanded_text     text,
            metadata          jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at        timestamptz NOT NULL DEFAULT now(),
            CHECK (parent_group_id IS NULL OR parent_group_id <> id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_fold_groups_document "
        "ON reading.fold_groups(document_id, kind, start_ms)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_fold_groups_parent "
        "ON reading.fold_groups(parent_group_id, start_ms) WHERE parent_group_id IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.fold_group_members (
            group_id  uuid NOT NULL REFERENCES reading.fold_groups(id) ON DELETE CASCADE,
            token_id  uuid NOT NULL REFERENCES reading.tokens(id) ON DELETE CASCADE,
            ordinal   integer NOT NULL CHECK (ordinal >= 0),
            role      text NOT NULL DEFAULT 'member'
                      CHECK (role IN ('member', 'leader')),
            PRIMARY KEY (group_id, token_id),
            UNIQUE (group_id, ordinal)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_fold_members_token "
        "ON reading.fold_group_members(token_id)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.paraphrase_units (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id      uuid NOT NULL REFERENCES reading.documents(id) ON DELETE CASCADE,
            layer            text NOT NULL DEFAULT 'written' CHECK (layer = 'written'),
            scope            text NOT NULL CHECK (scope IN ('word', 'chunk', 'sentence')),
            sentence_id      uuid REFERENCES reading.sentences(id) ON DELETE CASCADE,
            start_token_id   uuid REFERENCES reading.tokens(id) ON DELETE SET NULL,
            end_token_id     uuid REFERENCES reading.tokens(id) ON DELETE SET NULL,
            source_text      text NOT NULL,
            replacement_text text NOT NULL,
            rationale        text,
            register         text,
            source           text NOT NULL DEFAULT 'rule'
                             CHECK (source IN ('rule', 'gold', 'llm', 'human')),
            confidence       numeric(4, 3) CHECK (confidence BETWEEN 0 AND 1),
            status           text NOT NULL DEFAULT 'published'
                             CHECK (status IN ('draft', 'published', 'archived')),
            version          text NOT NULL,
            metadata         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at       timestamptz NOT NULL DEFAULT now(),
            UNIQUE (document_id, scope, sentence_id, source_text, replacement_text)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_paraphrases_document "
        "ON reading.paraphrase_units(document_id, scope, sentence_id)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.token_links (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id     uuid NOT NULL REFERENCES reading.documents(id) ON DELETE CASCADE,
            source_token_id uuid NOT NULL REFERENCES reading.tokens(id) ON DELETE CASCADE,
            target_token_id uuid NOT NULL REFERENCES reading.tokens(id) ON DELETE CASCADE,
            source_layer    text NOT NULL
                            CHECK (source_layer IN ('faithful', 'clean', 'written')),
            target_layer    text NOT NULL
                            CHECK (target_layer IN ('faithful', 'clean', 'written')),
            relation        text NOT NULL DEFAULT 'same'
                            CHECK (relation IN ('same', 'expand', 'omit', 'rewrite', 'paraphrase')),
            note            text,
            created_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (document_id, source_token_id, target_layer)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_token_links_target "
        "ON reading.token_links(target_token_id)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.corrections (
            id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id   uuid NOT NULL REFERENCES reading.documents(id) ON DELETE CASCADE,
            layer         text NOT NULL
                          CHECK (layer IN ('faithful', 'clean', 'written', 'all')),
            target_type   text NOT NULL
                          CHECK (target_type IN ('token', 'sentence', 'fold_group', 'paraphrase')),
            target_id     uuid NOT NULL,
            field         text NOT NULL DEFAULT 'text',
            old_value     text,
            new_value     text NOT NULL,
            status        text NOT NULL DEFAULT 'applied'
                          CHECK (status IN ('applied', 'rejected')),
            note          text,
            corrected_by  uuid REFERENCES users(id) ON DELETE SET NULL,
            created_at    timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_corrections_target "
        "ON reading.corrections(document_id, layer, target_type, target_id, created_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.events (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            seq             bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
            document_id     uuid NOT NULL REFERENCES reading.documents(id) ON DELETE RESTRICT,
            session_id      uuid NOT NULL,
            anonymous_id    uuid,
            research_id     text,
            client_event_id text NOT NULL CHECK (length(client_event_id) BETWEEN 8 AND 80),
            event_type      text NOT NULL
                            CHECK (event_type IN (
                                'document_open', 'layer_switch', 'fold_toggle',
                                'token_click', 'seek', 'comparison_open',
                                'correction_submit', 'session_end'
                            )),
            module_id       text NOT NULL DEFAULT 'reading' CHECK (module_id = 'reading'),
            content_item_id text,
            annotation_id   text,
            layer           text CHECK (layer IN ('faithful', 'clean', 'written')),
            fold_group_id   uuid,
            sentence_id     uuid,
            token_id        uuid,
            position_ms     integer CHECK (position_ms >= 0),
            start_ms        integer CHECK (start_ms >= 0),
            end_ms          integer CHECK (end_ms >= 0),
            payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
            client_ts       timestamptz,
            created_at      timestamptz NOT NULL DEFAULT now(),
            CHECK (end_ms IS NULL OR start_ms IS NULL OR end_ms > start_ms),
            UNIQUE (document_id, session_id, client_event_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_events_document_time "
        "ON reading.events(document_id, created_at DESC, seq)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_events_type_time "
        "ON reading.events(event_type, created_at DESC)"
    )

    for table in ("reading.documents", "reading.layers"):
        trigger = f"trg_{table.replace('.', '_')}_updated"
        op.execute(
            f"DROP TRIGGER IF EXISTS {trigger} ON {table}"
        )
        op.execute(
            f"CREATE TRIGGER {trigger} BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_reading_events_immutable ON reading.events"
    )
    op.execute(
        "CREATE TRIGGER trg_reading_events_immutable "
        "BEFORE UPDATE OR DELETE ON reading.events "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_reading_events_immutable ON reading.events"
    )
    op.execute("DROP TABLE IF EXISTS reading.events")
    op.execute("DROP TABLE IF EXISTS reading.corrections")
    op.execute("DROP TABLE IF EXISTS reading.token_links")
    op.execute("DROP TABLE IF EXISTS reading.paraphrase_units")
    op.execute("DROP TABLE IF EXISTS reading.fold_group_members")
    op.execute("DROP TABLE IF EXISTS reading.fold_groups")
    op.execute("DROP TABLE IF EXISTS reading.tokens")
    op.execute("DROP TABLE IF EXISTS reading.sentences")
    op.execute("DROP TABLE IF EXISTS reading.layers")
    op.execute("DROP TABLE IF EXISTS reading.documents")
