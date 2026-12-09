-- ============================================================================
-- DRAFT ONLY — do not execute as a migration.
-- Attempt / error fingerprint schema draft (2026-12-09)
--
-- Depends on:
--   core.content_items        (0015)
--   core.content_versions     (content-version draft)
--   core.transcript_versions  (transcript draft)
--   core.alignment_versions   (0014)
--   users                     (identity baseline)
--   speaking.attempts         (0005; optional link)
--   public.mastery_states     (0001; optional extension)
-- ============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- 1. Error taxonomy
-- ---------------------------------------------------------------------------
CREATE TABLE core.error_types (
    code              text PRIMARY KEY CHECK (length(code) BETWEEN 1 AND 60),
    dimension         text NOT NULL CHECK (length(dimension) BETWEEN 1 AND 60),
    label_zh          text NOT NULL CHECK (length(label_zh) BETWEEN 1 AND 120),
    label_en          text NOT NULL CHECK (length(label_en) BETWEEN 1 AND 120),
    description       text,
    parent_code       text REFERENCES core.error_types(code) ON DELETE SET NULL,
    is_content_error  boolean NOT NULL DEFAULT false,
    severity_default  smallint NOT NULL DEFAULT 2 CHECK (severity_default BETWEEN 1 AND 5),
    metadata          jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (parent_code IS NULL OR parent_code <> code)
);

INSERT INTO core.error_types
    (code, dimension, label_zh, label_en, description, is_content_error, severity_default)
VALUES
    ('spelling', 'spelling', '拼写', 'Spelling', '字母、词形或拼写错误', false, 2),
    ('phonology', 'phonology', '语音', 'Phonology', '音素、重音、连读、弱读、语调', false, 3),
    ('morphology', 'morphology', '形态', 'Morphology', '词缀、屈折、派生', false, 3),
    ('lexical', 'lexical', '词汇', 'Lexical', '词义、搭配、语域', false, 3),
    ('chunk', 'chunk', '语块', 'Chunk', '固定搭配、公式化表达、切分', false, 3),
    ('syntax', 'syntax', '句法', 'Syntax', '结构、语序、从句', false, 3),
    ('semantic_pragmatic', 'semantic_pragmatic', '语义语用', 'Semantic / pragmatic', '指代、意图、言外之意', false, 3),
    ('listening', 'listening', '听辨', 'Listening', '切词、连读、弱读、语速导致的听辨失败', false, 3),
    ('memory', 'memory', '记忆', 'Memory', '遗忘、回忆失败', false, 2),
    ('attention', 'attention', '注意', 'Attention', '漏看、漏听、操作失误', false, 1),
    ('content_or_alignment', 'content_or_alignment', '内容/对齐错误', 'Content / alignment error', '转写、字幕、对齐或答案本身错误；尝试作废', true, 5)
ON CONFLICT (code) DO NOTHING;

CREATE INDEX idx_error_types_dimension ON core.error_types (dimension);
CREATE INDEX idx_error_types_parent ON core.error_types (parent_code);

-- Pair errors are references, not per-user labels.
CREATE TABLE core.error_pairs (
    pair_key         text PRIMARY KEY CHECK (length(pair_key) BETWEEN 1 AND 80),
    error_type_code  text NOT NULL REFERENCES core.error_types(code) ON DELETE RESTRICT,
    left_label       text NOT NULL CHECK (length(left_label) BETWEEN 1 AND 80),
    right_label      text NOT NULL CHECK (length(right_label) BETWEEN 1 AND 80),
    description      text,
    examples         jsonb NOT NULL DEFAULT '[]'::jsonb
                     CHECK (jsonb_typeof(examples) = 'array'),
    metadata         jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at       timestamptz NOT NULL DEFAULT now()
);

INSERT INTO core.error_pairs
    (pair_key, error_type_code, left_label, right_label, description, examples)
VALUES
    ('theta_s', 'phonology', '/θ/', '/s/', '齿间擦音与齿龈擦音混淆', '["think / sink", "three / see"]'),
    ('v_w', 'phonology', '/v/', '/w/', '唇齿擦音与半元音混淆', '["very / wary", "vest / west"]'),
    ('l_r', 'phonology', '/l/', '/r/', '边音与卷舌近音混淆', '["light / right", "play / pray"]'),
    ('want_to_wanna', 'chunk', 'want to', 'wanna', '口语缩减形式识别', '["want to / wanna"]'),
    ('ship_sheep', 'phonology', '/ɪ/', '/iː/', '松紧元音长度混淆', '["ship / sheep", "fit / feet"]')
ON CONFLICT (pair_key) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 2. Cross-modal attempts
-- ---------------------------------------------------------------------------
CREATE TABLE core.attempts (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_attempt_id     text NOT NULL CHECK (length(client_attempt_id) BETWEEN 8 AND 80),
    user_id               uuid REFERENCES users(id) ON DELETE SET NULL,
    anonymous_id          uuid,
    module                text NOT NULL CHECK (length(module) BETWEEN 2 AND 64),
    lens                  text NOT NULL
                          CHECK (lens IN ('preview', 'learn', 'review', 'recite', 'create')),
    target_kind           text NOT NULL
                          CHECK (target_kind IN ('token', 'word', 'chunk', 'sentence', 'segment',
                                                  'paragraph', 'pattern', 'summary', 'structure',
                                                  'passage', 'prompt', 'other')),
    target_id             uuid,
    target_ref            text CHECK (target_ref IS NULL OR length(target_ref) BETWEEN 1 AND 300),
    modality              text NOT NULL
                          CHECK (modality IN ('text', 'subtitle', 'audio', 'video',
                                              'translation', 'speech', 'mixed')),
    mask                  jsonb NOT NULL DEFAULT '{}'::jsonb
                          CHECK (jsonb_typeof(mask) = 'object'),
    response              jsonb NOT NULL DEFAULT '{}'::jsonb
                          CHECK (jsonb_typeof(response) = 'object'),
    correct_answer        jsonb,
    is_correct            boolean,
    score                 numeric(5,2) CHECK (score BETWEEN 0 AND 100),
    error_type_code       text REFERENCES core.error_types(code) ON DELETE SET NULL,
    latency_ms            integer CHECK (latency_ms >= 0),
    hint_used             boolean NOT NULL DEFAULT false,
    hint_count            integer NOT NULL DEFAULT 0 CHECK (hint_count >= 0),
    reveal_only           boolean NOT NULL DEFAULT false,
    recall_first          boolean NOT NULL DEFAULT false,
    content_version_id    uuid NOT NULL REFERENCES core.content_versions(id) ON DELETE RESTRICT,
    alignment_version_id  uuid REFERENCES core.alignment_versions(id) ON DELETE RESTRICT,
    transcript_version_id uuid REFERENCES core.transcript_versions(id) ON DELETE RESTRICT,
    confidence            numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    context               jsonb NOT NULL DEFAULT '{}'::jsonb
                          CHECK (jsonb_typeof(context) = 'object'),
    is_invalid            boolean NOT NULL DEFAULT false,
    invalid_reason        text
                          CHECK (invalid_reason IN ('content_error', 'alignment_error',
                                                    'user_reported', 'system_detected',
                                                    'duplicate', 'other')),
    invalidated_by        uuid REFERENCES users(id) ON DELETE SET NULL,
    invalidated_at        timestamptz,
    scored_at             timestamptz,
    client_ts             timestamptz,
    created_at            timestamptz NOT NULL DEFAULT now(),
    CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL),
    CHECK (NOT (reveal_only AND recall_first)),
    CHECK (target_id IS NOT NULL OR target_ref IS NOT NULL),
    CHECK (NOT hint_used OR hint_count >= 1),
    CHECK (is_invalid OR invalid_reason IS NULL),
    CHECK (NOT is_invalid OR invalid_reason IS NOT NULL),
    CHECK (NOT is_invalid OR invalidated_at IS NOT NULL),
    CHECK (error_type_code IS NULL
           OR error_type_code <> 'content_or_alignment'
           OR is_invalid),
    CHECK (scored_at IS NULL OR is_correct IS NOT NULL OR score IS NOT NULL)
);

COMMENT ON TABLE core.attempts IS
    'Cross-modal attempt record; new attempts bind content_version_id and never silently rebind.';
COMMENT ON COLUMN core.attempts.mask IS
    'Snapshot of what was hidden/scratched at attempt time; not current UI state.';
COMMENT ON COLUMN core.attempts.reveal_only IS
    'Direct reveal = recognition, low weight; mutually exclusive with recall_first.';
COMMENT ON COLUMN core.attempts.recall_first IS
    'Recall before reveal = retrieval practice, high weight; mutually exclusive with reveal_only.';

CREATE UNIQUE INDEX uq_attempts_user_client
    ON core.attempts (user_id, client_attempt_id)
    WHERE user_id IS NOT NULL;
CREATE UNIQUE INDEX uq_attempts_anon_client
    ON core.attempts (anonymous_id, client_attempt_id)
    WHERE anonymous_id IS NOT NULL;
CREATE INDEX idx_attempts_user_time ON core.attempts (user_id, created_at DESC);
CREATE INDEX idx_attempts_anon_time ON core.attempts (anonymous_id, created_at DESC);
CREATE INDEX idx_attempts_content_version ON core.attempts (content_version_id);
CREATE INDEX idx_attempts_alignment_version ON core.attempts (alignment_version_id);
CREATE INDEX idx_attempts_transcript_version ON core.attempts (transcript_version_id);
CREATE INDEX idx_attempts_error_type ON core.attempts (error_type_code, created_at DESC);
CREATE INDEX idx_attempts_target ON core.attempts (target_kind, target_id);
CREATE INDEX idx_attempts_module_lens ON core.attempts (module, lens, created_at DESC);

-- Attempts are append-only except scoring (before scored_at) and one-way invalidation.
CREATE FUNCTION core.attempts_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'core.attempts rows are never deleted (id=%)', OLD.id;
    END IF;

    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.client_attempt_id IS DISTINCT FROM OLD.client_attempt_id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.anonymous_id IS DISTINCT FROM OLD.anonymous_id
       OR NEW.module IS DISTINCT FROM OLD.module
       OR NEW.lens IS DISTINCT FROM OLD.lens
       OR NEW.target_kind IS DISTINCT FROM OLD.target_kind
       OR NEW.target_id IS DISTINCT FROM OLD.target_id
       OR NEW.target_ref IS DISTINCT FROM OLD.target_ref
       OR NEW.modality IS DISTINCT FROM OLD.modality
       OR NEW.mask IS DISTINCT FROM OLD.mask
       OR NEW.response IS DISTINCT FROM OLD.response
       OR NEW.correct_answer IS DISTINCT FROM OLD.correct_answer
       OR NEW.latency_ms IS DISTINCT FROM OLD.latency_ms
       OR NEW.hint_used IS DISTINCT FROM OLD.hint_used
       OR NEW.hint_count IS DISTINCT FROM OLD.hint_count
       OR NEW.reveal_only IS DISTINCT FROM OLD.reveal_only
       OR NEW.recall_first IS DISTINCT FROM OLD.recall_first
       OR NEW.content_version_id IS DISTINCT FROM OLD.content_version_id
       OR NEW.alignment_version_id IS DISTINCT FROM OLD.alignment_version_id
       OR NEW.transcript_version_id IS DISTINCT FROM OLD.transcript_version_id
       OR NEW.context IS DISTINCT FROM OLD.context
       OR NEW.client_ts IS DISTINCT FROM OLD.client_ts
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
    THEN
        RAISE EXCEPTION 'attempt content is immutable (id=%)', OLD.id;
    END IF;

    IF OLD.is_invalid THEN
        IF NEW.is_invalid IS DISTINCT FROM OLD.is_invalid
           OR NEW.invalid_reason IS DISTINCT FROM OLD.invalid_reason
           OR NEW.invalidated_by IS DISTINCT FROM OLD.invalidated_by
           OR NEW.invalidated_at IS DISTINCT FROM OLD.invalidated_at
           OR NEW.is_correct IS DISTINCT FROM OLD.is_correct
           OR NEW.score IS DISTINCT FROM OLD.score
           OR NEW.error_type_code IS DISTINCT FROM OLD.error_type_code
           OR NEW.confidence IS DISTINCT FROM OLD.confidence
           OR NEW.scored_at IS DISTINCT FROM OLD.scored_at
        THEN
            RAISE EXCEPTION 'invalidated attempt is immutable (id=%)', OLD.id;
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.is_invalid THEN
        IF NEW.is_correct IS DISTINCT FROM OLD.is_correct
           OR NEW.score IS DISTINCT FROM OLD.score
           OR NEW.error_type_code IS DISTINCT FROM OLD.error_type_code
           OR NEW.confidence IS DISTINCT FROM OLD.confidence
           OR NEW.scored_at IS DISTINCT FROM OLD.scored_at
        THEN
            RAISE EXCEPTION 'cannot score while invalidating attempt %', OLD.id;
        END IF;
        RETURN NEW;
    END IF;

    IF OLD.scored_at IS NOT NULL AND (
           NEW.is_correct IS DISTINCT FROM OLD.is_correct
        OR NEW.score IS DISTINCT FROM OLD.score
        OR NEW.error_type_code IS DISTINCT FROM OLD.error_type_code
        OR NEW.confidence IS DISTINCT FROM OLD.confidence
        OR NEW.scored_at IS DISTINCT FROM OLD.scored_at
    ) THEN
        RAISE EXCEPTION 'attempt % is already scored', OLD.id;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_attempts_guard
    BEFORE UPDATE OR DELETE ON core.attempts
    FOR EACH ROW EXECUTE FUNCTION core.attempts_guard();

-- ---------------------------------------------------------------------------
-- 3. Multiple errors per attempt
-- ---------------------------------------------------------------------------
CREATE TABLE core.attempt_errors (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    attempt_id       uuid NOT NULL REFERENCES core.attempts(id) ON DELETE CASCADE,
    error_type_code  text NOT NULL REFERENCES core.error_types(code) ON DELETE RESTRICT,
    is_primary       boolean NOT NULL DEFAULT false,
    severity         smallint NOT NULL DEFAULT 2 CHECK (severity BETWEEN 1 AND 5),
    pair_key         text REFERENCES core.error_pairs(pair_key) ON DELETE SET NULL,
    evidence         jsonb NOT NULL DEFAULT '{}'::jsonb
                     CHECK (jsonb_typeof(evidence) = 'object'),
    source           text NOT NULL CHECK (source IN ('rule', 'ai', 'human', 'self_report')),
    confidence       numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (attempt_id, error_type_code)
);

CREATE UNIQUE INDEX uq_attempt_errors_primary
    ON core.attempt_errors (attempt_id)
    WHERE is_primary;
CREATE INDEX idx_attempt_errors_type ON core.attempt_errors (error_type_code);
CREATE INDEX idx_attempt_errors_pair ON core.attempt_errors (pair_key);

-- ---------------------------------------------------------------------------
-- 4. Fingerprint view
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW core.v_attempt_error_fingerprints AS
WITH exploded AS (
    SELECT a.id,
           a.user_id,
           a.anonymous_id,
           a.module,
           a.lens,
           COALESCE(ae.error_type_code, a.error_type_code) AS error_type_code,
           ae.pair_key,
           a.target_kind,
           COALESCE(NULLIF(a.target_ref, ''), a.target_id::text) AS target_ref,
           a.modality,
           a.latency_ms,
           a.hint_used,
           a.reveal_only,
           a.recall_first,
           a.confidence,
           a.context->>'speed'      AS speed_bucket,
           a.context->>'accent'     AS accent,
           a.context->>'linking'    AS linking,
           a.context->>'weak_form'  AS weak_form,
           a.context->>'chunk'      AS chunk_context,
           a.created_at
      FROM core.attempts a
      LEFT JOIN core.attempt_errors ae ON ae.attempt_id = a.id
     WHERE a.is_invalid = false
)
SELECT user_id,
       anonymous_id,
       module,
       lens,
       error_type_code,
       pair_key,
       target_kind,
       target_ref,
       modality,
       speed_bucket,
       accent,
       linking,
       weak_form,
       chunk_context,
       count(DISTINCT id)                                   AS attempt_count,
       count(*)                                             AS error_count,
       min(created_at)                                      AS first_at,
       max(created_at)                                      AS last_at,
       avg(latency_ms)::numeric(10,1)                       AS avg_latency_ms,
       avg(CASE WHEN hint_used THEN 1.0 ELSE 0.0 END)::numeric(4,3)      AS hint_rate,
       avg(CASE WHEN reveal_only THEN 1.0 ELSE 0.0 END)::numeric(4,3)    AS reveal_only_rate,
       avg(CASE WHEN recall_first THEN 1.0 ELSE 0.0 END)::numeric(4,3)   AS recall_first_rate,
       avg(confidence)::numeric(4,3)                        AS avg_confidence
  FROM exploded
 WHERE error_type_code IS NOT NULL
 GROUP BY user_id, anonymous_id, module, lens, error_type_code, pair_key,
          target_kind, target_ref, modality, speed_bucket, accent, linking,
          weak_form, chunk_context;

COMMENT ON VIEW core.v_attempt_error_fingerprints IS
    'Per-user error fingerprint over valid attempts; invalid/content-error attempts excluded.';

-- ---------------------------------------------------------------------------
-- 5. Optional links / extensions
-- ---------------------------------------------------------------------------
ALTER TABLE speaking.attempts
    ADD COLUMN IF NOT EXISTS learning_attempt_id uuid
    REFERENCES core.attempts(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_speaking_attempts_learning
    ON speaking.attempts (learning_attempt_id);

-- Recommended in a separate mastery migration after research sign-off:
-- ALTER TABLE public.mastery_states ADD COLUMN IF NOT EXISTS model_version text;
-- ALTER TABLE public.mastery_states ADD COLUMN IF NOT EXISTS decay_half_life_days numeric(6,2);
-- ALTER TABLE public.mastery_states ADD COLUMN IF NOT EXISTS last_evidence_at timestamptz;

COMMIT;

-- ============================================================================
-- Rollback sketch (not executed):
--   ALTER TABLE speaking.attempts DROP COLUMN IF EXISTS learning_attempt_id;
--   DROP VIEW IF EXISTS core.v_attempt_error_fingerprints;
--   DROP TABLE IF EXISTS core.attempt_errors;
--   DROP TABLE IF EXISTS core.attempts;
--   DROP TABLE IF EXISTS core.error_pairs;
--   DROP TABLE IF EXISTS core.error_types;
-- ============================================================================
