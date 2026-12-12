-- ============================================================================
-- DRAFT ONLY — do not execute as a migration.
-- TranscriptVersion / Token schema draft (2026-12-09)
--
-- Depends on:
--   core.content_items              (0015)
--   core.content_versions           (content-version draft)
--   core.published_pointers         (content-version draft)
--   public.subtitle_versions        (0003/0014)
--   public.utterances               (0003/0014)
--   core.alignment_versions/units   (0003/0014)
--   core.lemmas / core.word_forms   (0016)
--   public.speakers                 (0003)
--
-- Apply the content-version draft first. This file is intentionally additive.
-- ============================================================================

BEGIN;

DO $$
BEGIN
    IF to_regclass('core.content_versions') IS NULL THEN
        RAISE EXCEPTION 'core.content_versions is missing; apply the content-version draft first';
    END IF;
END;
$$;

-- ---------------------------------------------------------------------------
-- 1. Transcript versions (one row per layer / language / content version)
-- ---------------------------------------------------------------------------
CREATE TABLE core.transcript_versions (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    content_version_id  uuid NOT NULL UNIQUE
                        REFERENCES core.content_versions(id) ON DELETE RESTRICT,
    content_item_uuid   uuid NOT NULL
                        REFERENCES core.content_items(id) ON DELETE RESTRICT,
    segment_id          uuid,
    source_language     text NOT NULL DEFAULT 'en'
                        CHECK (length(source_language) BETWEEN 2 AND 16),
    language            text NOT NULL DEFAULT 'en'
                        CHECK (length(language) BETWEEN 2 AND 16),
    layer               text NOT NULL
                        CHECK (layer IN ('surface', 'normalized', 'interpretation')),
    subtitle_version_id uuid
                        REFERENCES public.subtitle_versions(id) ON DELETE RESTRICT,
    derived_from_id     uuid
                        REFERENCES core.transcript_versions(id) ON DELETE RESTRICT,
    supersedes_id       uuid
                        REFERENCES core.transcript_versions(id) ON DELETE RESTRICT,
    source              text NOT NULL
                        CHECK (source IN ('platform', 'asr', 'llm', 'human', 'hybrid', 'import')),
    source_detail       text,
    review_status       text NOT NULL DEFAULT 'draft'
                        CHECK (review_status IN ('draft', 'machine', 'in_review', 'reviewed', 'published', 'rejected')),
    is_reference        boolean NOT NULL DEFAULT false,
    confidence          numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    coverage            numeric(5,4) CHECK (coverage BETWEEN 0 AND 1),
    content_hash        char(64) NOT NULL
                        CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    model_version       text,
    prompt_version      text,
    metadata            jsonb NOT NULL DEFAULT '{}'::jsonb,
    reviewed_by         uuid REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at         timestamptz,
    published_at        timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    CHECK (layer = 'interpretation' OR language = source_language),
    CHECK (derived_from_id IS NULL OR derived_from_id <> id),
    CHECK (supersedes_id IS NULL OR supersedes_id <> id),
    CHECK (review_status <> 'published'
           OR (reviewed_by IS NOT NULL AND published_at IS NOT NULL)),
    CHECK (NOT is_reference OR review_status <> 'published'),
    CHECK (NOT is_reference OR source IN ('platform', 'import', 'hybrid'))
);

COMMENT ON TABLE core.transcript_versions IS
    'Immutable-by-review transcript layer header: surface / normalized / interpretation.';
COMMENT ON COLUMN core.transcript_versions.content_version_id IS
    'One-to-one detail link to the generic content version chain.';
COMMENT ON COLUMN core.transcript_versions.is_reference IS
    'Platform/imported captions used as prior only; must never be published as final surface.';

CREATE INDEX idx_transcript_versions_item
    ON core.transcript_versions (content_item_uuid, layer, language, created_at DESC);
CREATE INDEX idx_transcript_versions_hash
    ON core.transcript_versions (content_hash);
CREATE INDEX idx_transcript_versions_subtitle
    ON core.transcript_versions (subtitle_version_id);
CREATE INDEX idx_transcript_versions_derived
    ON core.transcript_versions (derived_from_id);

-- The alignment points at the transcript it aligned, not the other way around:
-- one transcript version can have several alignment attempts.
ALTER TABLE core.alignment_versions
    ADD COLUMN IF NOT EXISTS transcript_version_id uuid
    REFERENCES core.transcript_versions(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_alignment_versions_transcript
    ON core.alignment_versions (transcript_version_id);

-- ---------------------------------------------------------------------------
-- 2. Guard: detail must match the generic ContentVersion
-- ---------------------------------------------------------------------------
CREATE FUNCTION core.transcript_versions_guard() RETURNS trigger AS $$
DECLARE
    cv record;
BEGIN
    SELECT content_item_uuid, kind, language, status
      INTO cv
      FROM core.content_versions
     WHERE id = NEW.content_version_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'content_version_id % does not exist', NEW.content_version_id;
    END IF;
    IF cv.kind <> 'transcript' THEN
        RAISE EXCEPTION 'content_version % has kind %, expected transcript', NEW.content_version_id, cv.kind;
    END IF;
    IF cv.content_item_uuid IS DISTINCT FROM NEW.content_item_uuid THEN
        RAISE EXCEPTION 'content_item_uuid mismatch with content_version %', NEW.content_version_id;
    END IF;
    IF cv.language IS DISTINCT FROM NEW.language THEN
        RAISE EXCEPTION 'language mismatch with content_version %', NEW.content_version_id;
    END IF;
    IF NEW.review_status = 'published' AND cv.status <> 'published' THEN
        RAISE EXCEPTION 'transcript cannot be published before content_version %', NEW.content_version_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_transcript_versions_guard
    BEFORE INSERT OR UPDATE ON core.transcript_versions
    FOR EACH ROW EXECUTE FUNCTION core.transcript_versions_guard();

-- Reviewed/published versions are immutable in content; status/review fields may move.
CREATE FUNCTION core.transcript_versions_immutable() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'transcript_versions rows are never deleted (id=%)', OLD.id;
    END IF;
    IF OLD.review_status IN ('reviewed', 'published', 'rejected') AND (
           NEW.content_version_id IS DISTINCT FROM OLD.content_version_id
        OR NEW.content_item_uuid IS DISTINCT FROM OLD.content_item_uuid
        OR NEW.segment_id IS DISTINCT FROM OLD.segment_id
        OR NEW.source_language IS DISTINCT FROM OLD.source_language
        OR NEW.language IS DISTINCT FROM OLD.language
        OR NEW.layer IS DISTINCT FROM OLD.layer
        OR NEW.subtitle_version_id IS DISTINCT FROM OLD.subtitle_version_id
        OR NEW.derived_from_id IS DISTINCT FROM OLD.derived_from_id
        OR NEW.supersedes_id IS DISTINCT FROM OLD.supersedes_id
        OR NEW.source IS DISTINCT FROM OLD.source
        OR NEW.source_detail IS DISTINCT FROM OLD.source_detail
        OR NEW.confidence IS DISTINCT FROM OLD.confidence
        OR NEW.coverage IS DISTINCT FROM OLD.coverage
        OR NEW.content_hash IS DISTINCT FROM OLD.content_hash
        OR NEW.model_version IS DISTINCT FROM OLD.model_version
        OR NEW.prompt_version IS DISTINCT FROM OLD.prompt_version
    ) THEN
        RAISE EXCEPTION 'transcript version content is immutable after review (id=%)', OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_transcript_versions_immutable
    BEFORE UPDATE OR DELETE ON core.transcript_versions
    FOR EACH ROW EXECUTE FUNCTION core.transcript_versions_immutable();

-- ---------------------------------------------------------------------------
-- 3. Transcript tokens
-- ---------------------------------------------------------------------------
CREATE TABLE core.transcript_tokens (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    transcript_version_id uuid NOT NULL
                         REFERENCES core.transcript_versions(id) ON DELETE CASCADE,
    ordinal              integer NOT NULL CHECK (ordinal >= 0),
    token_kind           text NOT NULL
                         CHECK (token_kind IN ('word', 'filler', 'pause', 'noise', 'laughter', 'other')),
    surface              text NOT NULL CHECK (length(surface) BETWEEN 1 AND 500),
    normalized           text,
    start_ms             integer CHECK (start_ms >= 0),
    end_ms               integer,
    speaker_id           uuid REFERENCES public.speakers(id) ON DELETE SET NULL,
    utterance_id         uuid REFERENCES public.utterances(id) ON DELETE SET NULL,
    alignment_unit_id    uuid REFERENCES core.alignment_units(id) ON DELETE SET NULL,
    word_occurrence_id   uuid REFERENCES public.word_occurrences(id) ON DELETE SET NULL,
    lemma_id             uuid REFERENCES core.lemmas(id) ON DELETE SET NULL,
    word_form_id         uuid REFERENCES core.word_forms(id) ON DELETE SET NULL,
    confidence           numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    flags                text[] NOT NULL DEFAULT '{}'::text[],
    alternatives         jsonb NOT NULL DEFAULT '[]'::jsonb
                         CHECK (jsonb_typeof(alternatives) = 'array'),
    notes                text,
    source               text NOT NULL DEFAULT 'asr'
                         CHECK (source IN ('platform', 'asr', 'llm', 'human', 'hybrid', 'import')),
    review_status        text NOT NULL DEFAULT 'draft'
                         CHECK (review_status IN ('draft', 'machine', 'in_review', 'reviewed', 'published', 'rejected')),
    is_uncertain         boolean NOT NULL DEFAULT false,
    char_start           integer CHECK (char_start >= 0),
    char_end             integer,
    metadata             jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at           timestamptz NOT NULL DEFAULT now(),
    UNIQUE (transcript_version_id, ordinal),
    CHECK ((start_ms IS NULL AND end_ms IS NULL)
           OR (start_ms IS NOT NULL AND end_ms IS NOT NULL AND end_ms > start_ms)),
    CHECK (token_kind <> 'pause' OR start_ms IS NOT NULL),
    CHECK ((char_start IS NULL AND char_end IS NULL)
           OR (char_start IS NOT NULL AND char_end IS NOT NULL AND char_end > char_start)),
    CHECK (flags <@ ARRAY[
        'filler', 'elongation', 'slip', 'repetition', 'repair', 'pause',
        'overlap', 'laughter', 'inaudible', 'unclear', 'partial', 'noise'
    ]::text[]),
    CHECK (NOT is_uncertain OR confidence IS NULL OR confidence < 0.75),
    CHECK (NOT ('inaudible' = ANY(flags))
           OR notes IS NOT NULL
           OR jsonb_array_length(alternatives) > 0)
);

COMMENT ON TABLE core.transcript_tokens IS
    'Per-token surface layer with flags, alternatives, timing, speaker and lexical links.';
COMMENT ON COLUMN core.transcript_tokens.flags IS
    'filler/elongation/slip/repetition/repair/pause/overlap/laughter/inaudible/unclear/partial/noise';
COMMENT ON COLUMN core.transcript_tokens.alternatives IS
    'Low-confidence alternatives: [{text, confidence, source, note}]. Never guess silently.';

CREATE INDEX idx_transcript_tokens_time
    ON core.transcript_tokens (transcript_version_id, start_ms);
CREATE INDEX idx_transcript_tokens_utterance
    ON core.transcript_tokens (utterance_id);
CREATE INDEX idx_transcript_tokens_alignment
    ON core.transcript_tokens (alignment_unit_id);
CREATE INDEX idx_transcript_tokens_lemma
    ON core.transcript_tokens (lemma_id, word_form_id);
CREATE INDEX idx_transcript_tokens_occurrence
    ON core.transcript_tokens (word_occurrence_id);
CREATE INDEX idx_transcript_tokens_flags
    ON core.transcript_tokens USING gin (flags);

-- Token rows follow the parent version's review gate.
CREATE FUNCTION core.transcript_tokens_guard() RETURNS trigger AS $$
DECLARE
    parent record;
    parent_id uuid;
BEGIN
    IF TG_OP = 'DELETE' THEN
        parent_id := OLD.transcript_version_id;
    ELSE
        parent_id := NEW.transcript_version_id;
    END IF;

    SELECT review_status, layer INTO parent
      FROM core.transcript_versions
     WHERE id = parent_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'transcript_version_id % does not exist', parent_id;
    END IF;

    IF TG_OP = 'DELETE' THEN
        IF parent.review_status IN ('reviewed', 'published', 'rejected') THEN
            RAISE EXCEPTION 'tokens of a reviewed/published transcript are immutable';
        END IF;
        RETURN OLD;
    END IF;

    IF parent.review_status IN ('reviewed', 'published', 'rejected') THEN
        RAISE EXCEPTION 'tokens of a reviewed/published transcript are immutable';
    END IF;
    IF parent.layer <> 'surface' AND NEW.flags <> '{}'::text[] THEN
        RAISE EXCEPTION 'only surface tokens may carry speech flags';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.transcript_version_id IS DISTINCT FROM OLD.transcript_version_id THEN
        RAISE EXCEPTION 'tokens cannot move between transcript versions';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_transcript_tokens_guard
    BEFORE INSERT OR UPDATE OR DELETE ON core.transcript_tokens
    FOR EACH ROW EXECUTE FUNCTION core.transcript_tokens_guard();

-- ---------------------------------------------------------------------------
-- 4. Read view: only published transcript versions
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW core.v_transcript_published AS
SELECT tv.id                  AS transcript_version_id,
       tv.content_version_id,
       tv.content_item_uuid,
       tv.segment_id,
       tv.layer,
       tv.language,
       tv.source_language,
       tv.source,
       tv.confidence,
       tv.coverage,
       cv.version_no,
       cv.content_hash,
       cv.published_at,
       p.id                   AS published_pointer_id
  FROM core.transcript_versions tv
  JOIN core.content_versions cv ON cv.id = tv.content_version_id
  JOIN core.published_pointers p ON p.content_version_id = cv.id
 WHERE cv.status = 'published'
   AND tv.review_status = 'published';

COMMIT;

-- ============================================================================
-- Rollback sketch (not executed):
--   ALTER TABLE core.alignment_versions DROP COLUMN IF EXISTS transcript_version_id;
--   DROP VIEW IF EXISTS core.v_transcript_published;
--   DROP TABLE IF EXISTS core.transcript_tokens;
--   DROP FUNCTION IF EXISTS core.transcript_tokens_guard();
--   DROP TABLE IF EXISTS core.transcript_versions;
--   DROP FUNCTION IF EXISTS core.transcript_versions_immutable();
--   DROP FUNCTION IF EXISTS core.transcript_versions_guard();
-- ============================================================================
