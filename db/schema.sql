-- ============================================================================
-- langlab data platform · PostgreSQL schema v0.1
-- Target: PostgreSQL 16+ (tested on PostgreSQL 14.24)
-- Extensions: pgcrypto, citext, pg_trgm, unaccent, vector (pgvector 0.8.0)
--
-- 30 baseline tables. Migration 0002 adds 5 auth/identity tables (35 total).
-- Run on an empty database. For an existing database use a
-- migration instead of re-running this file blindly.
--
-- Design rules:
--   * UUID primary keys (gen_random_uuid(); seed uses deterministic UUIDv5)
--   * created_at / updated_at timestamptz on mutable tables
--   * soft delete via deleted_at on user/content tables
--   * JSONB only for platform metadata, AI output, and flexible config
--   * word_occurrences are the join between language items and time-stamped media
--   * practice_events is an append-only event stream; point_ledger is immutable
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------------------
-- Shared trigger functions
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION forbid_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION '% is append-only; use a compensating entry instead', TG_TABLE_NAME;
END;
$$;

-- ===========================================================================
-- DOMAIN: identity
-- ===========================================================================

CREATE TABLE IF NOT EXISTS users (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email           citext NOT NULL UNIQUE,
    display_name    text NOT NULL,
    role            text NOT NULL DEFAULT 'learner'
                    CHECK (role IN ('learner', 'editor', 'admin')),
    locale          text NOT NULL DEFAULT 'zh-CN',
    timezone        text NOT NULL DEFAULT 'Asia/Shanghai',
    is_demo         boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    deleted_at      timestamptz
);
COMMENT ON TABLE users IS 'Account identity. v0.1 has no password/auth; demo user is seeded for API write tests.';

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id           uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    bio               text,
    avatar_url        text,
    native_language   text DEFAULT 'zh',
    target_language   text DEFAULT 'en',
    level             text CHECK (level IN ('A1', 'A2', 'B1', 'B2', 'C1', 'C2')),
    interests         text[] NOT NULL DEFAULT '{}',
    preferences       jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE user_profiles IS 'Learner profile and preferences; interests are tags for recommendations.';
CREATE INDEX IF NOT EXISTS idx_user_profiles_interests ON user_profiles USING gin (interests);

CREATE TABLE IF NOT EXISTS learning_goals (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    goal_type       text NOT NULL
                    CHECK (goal_type IN ('vocabulary', 'listening', 'speaking', 'grammar', 'exam', 'habit')),
    target_value    numeric(12,2),
    unit            text,
    deadline        date,
    status          text NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'paused', 'achieved', 'abandoned')),
    details         jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    deleted_at      timestamptz
);
COMMENT ON TABLE learning_goals IS 'Per-user learning goals; empty until a real learner sets one.';
CREATE INDEX IF NOT EXISTS idx_learning_goals_user_status ON learning_goals(user_id, status);

-- ===========================================================================
-- DOMAIN: catalog (video source discovery and selection provenance)
-- ===========================================================================

CREATE TABLE IF NOT EXISTS platforms (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug            text NOT NULL UNIQUE,
    name            text NOT NULL,
    base_url        text,
    api_base_url    text,
    terms_url       text,
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE platforms IS 'External video platforms (bilibili, youtube, ...).';

CREATE TABLE IF NOT EXISTS video_sources (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    platform_id         uuid NOT NULL REFERENCES platforms(id) ON DELETE RESTRICT,
    external_id         text NOT NULL,
    url                 text NOT NULL,
    title               text NOT NULL,
    description         text,
    channel_name        text,
    channel_url         text,
    language            text NOT NULL DEFAULT 'en',
    duration_seconds    numeric(10,3) CHECK (duration_seconds > 0),
    published_at        timestamptz,
    thumbnail_url       text,
    license_status      text NOT NULL DEFAULT 'unknown_public'
                        CHECK (license_status IN ('unknown_public', 'licensed', 'cc_by', 'permission_granted', 'private')),
    license_note        text,
    retention_policy    text NOT NULL DEFAULT 'metadata_only'
                        CHECK (retention_policy IN ('metadata_only', 'metadata_and_derived_audio', 'full_media_allowed', 'takedown_pending')),
    availability_status text NOT NULL DEFAULT 'unknown'
                        CHECK (availability_status IN ('available', 'deleted', 'geo_blocked', 'login_required', 'unknown')),
    metadata            jsonb NOT NULL DEFAULT '{}'::jsonb,
    first_seen_at       timestamptz NOT NULL DEFAULT now(),
    last_checked_at     timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    deleted_at          timestamptz,
    UNIQUE (platform_id, external_id)
);
COMMENT ON TABLE video_sources IS 'A specific public video. License/retention fields gate downstream storage and redistribution.';
CREATE INDEX IF NOT EXISTS idx_video_sources_platform ON video_sources(platform_id);
CREATE INDEX IF NOT EXISTS idx_video_sources_language ON video_sources(language);
CREATE INDEX IF NOT EXISTS idx_video_sources_title_trgm ON video_sources USING gin (title gin_trgm_ops);

CREATE TABLE IF NOT EXISTS topics (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug            text NOT NULL UNIQUE,
    name_en         text NOT NULL,
    name_zh         text NOT NULL,
    parent_id       uuid REFERENCES topics(id) ON DELETE SET NULL,
    description     text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE topics IS 'Controlled topic taxonomy, e.g. sales, communication, personality.';

CREATE TABLE IF NOT EXISTS video_topics (
    video_source_id uuid NOT NULL REFERENCES video_sources(id) ON DELETE CASCADE,
    topic_id        uuid NOT NULL REFERENCES topics(id) ON DELETE RESTRICT,
    relevance       numeric(3,2) NOT NULL DEFAULT 0.50 CHECK (relevance BETWEEN 0 AND 1),
    source          text NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'model', 'import')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (video_source_id, topic_id)
);
COMMENT ON TABLE video_topics IS 'Many-to-many topic tagging with relevance and provenance.';
CREATE INDEX IF NOT EXISTS idx_video_topics_topic ON video_topics(topic_id);

CREATE TABLE IF NOT EXISTS discovery_queries (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid REFERENCES users(id) ON DELETE SET NULL,
    query_type      text NOT NULL CHECK (query_type IN ('manual_url', 'keyword', 'topic_browse', 'import')),
    query_text      text NOT NULL,
    filters         jsonb NOT NULL DEFAULT '{}'::jsonb,
    result_count    integer NOT NULL DEFAULT 0 CHECK (result_count >= 0),
    created_at      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE discovery_queries IS 'How a video was found: manual URL, keyword search, topic browse, or import.';
CREATE INDEX IF NOT EXISTS idx_discovery_queries_user_time ON discovery_queries(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS discovery_results (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    query_id        uuid NOT NULL REFERENCES discovery_queries(id) ON DELETE CASCADE,
    video_source_id uuid NOT NULL REFERENCES video_sources(id) ON DELETE CASCADE,
    rank            integer NOT NULL CHECK (rank > 0),
    score           numeric(8,4),
    method          text NOT NULL DEFAULT 'manual',
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (query_id, video_source_id)
);
COMMENT ON TABLE discovery_results IS 'Result set for a discovery query; keeps rank/score for reproducibility.';
CREATE INDEX IF NOT EXISTS idx_discovery_results_video ON discovery_results(video_source_id);

CREATE TABLE IF NOT EXISTS content_selections (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    video_source_id uuid NOT NULL REFERENCES video_sources(id) ON DELETE RESTRICT,
    query_id        uuid REFERENCES discovery_queries(id) ON DELETE SET NULL,
    reason          text NOT NULL,
    status          text NOT NULL DEFAULT 'selected'
                    CHECK (status IN ('selected', 'processing', 'processed', 'rejected', 'archived')),
    selected_at     timestamptz NOT NULL DEFAULT now(),
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    deleted_at      timestamptz
);
COMMENT ON TABLE content_selections IS 'Human decision to process a video, with an explicit reason (why this video).';
CREATE INDEX IF NOT EXISTS idx_content_selections_user ON content_selections(user_id, selected_at DESC);
CREATE INDEX IF NOT EXISTS idx_content_selections_video ON content_selections(video_source_id);

-- ===========================================================================
-- DOMAIN: media and corpus
-- ===========================================================================

CREATE TABLE IF NOT EXISTS segments (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    video_source_id     uuid NOT NULL REFERENCES video_sources(id) ON DELETE CASCADE,
    idx                 integer NOT NULL CHECK (idx > 0),
    start_seconds       numeric(10,3) NOT NULL CHECK (start_seconds >= 0),
    end_seconds         numeric(10,3) NOT NULL CHECK (end_seconds > start_seconds),
    duration_seconds    numeric(10,3) GENERATED ALWAYS AS (end_seconds - start_seconds) STORED,
    title               text,
    summary             text,
    status              text NOT NULL DEFAULT 'draft'
                        CHECK (status IN ('draft', 'active', 'archived')),
    metadata            jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    deleted_at          timestamptz,
    UNIQUE (video_source_id, idx)
);
COMMENT ON TABLE segments IS 'A natural topic segment inside a video (v0.1: segment 01, 0-224.6 s).';
CREATE INDEX IF NOT EXISTS idx_segments_video ON segments(video_source_id);

CREATE TABLE IF NOT EXISTS speakers (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    segment_id      uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
    label           text NOT NULL,
    display_name    text NOT NULL,
    role            text NOT NULL DEFAULT 'unknown'
                    CHECK (role IN ('host', 'guest', 'narrator', 'unknown')),
    color           text CHECK (color ~ '^#[0-9A-Fa-f]{6}$'),
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (segment_id, label)
);
COMMENT ON TABLE speakers IS 'Speaker identity scoped to a segment (diarization labels + display names).';

CREATE TABLE IF NOT EXISTS utterances (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    segment_id      uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
    idx             integer NOT NULL CHECK (idx > 0),
    speaker_id      uuid NOT NULL REFERENCES speakers(id) ON DELETE RESTRICT,
    start_seconds   numeric(10,3) NOT NULL CHECK (start_seconds >= 0),
    end_seconds     numeric(10,3) NOT NULL CHECK (end_seconds > start_seconds),
    text            text NOT NULL,
    text_tsv        tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
    word_count      integer NOT NULL DEFAULT 0 CHECK (word_count >= 0),
    confidence_avg  numeric(5,4) CHECK (confidence_avg BETWEEN 0 AND 1),
    is_uncertain    boolean NOT NULL DEFAULT false,
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (segment_id, idx)
);
COMMENT ON TABLE utterances IS 'Time-stamped cue / utterance text. text_tsv powers Postgres full-text search.';
CREATE INDEX IF NOT EXISTS idx_utterances_segment_time ON utterances(segment_id, start_seconds);
CREATE INDEX IF NOT EXISTS idx_utterances_speaker ON utterances(speaker_id);
CREATE INDEX IF NOT EXISTS idx_utterances_text_tsv ON utterances USING gin (text_tsv);
CREATE INDEX IF NOT EXISTS idx_utterances_text_trgm ON utterances USING gin (text gin_trgm_ops);

CREATE TABLE IF NOT EXISTS words (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    language        text NOT NULL DEFAULT 'en',
    lemma           text NOT NULL,
    normalized      text NOT NULL,
    display_form    text,
    part_of_speech  text,
    frequency       integer NOT NULL DEFAULT 0 CHECK (frequency >= 0),
    morphology      jsonb NOT NULL DEFAULT '{}'::jsonb,
    relations       jsonb NOT NULL DEFAULT '{}'::jsonb,
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (language, normalized)
);
COMMENT ON TABLE words IS 'Lexical word/lemma. morphology and relations are JSONB in v0.1; promoted to tables in v0.2 if needed.';
CREATE INDEX IF NOT EXISTS idx_words_normalized_trgm ON words USING gin (normalized gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_words_lemma_trgm ON words USING gin (lemma gin_trgm_ops);

CREATE TABLE IF NOT EXISTS word_occurrences (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    word_id             uuid NOT NULL REFERENCES words(id) ON DELETE RESTRICT,
    segment_id          uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
    utterance_id        uuid NOT NULL REFERENCES utterances(id) ON DELETE CASCADE,
    speaker_id          uuid NOT NULL REFERENCES speakers(id) ON DELETE RESTRICT,
    idx                 integer NOT NULL CHECK (idx >= 0),
    start_seconds       numeric(10,3) NOT NULL CHECK (start_seconds >= 0),
    end_seconds         numeric(10,3) NOT NULL CHECK (end_seconds > start_seconds),
    surface             text NOT NULL,
    confidence          numeric(5,4) CHECK (confidence BETWEEN 0 AND 1),
    is_uncertain        boolean NOT NULL DEFAULT false,
    correction_note     text,
    uncertainty_note    text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (segment_id, idx)
);
COMMENT ON TABLE word_occurrences IS 'Every running word in a segment; the core join between language and time-stamped media.';
CREATE INDEX IF NOT EXISTS idx_word_occurrences_word ON word_occurrences(word_id);
CREATE INDEX IF NOT EXISTS idx_word_occurrences_utterance ON word_occurrences(utterance_id);
CREATE INDEX IF NOT EXISTS idx_word_occurrences_time ON word_occurrences(segment_id, start_seconds);

CREATE TABLE IF NOT EXISTS pauses (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    segment_id            uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
    after_occurrence_id   uuid REFERENCES word_occurrences(id) ON DELETE SET NULL,
    start_seconds         numeric(10,3) NOT NULL CHECK (start_seconds >= 0),
    end_seconds           numeric(10,3) NOT NULL CHECK (end_seconds > start_seconds),
    duration_seconds      numeric(10,3) GENERATED ALWAYS AS (end_seconds - start_seconds) STORED,
    kind                  text NOT NULL DEFAULT 'between_words'
                          CHECK (kind IN ('between_words', 'between_utterances', 'other')),
    created_at            timestamptz NOT NULL DEFAULT now(),
    UNIQUE (segment_id, start_seconds)
);
COMMENT ON TABLE pauses IS 'Detected silences / pause gaps; after_occurrence_id points at the word before the gap.';
CREATE INDEX IF NOT EXISTS idx_pauses_segment ON pauses(segment_id, start_seconds);

CREATE TABLE IF NOT EXISTS media_assets (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    video_source_id uuid NOT NULL REFERENCES video_sources(id) ON DELETE CASCADE,
    segment_id      uuid REFERENCES segments(id) ON DELETE SET NULL,
    asset_type      text NOT NULL
                    CHECK (asset_type IN ('audio', 'video', 'html', 'image', 'subtitle', 'json', 'other')),
    storage_backend text NOT NULL DEFAULT 'local'
                    CHECK (storage_backend IN ('local', 's3', 'minio', 'gcs')),
    storage_root    text,
    object_key      text NOT NULL,
    uri             text NOT NULL,
    sha256          char(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    bytes           bigint NOT NULL CHECK (bytes >= 0),
    mime_type       text,
    width           integer CHECK (width > 0),
    height          integer CHECK (height > 0),
    duration_seconds numeric(10,3) CHECK (duration_seconds > 0),
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    deleted_at      timestamptz,
    UNIQUE (storage_backend, object_key)
);
COMMENT ON TABLE media_assets IS 'Object metadata only; binary bytes live in local storage / S3 / MinIO, never in Postgres.';
CREATE INDEX IF NOT EXISTS idx_media_assets_video ON media_assets(video_source_id);
CREATE INDEX IF NOT EXISTS idx_media_assets_segment ON media_assets(segment_id);
CREATE INDEX IF NOT EXISTS idx_media_assets_sha256 ON media_assets(sha256);

CREATE TABLE IF NOT EXISTS processing_jobs (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    video_source_id uuid NOT NULL REFERENCES video_sources(id) ON DELETE CASCADE,
    job_type        text NOT NULL
                    CHECK (job_type IN ('download_audio', 'transcode', 'cut_segment', 'asr', 'diarization', 'build_artifact', 'export')),
    status          text NOT NULL DEFAULT 'queued'
                    CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    input_asset_id  uuid REFERENCES media_assets(id) ON DELETE SET NULL,
    output_asset_id uuid REFERENCES media_assets(id) ON DELETE SET NULL,
    params          jsonb NOT NULL DEFAULT '{}'::jsonb,
    error           text,
    started_at      timestamptz,
    finished_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);
COMMENT ON TABLE processing_jobs IS 'Reproducible media/ASR pipeline jobs with input/output assets and parameters.';
CREATE INDEX IF NOT EXISTS idx_processing_jobs_video ON processing_jobs(video_source_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_processing_jobs_status ON processing_jobs(status);

CREATE TABLE IF NOT EXISTS subtitle_versions (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    video_source_id uuid NOT NULL REFERENCES video_sources(id) ON DELETE CASCADE,
    segment_id      uuid REFERENCES segments(id) ON DELETE CASCADE,
    kind            text NOT NULL CHECK (kind IN ('verbatim', 'cleaned', 'translated', 'platform')),
    language        text NOT NULL DEFAULT 'en',
    format          text NOT NULL DEFAULT 'srt' CHECK (format IN ('srt', 'vtt', 'json')),
    version         text NOT NULL DEFAULT 'v1',
    source_path     text,
    content         text,
    content_sha256  char(64) CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    cue_count       integer CHECK (cue_count >= 0),
    word_count      integer CHECK (word_count >= 0),
    is_authoritative boolean NOT NULL DEFAULT false,
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    deleted_at      timestamptz
);
COMMENT ON TABLE subtitle_versions IS 'Verbatim, cleaned, translated, or platform subtitle artefacts with checksums.';
CREATE UNIQUE INDEX IF NOT EXISTS uq_subtitle_versions_scope
    ON subtitle_versions (video_source_id, COALESCE(segment_id, '00000000-0000-0000-0000-000000000000'::uuid), kind, language, version);
CREATE INDEX IF NOT EXISTS idx_subtitle_versions_video ON subtitle_versions(video_source_id);

-- ===========================================================================
-- DOMAIN: language learning content
-- ===========================================================================

CREATE TABLE IF NOT EXISTS phrases (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    language        text NOT NULL DEFAULT 'en',
    text            text NOT NULL,
    normalized      text NOT NULL,
    phrase_type     text NOT NULL DEFAULT 'collocation'
                    CHECK (phrase_type IN ('collocation', 'idiom', 'phrasal_verb', 'discourse_marker', 'title', 'other')),
    frequency       integer NOT NULL DEFAULT 0 CHECK (frequency >= 0),
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (language, normalized)
);
COMMENT ON TABLE phrases IS 'Multi-word chunks: collocations, idioms, discourse markers, titles.';

CREATE TABLE IF NOT EXISTS phrase_occurrences (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    phrase_id             uuid NOT NULL REFERENCES phrases(id) ON DELETE CASCADE,
    segment_id            uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
    start_occurrence_id   uuid NOT NULL REFERENCES word_occurrences(id) ON DELETE CASCADE,
    end_occurrence_id     uuid NOT NULL REFERENCES word_occurrences(id) ON DELETE CASCADE,
    start_seconds         numeric(10,3) NOT NULL CHECK (start_seconds >= 0),
    end_seconds           numeric(10,3) NOT NULL CHECK (end_seconds > start_seconds),
    created_at            timestamptz NOT NULL DEFAULT now(),
    UNIQUE (phrase_id, segment_id, start_occurrence_id)
);
COMMENT ON TABLE phrase_occurrences IS 'Where a phrase appears; start/end occurrence ids preserve word-level alignment.';
CREATE INDEX IF NOT EXISTS idx_phrase_occurrences_phrase ON phrase_occurrences(phrase_id);
CREATE INDEX IF NOT EXISTS idx_phrase_occurrences_segment ON phrase_occurrences(segment_id);

CREATE TABLE IF NOT EXISTS grammar_patterns (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug            text NOT NULL UNIQUE,
    pattern         text NOT NULL,
    name_en         text NOT NULL,
    name_zh         text NOT NULL,
    description     text,
    level           text CHECK (level IN ('A1', 'A2', 'B1', 'B2', 'C1', 'C2')),
    tags            text[] NOT NULL DEFAULT '{}',
    examples        jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE grammar_patterns IS 'Reusable grammar/construction patterns with CEFR level and examples.';

CREATE TABLE IF NOT EXISTS grammar_occurrences (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    pattern_id            uuid NOT NULL REFERENCES grammar_patterns(id) ON DELETE CASCADE,
    segment_id            uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
    utterance_id          uuid REFERENCES utterances(id) ON DELETE SET NULL,
    start_occurrence_id   uuid REFERENCES word_occurrences(id) ON DELETE SET NULL,
    end_occurrence_id     uuid REFERENCES word_occurrences(id) ON DELETE SET NULL,
    note                  text,
    created_at            timestamptz NOT NULL DEFAULT now(),
    UNIQUE (pattern_id, utterance_id, start_occurrence_id)
);
COMMENT ON TABLE grammar_occurrences IS 'Concrete uses of a grammar pattern in the corpus.';
CREATE INDEX IF NOT EXISTS idx_grammar_occurrences_pattern ON grammar_occurrences(pattern_id);
CREATE INDEX IF NOT EXISTS idx_grammar_occurrences_segment ON grammar_occurrences(segment_id);

CREATE TABLE IF NOT EXISTS word_senses (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    word_id         uuid NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    sense_no        integer NOT NULL CHECK (sense_no > 0),
    definition      text NOT NULL,
    definition_zh   text,
    example         text,
    source          text NOT NULL DEFAULT 'editorial',
    review_status   text NOT NULL DEFAULT 'draft'
                    CHECK (review_status IN ('draft', 'approved', 'rejected')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (word_id, sense_no)
);
COMMENT ON TABLE word_senses IS 'Ordered senses for a word; definitions are editorial content, not AI output.';
CREATE INDEX IF NOT EXISTS idx_word_senses_word ON word_senses(word_id);

CREATE TABLE IF NOT EXISTS language_notes (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    note_type           text NOT NULL
                        CHECK (note_type IN ('etymology', 'culture', 'usage', 'grammar', 'personal', 'editorial')),
    word_id             uuid REFERENCES words(id) ON DELETE CASCADE,
    phrase_id           uuid REFERENCES phrases(id) ON DELETE CASCADE,
    grammar_pattern_id  uuid REFERENCES grammar_patterns(id) ON DELETE CASCADE,
    title               text,
    body                text NOT NULL,
    source              text NOT NULL DEFAULT 'editorial',
    review_status       text NOT NULL DEFAULT 'draft'
                        CHECK (review_status IN ('draft', 'approved', 'rejected')),
    visibility          text NOT NULL DEFAULT 'public'
                        CHECK (visibility IN ('public', 'private', 'internal')),
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    deleted_at          timestamptz,
    CHECK (num_nonnulls(word_id, phrase_id, grammar_pattern_id) = 1)
);
COMMENT ON TABLE language_notes IS 'Etymology, culture, usage, grammar and personal notes on exactly one language target.';
CREATE INDEX IF NOT EXISTS idx_language_notes_word ON language_notes(word_id);
CREATE INDEX IF NOT EXISTS idx_language_notes_phrase ON language_notes(phrase_id);
CREATE INDEX IF NOT EXISTS idx_language_notes_grammar ON language_notes(grammar_pattern_id);
CREATE INDEX IF NOT EXISTS idx_language_notes_type ON language_notes(note_type);

-- ===========================================================================
-- DOMAIN: learning records and economy
-- ===========================================================================

CREATE TABLE IF NOT EXISTS practice_sessions (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    segment_id      uuid REFERENCES segments(id) ON DELETE SET NULL,
    mode            text NOT NULL
                    CHECK (mode IN ('dictation', 'shadowing', 'quiz', 'review', 'pronunciation')),
    status          text NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'completed', 'abandoned')),
    started_at      timestamptz NOT NULL DEFAULT now(),
    ended_at        timestamptz,
    score           numeric(5,2) CHECK (score BETWEEN 0 AND 100),
    details         jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);
COMMENT ON TABLE practice_sessions IS 'A learner practice session; empty in the seed, written through the API.';
CREATE INDEX IF NOT EXISTS idx_practice_sessions_user_time ON practice_sessions(user_id, started_at DESC);

CREATE TABLE IF NOT EXISTS practice_events (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          uuid NOT NULL REFERENCES practice_sessions(id) ON DELETE CASCADE,
    seq                 integer NOT NULL CHECK (seq > 0),
    event_type          text NOT NULL
                        CHECK (event_type IN ('word_attempt', 'phrase_attempt', 'grammar_attempt', 'pronunciation', 'review', 'hint')),
    word_id             uuid REFERENCES words(id) ON DELETE SET NULL,
    word_occurrence_id  uuid REFERENCES word_occurrences(id) ON DELETE SET NULL,
    phrase_id           uuid REFERENCES phrases(id) ON DELETE SET NULL,
    grammar_pattern_id  uuid REFERENCES grammar_patterns(id) ON DELETE SET NULL,
    prompt              jsonb NOT NULL DEFAULT '{}'::jsonb,
    response            jsonb NOT NULL DEFAULT '{}'::jsonb,
    is_correct          boolean,
    score               numeric(5,2) CHECK (score BETWEEN 0 AND 100),
    latency_ms          integer CHECK (latency_ms >= 0),
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (session_id, seq),
    CHECK (num_nonnulls(word_id, word_occurrence_id, phrase_id, grammar_pattern_id) <= 1)
);
COMMENT ON TABLE practice_events IS 'Append-only event stream for attempts, reviews and pronunciation scores.';
CREATE INDEX IF NOT EXISTS idx_practice_events_session ON practice_events(session_id, seq);
CREATE INDEX IF NOT EXISTS idx_practice_events_word ON practice_events(word_id);

CREATE TABLE IF NOT EXISTS mastery_states (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_type        text NOT NULL CHECK (item_type IN ('word', 'phrase', 'grammar')),
    item_id          uuid NOT NULL,
    mastery          numeric(4,3) NOT NULL DEFAULT 0.300 CHECK (mastery BETWEEN 0 AND 1),
    confidence       numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    reps             integer NOT NULL DEFAULT 0 CHECK (reps >= 0),
    lapses           integer NOT NULL DEFAULT 0 CHECK (lapses >= 0),
    last_reviewed_at timestamptz,
    next_review_at   timestamptz,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, item_type, item_id)
);
COMMENT ON TABLE mastery_states IS 'Spaced-repetition state per user and language item. item_id is polymorphic by item_type.';
CREATE INDEX IF NOT EXISTS idx_mastery_due ON mastery_states(user_id, next_review_at);

CREATE TABLE IF NOT EXISTS point_ledger (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    delta            integer NOT NULL CHECK (delta <> 0),
    reason           text NOT NULL,
    ref_type         text,
    ref_id           uuid,
    idempotency_key  text UNIQUE,
    created_at       timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE point_ledger IS 'Append-only points ledger. Balance is SUM(delta); never update or delete rows.';
CREATE INDEX IF NOT EXISTS idx_point_ledger_user_time ON point_ledger(user_id, created_at DESC);

-- ===========================================================================
-- DOMAIN: AI / search embeddings
-- ===========================================================================

CREATE TABLE IF NOT EXISTS embeddings (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_type      text NOT NULL
                    CHECK (owner_type IN ('word', 'phrase', 'utterance', 'segment', 'video', 'note')),
    owner_id        uuid NOT NULL,
    model           text NOT NULL,
    dim             integer NOT NULL CHECK (dim > 0),
    embedding       vector(384),
    content_hash    char(64) CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_type, owner_id, model),
    CHECK (embedding IS NULL OR vector_dims(embedding) = dim)
);
COMMENT ON TABLE embeddings IS 'pgvector embeddings keyed polymorphically by owner_type/owner_id. 384-d placeholder for v0.1.';
CREATE INDEX IF NOT EXISTS idx_embeddings_hnsw
    ON embeddings USING hnsw (embedding vector_cosine_ops)
    WHERE embedding IS NOT NULL;

-- ===========================================================================
-- updated_at triggers
-- ===========================================================================
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'users', 'user_profiles', 'learning_goals', 'platforms', 'video_sources',
        'topics', 'content_selections', 'segments', 'speakers', 'utterances',
        'media_assets', 'processing_jobs', 'subtitle_versions', 'words',
        'phrases', 'grammar_patterns', 'word_senses', 'language_notes',
        'practice_sessions', 'mastery_states'
    ] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%I_updated_at ON %I', t, t);
        EXECUTE format(
            'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at()',
            t, t
        );
    END LOOP;
END;
$$;

-- point_ledger is immutable: append a compensating entry instead of editing.
DROP TRIGGER IF EXISTS trg_point_ledger_immutable ON point_ledger;
CREATE TRIGGER trg_point_ledger_immutable
    BEFORE UPDATE OR DELETE ON point_ledger
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

-- ===========================================================================
-- Read helpers (views; not counted as core tables)
-- ===========================================================================
CREATE OR REPLACE VIEW v_segment_stats AS
SELECT
    s.id AS segment_id,
    s.video_source_id,
    s.idx,
    s.start_seconds,
    s.end_seconds,
    s.duration_seconds,
    (SELECT count(*) FROM utterances u WHERE u.segment_id = s.id) AS utterance_count,
    (SELECT count(*) FROM words w
       JOIN word_occurrences wo ON wo.word_id = w.id
      WHERE wo.segment_id = s.id) AS word_occurrence_count,
    (SELECT count(DISTINCT wo.word_id) FROM word_occurrences wo WHERE wo.segment_id = s.id) AS distinct_word_count,
    (SELECT count(*) FROM speakers sp WHERE sp.segment_id = s.id) AS speaker_count,
    (SELECT count(*) FROM pauses p WHERE p.segment_id = s.id) AS pause_count
FROM segments s;

CREATE OR REPLACE VIEW v_video_catalog AS
SELECT
    vs.id AS video_source_id,
    p.slug AS platform,
    vs.external_id,
    vs.url,
    vs.title,
    vs.language,
    vs.duration_seconds,
    vs.license_status,
    vs.retention_policy,
    vs.availability_status,
    COALESCE(array_agg(DISTINCT t.slug) FILTER (WHERE t.slug IS NOT NULL), '{}') AS topics,
    (SELECT cs.reason
       FROM content_selections cs
      WHERE cs.video_source_id = vs.id AND cs.deleted_at IS NULL
      ORDER BY cs.selected_at DESC LIMIT 1) AS selection_reason
FROM video_sources vs
JOIN platforms p ON p.id = vs.platform_id
LEFT JOIN video_topics vt ON vt.video_source_id = vs.id
LEFT JOIN topics t ON t.id = vt.topic_id
WHERE vs.deleted_at IS NULL
GROUP BY vs.id, p.slug;
