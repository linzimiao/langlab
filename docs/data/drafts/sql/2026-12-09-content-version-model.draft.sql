-- ============================================================================
-- DRAFT ONLY — do not execute as a migration.
-- Generic content version model draft (2026-12-09)
--
-- Depends on:
--   core.content_items       (0015)
--   users                   (identity baseline)
--   guidance.knowledge_entries (0008; optional extension)
--
-- This file is intentionally additive. The transcript draft depends on
-- core.content_versions / core.published_pointers created here.
-- ============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- 1. Content versions (created before change_sets to avoid a circular FK)
-- ---------------------------------------------------------------------------
CREATE TABLE core.content_versions (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    content_item_uuid  uuid NOT NULL REFERENCES core.content_items(id) ON DELETE RESTRICT,
    kind               text NOT NULL CHECK (length(kind) BETWEEN 1 AND 60),
    language           text NOT NULL DEFAULT 'en' CHECK (length(language) BETWEEN 2 AND 16),
    version_no         integer NOT NULL CHECK (version_no > 0),
    parent_version_id  uuid REFERENCES core.content_versions(id) ON DELETE RESTRICT,
    change_set_id      uuid,
    status             text NOT NULL DEFAULT 'draft'
                       CHECK (status IN ('draft', 'reviewed', 'published', 'superseded', 'rejected', 'retracted')),
    content_hash       char(64) NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    payload            jsonb NOT NULL DEFAULT '{}'::jsonb
                       CHECK (jsonb_typeof(payload) = 'object'),
    payload_ref        text,
    source             text NOT NULL
                       CHECK (source IN ('human', 'ai', 'llm', 'asr', 'platform', 'import', 'hybrid', 'system')),
    model_version      text,
    prompt_version     text,
    confidence         numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    review_note        text,
    reviewed_by        uuid REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at        timestamptz,
    published_at       timestamptz,
    created_by         uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at         timestamptz NOT NULL DEFAULT now(),
    metadata           jsonb NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (content_item_uuid, kind, language, version_no),
    CHECK (parent_version_id IS NULL OR parent_version_id <> id),
    CHECK (status <> 'published'
           OR (published_at IS NOT NULL
               AND (reviewed_by IS NOT NULL OR source IN ('system', 'import')))),
    CHECK (status <> 'rejected' OR review_note IS NOT NULL)
);

COMMENT ON TABLE core.content_versions IS
    'Immutable canonical version node; PublishedPointer decides which version learners see.';
COMMENT ON COLUMN core.content_versions.payload_ref IS
    'Reference to a detail/legacy payload, e.g. subtitle_version:<uuid>; detail tables use content_version_id.';

CREATE INDEX idx_content_versions_item
    ON core.content_versions (content_item_uuid, kind, language, status, version_no DESC);
CREATE INDEX idx_content_versions_hash
    ON core.content_versions (content_hash);
CREATE INDEX idx_content_versions_change_set
    ON core.content_versions (change_set_id);
CREATE INDEX idx_content_versions_parent
    ON core.content_versions (parent_version_id);

-- ---------------------------------------------------------------------------
-- 2. Change sets (reviewable proposals)
-- ---------------------------------------------------------------------------
CREATE TABLE core.change_sets (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    content_item_uuid       uuid NOT NULL REFERENCES core.content_items(id) ON DELETE RESTRICT,
    kind                    text NOT NULL CHECK (length(kind) BETWEEN 1 AND 60),
    language                text CHECK (language IS NULL OR length(language) BETWEEN 2 AND 16),
    title                   text NOT NULL CHECK (length(title) BETWEEN 1 AND 300),
    description             text,
    author_id               uuid REFERENCES users(id) ON DELETE SET NULL,
    author_kind             text NOT NULL CHECK (author_kind IN ('user', 'ai', 'system', 'import')),
    source                  text,
    status                  text NOT NULL DEFAULT 'draft'
                            CHECK (status IN ('draft', 'in_review', 'approved', 'rejected', 'merged', 'abandoned')),
    diff                    jsonb NOT NULL DEFAULT '{}'::jsonb
                            CHECK (jsonb_typeof(diff) = 'object'),
    impact_analysis         jsonb NOT NULL DEFAULT '{}'::jsonb
                            CHECK (jsonb_typeof(impact_analysis) = 'object'),
    base_content_version_id uuid REFERENCES core.content_versions(id) ON DELETE RESTRICT,
    reviewed_by             uuid REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at             timestamptz,
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    CHECK (status <> 'approved' OR reviewed_by IS NOT NULL),
    CHECK (status <> 'rejected' OR description IS NOT NULL)
);

COMMENT ON TABLE core.change_sets IS
    'A reviewable change batch with diff and impact analysis; becomes a ContentVersion when approved.';

CREATE INDEX idx_change_sets_item
    ON core.change_sets (content_item_uuid, status, created_at DESC);
CREATE INDEX idx_change_sets_author
    ON core.change_sets (author_id);
CREATE INDEX idx_change_sets_base
    ON core.change_sets (base_content_version_id);

ALTER TABLE core.content_versions
    ADD CONSTRAINT fk_content_versions_change_set
    FOREIGN KEY (change_set_id) REFERENCES core.change_sets(id) ON DELETE SET NULL;

CREATE FUNCTION core.change_sets_guard() RETURNS trigger AS $$
DECLARE
    cv record;
BEGIN
    IF NEW.base_content_version_id IS NULL THEN
        RETURN NEW;
    END IF;
    SELECT content_item_uuid, kind INTO cv
      FROM core.content_versions
     WHERE id = NEW.base_content_version_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'base_content_version_id % does not exist', NEW.base_content_version_id;
    END IF;
    IF cv.content_item_uuid IS DISTINCT FROM NEW.content_item_uuid THEN
        RAISE EXCEPTION 'base version belongs to another content item';
    END IF;
    IF cv.kind IS DISTINCT FROM NEW.kind THEN
        RAISE EXCEPTION 'base version kind % does not match change set kind %', cv.kind, NEW.kind;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_change_sets_guard
    BEFORE INSERT OR UPDATE ON core.change_sets
    FOR EACH ROW EXECUTE FUNCTION core.change_sets_guard();

-- ---------------------------------------------------------------------------
-- 3. Content version guard / status machine / immutability
-- ---------------------------------------------------------------------------
CREATE FUNCTION core.content_versions_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.status IS DISTINCT FROM OLD.status THEN
        IF NOT (
            (OLD.status = 'draft' AND NEW.status IN ('reviewed', 'rejected'))
            OR (OLD.status = 'reviewed' AND NEW.status IN ('published', 'rejected'))
            OR (OLD.status = 'published' AND NEW.status IN ('superseded', 'retracted'))
        ) THEN
            RAISE EXCEPTION 'illegal content version status transition % -> %', OLD.status, NEW.status;
        END IF;
    END IF;
    IF NEW.status = 'published' AND NEW.published_at IS NULL THEN
        NEW.published_at := now();
    END IF;
    IF NEW.parent_version_id IS NOT NULL THEN
        IF NEW.parent_version_id = NEW.id THEN
            RAISE EXCEPTION 'content version cannot parent itself';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_content_versions_guard
    BEFORE INSERT OR UPDATE ON core.content_versions
    FOR EACH ROW EXECUTE FUNCTION core.content_versions_guard();

CREATE FUNCTION core.content_versions_immutable() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'content_versions rows are never deleted (id=%)', OLD.id;
    END IF;
    IF OLD.status <> 'draft' AND (
           NEW.content_item_uuid IS DISTINCT FROM OLD.content_item_uuid
        OR NEW.kind IS DISTINCT FROM OLD.kind
        OR NEW.language IS DISTINCT FROM OLD.language
        OR NEW.version_no IS DISTINCT FROM OLD.version_no
        OR NEW.parent_version_id IS DISTINCT FROM OLD.parent_version_id
        OR NEW.change_set_id IS DISTINCT FROM OLD.change_set_id
        OR NEW.content_hash IS DISTINCT FROM OLD.content_hash
        OR NEW.payload IS DISTINCT FROM OLD.payload
        OR NEW.payload_ref IS DISTINCT FROM OLD.payload_ref
        OR NEW.source IS DISTINCT FROM OLD.source
        OR NEW.model_version IS DISTINCT FROM OLD.model_version
        OR NEW.prompt_version IS DISTINCT FROM OLD.prompt_version
    ) THEN
        RAISE EXCEPTION 'content version payload is immutable after draft (id=%)', OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_content_versions_immutable
    BEFORE UPDATE OR DELETE ON core.content_versions
    FOR EACH ROW EXECUTE FUNCTION core.content_versions_immutable();

-- ---------------------------------------------------------------------------
-- 4. Append-only status event log
-- ---------------------------------------------------------------------------
CREATE TABLE core.content_version_status_events (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    content_version_id uuid NOT NULL REFERENCES core.content_versions(id) ON DELETE RESTRICT,
    from_status        text,
    to_status          text NOT NULL,
    actor_id           uuid REFERENCES users(id) ON DELETE SET NULL,
    reason             text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    CHECK (from_status IS NULL OR from_status <> to_status)
);

CREATE INDEX idx_content_version_status_events_version
    ON core.content_version_status_events (content_version_id, created_at);
CREATE INDEX idx_content_version_status_events_to
    ON core.content_version_status_events (to_status, created_at);

CREATE FUNCTION core.content_version_status_events_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'content_version_status_events is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_content_version_status_events_append_only
    BEFORE UPDATE OR DELETE ON core.content_version_status_events
    FOR EACH ROW EXECUTE FUNCTION core.content_version_status_events_append_only();

-- ---------------------------------------------------------------------------
-- 5. Published pointers (single source of visibility)
-- ---------------------------------------------------------------------------
CREATE TABLE core.published_pointers (
    id                           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    content_item_uuid            uuid NOT NULL REFERENCES core.content_items(id) ON DELETE RESTRICT,
    kind                         text NOT NULL CHECK (length(kind) BETWEEN 1 AND 60),
    language                     text NOT NULL CHECK (length(language) BETWEEN 2 AND 16),
    content_version_id           uuid NOT NULL REFERENCES core.content_versions(id) ON DELETE RESTRICT,
    previous_content_version_id  uuid REFERENCES core.content_versions(id) ON DELETE SET NULL,
    published_by                 uuid REFERENCES users(id) ON DELETE SET NULL,
    published_at                 timestamptz NOT NULL DEFAULT now(),
    updated_at                   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (content_item_uuid, kind, language)
);

COMMENT ON TABLE core.published_pointers IS
    'One current published ContentVersion per (content item, kind, language); never deleted.';

CREATE FUNCTION core.published_pointer_guard() RETURNS trigger AS $$
DECLARE
    cv record;
BEGIN
    SELECT content_item_uuid, kind, language, status INTO cv
      FROM core.content_versions
     WHERE id = NEW.content_version_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'content_version_id % does not exist', NEW.content_version_id;
    END IF;
    IF cv.status <> 'published' THEN
        RAISE EXCEPTION 'pointer target % is not published', NEW.content_version_id;
    END IF;
    IF cv.content_item_uuid IS DISTINCT FROM NEW.content_item_uuid
       OR cv.kind IS DISTINCT FROM NEW.kind
       OR cv.language IS DISTINCT FROM NEW.language THEN
        RAISE EXCEPTION 'pointer key does not match target version';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_published_pointer_guard
    BEFORE INSERT OR UPDATE ON core.published_pointers
    FOR EACH ROW EXECUTE FUNCTION core.published_pointer_guard();

CREATE OR REPLACE VIEW core.v_published_contents AS
SELECT p.content_item_uuid,
       p.kind,
       p.language,
       v.id             AS content_version_id,
       v.version_no,
       v.content_hash,
       v.payload,
       v.payload_ref,
       v.source,
       v.model_version,
       v.confidence,
       v.published_at,
       p.id             AS published_pointer_id
  FROM core.published_pointers p
  JOIN core.content_versions v ON v.id = p.content_version_id
 WHERE v.status = 'published';

-- ---------------------------------------------------------------------------
-- 6. Personal overlays and snapshots (never canonical)
-- ---------------------------------------------------------------------------
CREATE TABLE core.personal_overlays (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content_item_uuid       uuid NOT NULL REFERENCES core.content_items(id) ON DELETE CASCADE,
    kind                    text NOT NULL CHECK (length(kind) BETWEEN 1 AND 60),
    language                text NOT NULL CHECK (length(language) BETWEEN 2 AND 16),
    base_content_version_id uuid REFERENCES core.content_versions(id) ON DELETE SET NULL,
    overlay                 jsonb NOT NULL DEFAULT '{}'::jsonb
                            CHECK (jsonb_typeof(overlay) = 'object'),
    overlay_hash            char(64) CHECK (overlay_hash IS NULL OR overlay_hash ~ '^[0-9a-f]{64}$'),
    status                  text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, content_item_uuid, kind, language)
);

COMMENT ON TABLE core.personal_overlays IS
    'Per-user private changes; never published, never referenced by published_pointers.';

CREATE TABLE core.personal_snapshots (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id            uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content_item_uuid  uuid REFERENCES core.content_items(id) ON DELETE SET NULL,
    lens               text CHECK (lens IN ('preview', 'learn', 'review', 'recite', 'create')),
    state              jsonb NOT NULL DEFAULT '{}'::jsonb
                       CHECK (jsonb_typeof(state) = 'object'),
    state_hash         char(64) CHECK (state_hash IS NULL OR state_hash ~ '^[0-9a-f]{64}$'),
    reason             text NOT NULL DEFAULT 'auto'
                       CHECK (reason IN ('auto', 'manual', 'undo', 'restore', 'lens_switch')),
    created_at         timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_personal_snapshots_user_item
    ON core.personal_snapshots (user_id, content_item_uuid, created_at DESC);
CREATE INDEX idx_personal_snapshots_user
    ON core.personal_snapshots (user_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- 7. Derived artifacts and pins
-- ---------------------------------------------------------------------------
CREATE TABLE core.derived_artifacts (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    content_item_uuid  uuid REFERENCES core.content_items(id) ON DELETE CASCADE,
    kind               text NOT NULL CHECK (length(kind) BETWEEN 1 AND 60),
    input_version_ids  uuid[] NOT NULL DEFAULT '{}'::uuid[],
    model_version      text NOT NULL,
    algorithm_version  text,
    recompute_key      text NOT NULL CHECK (length(recompute_key) BETWEEN 1 AND 300),
    payload            jsonb NOT NULL DEFAULT '{}'::jsonb,
    confidence         numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    status             text NOT NULL DEFAULT 'fresh' CHECK (status IN ('fresh', 'stale', 'failed')),
    computed_at        timestamptz NOT NULL DEFAULT now(),
    stale_at           timestamptz,
    created_at         timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_derived_artifacts_item
    ON core.derived_artifacts (content_item_uuid, kind, computed_at DESC);
CREATE INDEX idx_derived_artifacts_status
    ON core.derived_artifacts (status);
CREATE INDEX idx_derived_artifacts_inputs
    ON core.derived_artifacts USING gin (input_version_ids);

CREATE TABLE core.content_pins (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    content_item_uuid  uuid NOT NULL REFERENCES core.content_items(id) ON DELETE CASCADE,
    content_version_id uuid NOT NULL REFERENCES core.content_versions(id) ON DELETE RESTRICT,
    scope              text NOT NULL CHECK (scope IN ('material', 'knowledge_entry', 'playlist', 'segment', 'other')),
    scope_ref          text NOT NULL CHECK (length(scope_ref) BETWEEN 1 AND 300),
    pinned_by          uuid REFERENCES users(id) ON DELETE SET NULL,
    reason             text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    UNIQUE (content_item_uuid, scope, scope_ref)
);

COMMENT ON TABLE core.content_pins IS
    'Pins a specific definition version to a scope; knowledge-entry pins may cross content items.';

-- ---------------------------------------------------------------------------
-- 8. Existing knowledge entries become a projection of a content version
-- ---------------------------------------------------------------------------
ALTER TABLE guidance.knowledge_entries
    ADD COLUMN IF NOT EXISTS content_version_id uuid
    REFERENCES core.content_versions(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_knowledge_entries_content_version
    ON guidance.knowledge_entries (content_version_id);

-- When listening.material_briefs from ADR 0022 lands, add:
-- ALTER TABLE listening.material_briefs
--     ADD COLUMN content_version_id uuid REFERENCES core.content_versions(id) ON DELETE RESTRICT;
-- ALTER TABLE listening.material_briefs
--     ADD COLUMN transcript_version_id uuid REFERENCES core.transcript_versions(id) ON DELETE RESTRICT;
-- CREATE UNIQUE INDEX uq_material_briefs_content_version
--     ON listening.material_briefs (content_version_id) WHERE content_version_id IS NOT NULL;

COMMIT;

-- ============================================================================
-- Rollback sketch (not executed):
--   DROP VIEW IF EXISTS core.v_published_contents;
--   DROP TABLE IF EXISTS core.content_pins;
--   DROP TABLE IF EXISTS core.derived_artifacts;
--   DROP TABLE IF EXISTS core.personal_snapshots;
--   DROP TABLE IF EXISTS core.personal_overlays;
--   DROP TABLE IF EXISTS core.published_pointers;
--   DROP TABLE IF EXISTS core.content_version_status_events;
--   DROP TABLE IF EXISTS core.change_sets;
--   ALTER TABLE guidance.knowledge_entries DROP COLUMN IF EXISTS content_version_id;
--   DROP TABLE IF EXISTS core.content_versions;
-- ============================================================================
