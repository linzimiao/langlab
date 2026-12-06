"""Four-domain schemas, shared alignment anchors and listening MVP tables.

Revision ID: 0003_four_domains
Revises: 0002_auth_identity
Create Date: 2026-12-06

Design notes
------------
* ``public`` keeps the existing 35-table core baseline; domain tables live in
  ``core``, ``listening``, ``speaking``, ``reading`` and ``writing`` schemas.
  This keeps the old API/health baseline intact while giving each domain a
  separate namespace and migration surface.
* Core views are an anti-corruption layer over the legacy ``public`` tables.
  Domains read stable names (``core.sentences`` ...) instead of depending on
  the physical v0.1 table names.
* Alignment anchors are a tree (sentence -> chunk -> word) plus a many-to-many
  word link table. A phenomenon may cover one or more words, including a
  discontinuous span, so it is represented as a unit with links, not a single
  denormalised start/end word pair.
* Listening interaction events are append-only telemetry. Scored learning
  attempts still use ``public.practice_events``; the two streams are joined by
  ``listening.sessions.practice_session_id`` when a learner is signed in.
"""

from __future__ import annotations

from alembic import op

revision = "0003_four_domains"
down_revision = "0002_auth_identity"
branch_labels = None
depends_on = None

DOMAIN_SCHEMAS = ("core", "listening", "speaking", "reading", "writing")
UPDATED_AT_TABLES = [
    "core.alignment_units",
    "listening.previews",
    "listening.sessions",
    "speaking.sessions",
    "reading.passages",
    "reading.sessions",
    "writing.prompts",
    "writing.submissions",
]


def upgrade() -> None:
    for schema in DOMAIN_SCHEMAS:
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")

    # The cross-domain session aggregate learns the four macro skills as modes.
    op.execute("ALTER TABLE practice_sessions DROP CONSTRAINT IF EXISTS practice_sessions_mode_check")
    op.execute(
        """
        ALTER TABLE practice_sessions
        ADD CONSTRAINT practice_sessions_mode_check
        CHECK (mode IN (
            'dictation', 'shadowing', 'quiz', 'review', 'pronunciation',
            'listening', 'speaking', 'reading', 'writing'
        ))
        """
    )

    # ------------------------------------------------------------------
    # core: stable read contracts over the legacy public tables
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE VIEW core.materials AS
        SELECT s.id,
               s.video_source_id,
               s.idx,
               s.title,
               s.summary,
               s.start_seconds,
               s.end_seconds,
               s.duration_seconds,
               s.status,
               v.title AS source_title,
               v.url AS source_url,
               v.language,
               v.channel_name,
               v.thumbnail_url,
               v.license_status,
               v.license_note,
               v.retention_policy,
               v.availability_status
        FROM segments s
        JOIN video_sources v ON v.id = s.video_source_id
        WHERE s.deleted_at IS NULL AND v.deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE OR REPLACE VIEW core.media_assets AS
        SELECT id, video_source_id, segment_id, asset_type, storage_backend,
               storage_root, object_key, uri, sha256, bytes, mime_type,
               width, height, duration_seconds, metadata
        FROM media_assets
        WHERE deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE OR REPLACE VIEW core.transcripts AS
        SELECT id, video_source_id, segment_id, kind, language, format, version,
               source_path, cue_count, word_count, is_authoritative,
               content_sha256, metadata
        FROM subtitle_versions
        WHERE deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE OR REPLACE VIEW core.sentences AS
        SELECT u.id,
               u.segment_id,
               u.idx,
               u.speaker_id,
               sp.display_name AS speaker,
               sp.color AS speaker_color,
               u.start_seconds,
               u.end_seconds,
               u.text,
               u.word_count,
               u.confidence_avg,
               u.is_uncertain,
               u.metadata
        FROM utterances u
        JOIN speakers sp ON sp.id = u.speaker_id
        """
    )
    op.execute(
        """
        CREATE OR REPLACE VIEW core.lexemes AS
        SELECT id, language, lemma, normalized, display_form, part_of_speech,
               frequency, morphology, relations, metadata
        FROM words
        """
    )
    op.execute(
        """
        CREATE OR REPLACE VIEW core.phrases AS
        SELECT id, language, text, normalized, phrase_type, frequency, metadata
        FROM phrases
        """
    )
    op.execute(
        """
        CREATE OR REPLACE VIEW core.practice_events AS
        SELECT id, session_id, seq, event_type, word_id, word_occurrence_id,
               phrase_id, grammar_pattern_id, prompt, response, is_correct,
               score, latency_ms, created_at
        FROM practice_events
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS core.alignment_units (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            segment_id       uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
            utterance_id     uuid REFERENCES utterances(id) ON DELETE CASCADE,
            parent_id        uuid REFERENCES core.alignment_units(id) ON DELETE CASCADE,
            level            text NOT NULL
                             CHECK (level IN ('word', 'chunk', 'sentence', 'phenomenon')),
            ordinal          integer NOT NULL CHECK (ordinal >= 0),
            start_ms         integer NOT NULL CHECK (start_ms >= 0),
            end_ms           integer NOT NULL CHECK (end_ms > start_ms),
            text             text NOT NULL,
            spoken_text      text,
            phenomenon_kind  text
                             CHECK (phenomenon_kind IS NULL OR phenomenon_kind IN (
                                 'contraction', 'linking', 'weak_form', 'elision',
                                 'assimilation', 'flapping', 'filler',
                                 'self_repair', 'other'
                             )),
            source           text NOT NULL DEFAULT 'rule'
                             CHECK (source IN ('asr', 'forced_alignment', 'rule', 'llm', 'human')),
            confidence       numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
            is_verified      boolean NOT NULL DEFAULT false,
            metadata         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at       timestamptz NOT NULL DEFAULT now(),
            updated_at       timestamptz NOT NULL DEFAULT now(),
            UNIQUE (segment_id, level, ordinal),
            UNIQUE (id, segment_id),
            CHECK (level <> 'phenomenon' OR phenomenon_kind IS NOT NULL),
            CHECK (parent_id IS NULL OR parent_id <> id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_alignment_units_segment_level "
        "ON core.alignment_units(segment_id, level, start_ms)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_alignment_units_utterance "
        "ON core.alignment_units(utterance_id, level, ordinal)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_alignment_units_parent "
        "ON core.alignment_units(parent_id, ordinal)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS core.alignment_unit_words (
            unit_id            uuid NOT NULL REFERENCES core.alignment_units(id) ON DELETE CASCADE,
            word_occurrence_id uuid NOT NULL REFERENCES word_occurrences(id) ON DELETE CASCADE,
            ordinal            integer NOT NULL CHECK (ordinal >= 0),
            PRIMARY KEY (unit_id, word_occurrence_id),
            UNIQUE (unit_id, ordinal)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_alignment_unit_words_occurrence "
        "ON core.alignment_unit_words(word_occurrence_id)"
    )

    # ------------------------------------------------------------------
    # listening: previews, sessions, preview views, interaction events
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS listening.previews (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            segment_id        uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
            version           text NOT NULL DEFAULT 'v1',
            title             text NOT NULL,
            summary           text NOT NULL,
            structure         jsonb NOT NULL DEFAULT '[]'::jsonb,
            key_points        jsonb NOT NULL DEFAULT '[]'::jsonb,
            quiz              jsonb NOT NULL DEFAULT '[]'::jsonb,
            mind_map          jsonb NOT NULL DEFAULT '{}'::jsonb,
            glossary          jsonb NOT NULL DEFAULT '[]'::jsonb,
            estimated_seconds integer CHECK (estimated_seconds > 0),
            status            text NOT NULL DEFAULT 'draft'
                              CHECK (status IN ('draft', 'published', 'archived')),
            source            text NOT NULL DEFAULT 'human'
                              CHECK (source IN ('human', 'llm', 'import')),
            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now(),
            UNIQUE (segment_id, version)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_previews_segment "
        "ON listening.previews(segment_id, status)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS listening.sessions (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id             uuid REFERENCES users(id) ON DELETE CASCADE,
            anonymous_id        text CHECK (anonymous_id IS NULL OR anonymous_id ~ '^[0-9a-fA-F-]{36}$'),
            segment_id          uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
            practice_session_id uuid REFERENCES practice_sessions(id) ON DELETE SET NULL,
            status              text NOT NULL DEFAULT 'active'
                                CHECK (status IN ('active', 'completed', 'abandoned')),
            preview_mode        text NOT NULL DEFAULT 'none'
                                CHECK (preview_mode IN ('none', 'full', 'skipped', 'partial')),
            started_at          timestamptz NOT NULL DEFAULT now(),
            ended_at            timestamptz,
            last_event_at       timestamptz,
            client              jsonb NOT NULL DEFAULT '{}'::jsonb,
            summary             jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at          timestamptz NOT NULL DEFAULT now(),
            updated_at          timestamptz NOT NULL DEFAULT now(),
            CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL),
            CHECK (ended_at IS NULL OR ended_at >= started_at)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_sessions_user_time "
        "ON listening.sessions(user_id, started_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_sessions_segment_time "
        "ON listening.sessions(segment_id, started_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_sessions_anon "
        "ON listening.sessions(anonymous_id, started_at DESC) WHERE anonymous_id IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS listening.preview_views (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id      uuid NOT NULL REFERENCES listening.sessions(id) ON DELETE CASCADE,
            preview_id      uuid REFERENCES listening.previews(id) ON DELETE SET NULL,
            opened_at       timestamptz NOT NULL DEFAULT now(),
            closed_at       timestamptz,
            dwell_ms        integer CHECK (dwell_ms >= 0),
            sections_viewed jsonb NOT NULL DEFAULT '[]'::jsonb,
            quiz_answers    jsonb NOT NULL DEFAULT '[]'::jsonb,
            helpful         boolean,
            skip_reason_code text,
            skip_reason     text,
            created_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (session_id, preview_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_preview_views_preview "
        "ON listening.preview_views(preview_id, created_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS listening.events (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            seq              bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
            session_id       uuid NOT NULL REFERENCES listening.sessions(id) ON DELETE CASCADE,
            client_event_id  text NOT NULL CHECK (length(client_event_id) BETWEEN 8 AND 80),
            event_type       text NOT NULL
                             CHECK (event_type IN (
                                 'session_start', 'preview_open', 'preview_section',
                                 'preview_quiz_answer', 'preview_skip', 'preview_complete',
                                 'play', 'pause', 'seek', 'rate_change', 'subtitle_mode',
                                 'level_mode', 'unit_click', 'loop_start', 'loop_complete',
                                 'replay', 'sentence_complete', 'feedback', 'session_end'
                             )),
            segment_id       uuid REFERENCES segments(id) ON DELETE SET NULL,
            alignment_unit_id uuid REFERENCES core.alignment_units(id) ON DELETE SET NULL,
            level            text CHECK (level IN ('word', 'chunk', 'sentence', 'phenomenon')),
            position_ms      integer CHECK (position_ms >= 0),
            start_ms         integer CHECK (start_ms >= 0),
            end_ms           integer CHECK (end_ms >= 0),
            playback_rate    numeric(5,2) CHECK (playback_rate BETWEEN 0.25 AND 4.00),
            loop_count       integer CHECK (loop_count >= 0),
            subtitle_mode    text CHECK (subtitle_mode IN ('standard', 'spoken', 'dual', 'off')),
            level_mode       text CHECK (level_mode IN ('word', 'chunk', 'sentence', 'phenomenon')),
            reason_code      text,
            payload          jsonb NOT NULL DEFAULT '{}'::jsonb,
            client_ts        timestamptz,
            created_at       timestamptz NOT NULL DEFAULT now(),
            CHECK (end_ms IS NULL OR start_ms IS NULL OR end_ms > start_ms),
            UNIQUE (session_id, client_event_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_events_session_time "
        "ON listening.events(session_id, created_at, seq)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_events_type_time "
        "ON listening.events(event_type, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_events_unit "
        "ON listening.events(alignment_unit_id) WHERE alignment_unit_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_events_segment_time "
        "ON listening.events(segment_id, created_at DESC)"
    )

    # ------------------------------------------------------------------
    # speaking: sessions and shared pronunciation attempts
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS speaking.sessions (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id             uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            segment_id          uuid REFERENCES segments(id) ON DELETE SET NULL,
            practice_session_id uuid REFERENCES practice_sessions(id) ON DELETE SET NULL,
            mode                text NOT NULL DEFAULT 'shadowing'
                                CHECK (mode IN ('shadowing', 'pronunciation', 'free')),
            status              text NOT NULL DEFAULT 'active'
                                CHECK (status IN ('active', 'completed', 'abandoned')),
            target_unit_id      uuid REFERENCES core.alignment_units(id) ON DELETE SET NULL,
            started_at          timestamptz NOT NULL DEFAULT now(),
            ended_at            timestamptz,
            metrics             jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at          timestamptz NOT NULL DEFAULT now(),
            updated_at          timestamptz NOT NULL DEFAULT now(),
            CHECK (ended_at IS NULL OR ended_at >= started_at)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_sessions_user_time "
        "ON speaking.sessions(user_id, started_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS core.pronunciation_events (
            id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id            uuid REFERENCES users(id) ON DELETE SET NULL,
            session_id         uuid REFERENCES speaking.sessions(id) ON DELETE SET NULL,
            alignment_unit_id  uuid REFERENCES core.alignment_units(id) ON DELETE SET NULL,
            word_occurrence_id uuid REFERENCES word_occurrences(id) ON DELETE SET NULL,
            audio_asset_id     uuid REFERENCES media_assets(id) ON DELETE SET NULL,
            engine             text,
            score              numeric(5,2) CHECK (score BETWEEN 0 AND 100),
            scores             jsonb NOT NULL DEFAULT '{}'::jsonb,
            feedback           jsonb NOT NULL DEFAULT '{}'::jsonb,
            duration_ms        integer CHECK (duration_ms >= 0),
            created_at         timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_pronunciation_events_user_time "
        "ON core.pronunciation_events(user_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_pronunciation_events_unit "
        "ON core.pronunciation_events(alignment_unit_id, created_at DESC)"
    )

    # ------------------------------------------------------------------
    # reading / writing: minimal contracts for phase 2
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.passages (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            segment_id  uuid REFERENCES segments(id) ON DELETE SET NULL,
            title       text NOT NULL,
            body        text NOT NULL,
            language    text NOT NULL DEFAULT 'en',
            level       text CHECK (level IN ('A1', 'A2', 'B1', 'B2', 'C1', 'C2')),
            source      text NOT NULL DEFAULT 'editorial',
            status      text NOT NULL DEFAULT 'draft'
                        CHECK (status IN ('draft', 'published', 'archived')),
            metadata    jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at  timestamptz NOT NULL DEFAULT now(),
            updated_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading.sessions (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id         uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            passage_id      uuid REFERENCES reading.passages(id) ON DELETE SET NULL,
            status          text NOT NULL DEFAULT 'active'
                            CHECK (status IN ('active', 'completed', 'abandoned')),
            started_at      timestamptz NOT NULL DEFAULT now(),
            ended_at        timestamptz,
            wpm             numeric(7,2) CHECK (wpm >= 0),
            comprehension   numeric(5,2) CHECK (comprehension BETWEEN 0 AND 100),
            details         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now(),
            CHECK (ended_at IS NULL OR ended_at >= started_at)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_reading_sessions_user_time "
        "ON reading.sessions(user_id, started_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS writing.prompts (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            title            text NOT NULL,
            prompt           text NOT NULL,
            genre            text NOT NULL DEFAULT 'email',
            level            text CHECK (level IN ('A1', 'A2', 'B1', 'B2', 'C1', 'C2')),
            source_segment_id uuid REFERENCES segments(id) ON DELETE SET NULL,
            rubric           jsonb NOT NULL DEFAULT '{}'::jsonb,
            status           text NOT NULL DEFAULT 'draft'
                             CHECK (status IN ('draft', 'published', 'archived')),
            created_at       timestamptz NOT NULL DEFAULT now(),
            updated_at       timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS writing.submissions (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            prompt_id   uuid REFERENCES writing.prompts(id) ON DELETE SET NULL,
            content     text NOT NULL,
            word_count  integer NOT NULL DEFAULT 0 CHECK (word_count >= 0),
            status      text NOT NULL DEFAULT 'draft'
                        CHECK (status IN ('draft', 'submitted', 'reviewed', 'archived')),
            score       numeric(5,2) CHECK (score BETWEEN 0 AND 100),
            feedback    jsonb NOT NULL DEFAULT '{}'::jsonb,
            submitted_at timestamptz,
            created_at  timestamptz NOT NULL DEFAULT now(),
            updated_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_writing_submissions_user_time "
        "ON writing.submissions(user_id, created_at DESC)"
    )

    # ------------------------------------------------------------------
    # triggers and append-only guards
    # ------------------------------------------------------------------
    for table in UPDATED_AT_TABLES:
        trigger = "trg_" + table.replace(".", "_") + "_updated_at"
        op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
        op.execute(
            f"CREATE TRIGGER {trigger} BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )
    op.execute("DROP TRIGGER IF EXISTS trg_listening_events_immutable ON listening.events")
    op.execute(
        "CREATE TRIGGER trg_listening_events_immutable BEFORE UPDATE OR DELETE ON listening.events "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute("DROP TRIGGER IF EXISTS trg_pronunciation_events_immutable ON core.pronunciation_events")
    op.execute(
        "CREATE TRIGGER trg_pronunciation_events_immutable "
        "BEFORE UPDATE OR DELETE ON core.pronunciation_events "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    for schema in ("writing", "reading", "speaking", "listening", "core"):
        op.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    op.execute("ALTER TABLE practice_sessions DROP CONSTRAINT IF EXISTS practice_sessions_mode_check")
    op.execute(
        """
        ALTER TABLE practice_sessions
        ADD CONSTRAINT practice_sessions_mode_check
        CHECK (mode IN ('dictation', 'shadowing', 'quiz', 'review', 'pronunciation'))
        """
    )
