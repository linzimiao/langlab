"""Preview workbench slice: structure tree, arbitrary anchors, personal layer.

Revision ID: 0017_workbench_slice
Revises: 0016_envelope_lexicon
Create Date: 2026-12-09

Additive only. The legacy ``public.segments`` row is untouched; the workbench
tree lives in ``core.structure_segments`` and is versioned through the new
``core.content_versions`` table. Personal state is keyed by an anonymous
viewer id so the demo does not require accounts.
"""

from __future__ import annotations

from alembic import op

revision = "0017_workbench_slice"
down_revision = "0016_envelope_lexicon"
branch_labels = None
depends_on = None

WORKBENCH_EVENTS = (
    "workbench_open",
    "workbench_close",
    "lens_switch",
    "selection_change",
    "viewport_change",
    "stage_dock_change",
    "track_visibility_change",
    "object_action",
    "annotation_created",
    "annotation_updated",
    "mask_applied",
    "split_created",
    "merge_created",
    "personal_overlay_exported",
    "personal_overlay_deleted",
    "definition_ref_upgraded",
    "playback_seek",
    "layer_change",
    "loop_change",
    "rate_change",
)

LEGACY_EVENTS = (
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
    "level_mode",
    "unit_click",
    "loop_start",
    "loop_complete",
    "replay",
    "sentence_complete",
    "feedback",
    "session_end",
)


def _event_check(events: tuple[str, ...]) -> str:
    listed = ", ".join(f"'{event}'" for event in events)
    return f"CHECK (event_type IN ({listed}))"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE core.content_versions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            content_item_uuid uuid NOT NULL REFERENCES core.content_items(id) ON DELETE RESTRICT,
            kind text NOT NULL CHECK (kind IN (
                'structure', 'transcript', 'alignment', 'knowledge_entry', 'brief', 'playlist'
            )),
            version_no integer NOT NULL CHECK (version_no > 0),
            status text NOT NULL DEFAULT 'draft' CHECK (status IN (
                'draft', 'reviewed', 'published', 'superseded', 'rejected', 'retracted'
            )),
            parent_version_id uuid REFERENCES core.content_versions(id) ON DELETE RESTRICT,
            payload jsonb NOT NULL DEFAULT '{}'::jsonb,
            content_hash char(64),
            created_at timestamptz NOT NULL DEFAULT now(),
            published_at timestamptz,
            UNIQUE (content_item_uuid, kind, version_no)
        )
        """
    )
    op.execute("CREATE INDEX idx_content_versions_item_kind ON core.content_versions(content_item_uuid, kind, version_no DESC)")
    op.execute("CREATE INDEX idx_content_versions_parent ON core.content_versions(parent_version_id)")

    op.execute(
        """
        CREATE TABLE core.structure_segments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            segment_uid uuid NOT NULL,
            content_version_id uuid NOT NULL REFERENCES core.content_versions(id) ON DELETE RESTRICT,
            material_content_item_uuid uuid NOT NULL REFERENCES core.content_items(id) ON DELETE RESTRICT,
            parent_id uuid REFERENCES core.structure_segments(id) ON DELETE RESTRICT,
            parent_uid uuid,
            level text NOT NULL CHECK (level IN (
                'material', 'chapter', 'paragraph', 'sentence', 'chunk', 'word',
                'morpheme', 'letter_cluster', 'summary'
            )),
            ordinal integer NOT NULL CHECK (ordinal >= 0),
            stable_key text NOT NULL,
            path text NOT NULL,
            start_ms integer,
            end_ms integer,
            start_token_ordinal integer,
            end_token_ordinal integer,
            char_start integer,
            char_end integer,
            text_surface text,
            text_normalized text,
            label text,
            language text NOT NULL DEFAULT 'en',
            anchor_status text NOT NULL DEFAULT 'aligned' CHECK (anchor_status IN (
                'aligned', 'timed', 'derived', 'fallback'
            )),
            alignment_unit_id uuid,
            primary_token_id uuid,
            knowledge_entry_id uuid,
            definition_ref uuid REFERENCES core.content_versions(id) ON DELETE RESTRICT,
            source text NOT NULL DEFAULT 'import' CHECK (source IN (
                'human', 'ai', 'llm', 'asr', 'platform', 'import', 'hybrid'
            )),
            model_version text,
            confidence numeric(4,3) CHECK (confidence >= 0 AND confidence <= 1),
            review_status text NOT NULL DEFAULT 'draft' CHECK (review_status IN (
                'draft', 'ai_draft', 'in_review', 'approved', 'rejected'
            )),
            derived_from_id uuid REFERENCES core.structure_segments(id) ON DELETE SET NULL,
            flags jsonb NOT NULL DEFAULT '{}'::jsonb,
            metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (content_version_id, segment_uid),
            UNIQUE (content_version_id, stable_key),
            CHECK (parent_id IS NULL OR parent_id <> id),
            CHECK (start_ms IS NULL OR end_ms IS NULL OR end_ms > start_ms),
            CHECK (char_start IS NULL OR char_end IS NULL OR char_end > char_start)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_structure_material_root ON core.structure_segments(content_version_id) "
        "WHERE level = 'material'"
    )
    op.execute("CREATE INDEX idx_structure_parent ON core.structure_segments(content_version_id, parent_id, ordinal)")
    op.execute("CREATE INDEX idx_structure_level_time ON core.structure_segments(content_version_id, level, start_ms)")
    op.execute("CREATE INDEX idx_structure_uid ON core.structure_segments(material_content_item_uuid, segment_uid)")
    op.execute("CREATE INDEX idx_structure_parent_uid ON core.structure_segments(parent_uid)")
    op.execute("CREATE INDEX idx_structure_definition ON core.structure_segments(definition_ref)")
    op.execute("CREATE INDEX idx_structure_parent_id ON core.structure_segments(parent_id)")
    op.execute("CREATE INDEX idx_structure_derived ON core.structure_segments(derived_from_id)")

    op.execute(
        """
        CREATE TABLE core.annotations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner_key text NOT NULL CHECK (length(owner_key) BETWEEN 8 AND 80),
            material_content_item_uuid uuid NOT NULL REFERENCES core.content_items(id) ON DELETE RESTRICT,
            kind text NOT NULL CHECK (kind IN (
                'note', 'question', 'mask', 'split', 'merge', 'bookmark', 'proposal'
            )),
            body text,
            language text,
            payload jsonb NOT NULL DEFAULT '{}'::jsonb,
            visibility text NOT NULL DEFAULT 'private' CHECK (visibility IN ('private', 'shared')),
            status text NOT NULL DEFAULT 'active' CHECK (status IN (
                'active', 'resolved', 'archived', 'merged', 'rejected'
            )),
            provenance text NOT NULL DEFAULT 'human' CHECK (provenance IN ('human', 'ai', 'import')),
            model_version text,
            prompt_version text,
            confidence numeric(4,3) CHECK (confidence >= 0 AND confidence <= 1),
            review_status text NOT NULL DEFAULT 'none' CHECK (review_status IN (
                'none', 'ai_draft', 'human_reviewed', 'rejected'
            )),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX idx_annotations_owner_material ON core.annotations(owner_key, material_content_item_uuid, created_at DESC)")
    op.execute("CREATE INDEX idx_annotations_material_kind ON core.annotations(material_content_item_uuid, kind, status)")

    op.execute(
        """
        CREATE TABLE core.annotation_targets (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            annotation_id uuid NOT NULL REFERENCES core.annotations(id) ON DELETE CASCADE,
            segment_uid uuid NOT NULL,
            content_version_id uuid NOT NULL REFERENCES core.content_versions(id) ON DELETE RESTRICT,
            anchor_kind text NOT NULL DEFAULT 'object' CHECK (anchor_kind IN ('object', 'range', 'mask')),
            level text NOT NULL,
            start_ms integer,
            end_ms integer,
            start_token_ordinal integer,
            end_token_ordinal integer,
            char_start integer,
            char_end integer,
            surface_snapshot text,
            resolution text NOT NULL DEFAULT 'exact' CHECK (resolution IN ('exact', 'moved', 'missing')),
            metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (annotation_id, segment_uid, content_version_id, start_ms, end_ms)
        )
        """
    )
    op.execute("CREATE INDEX idx_annotation_targets_segment ON core.annotation_targets(content_version_id, segment_uid)")

    op.execute(
        """
        CREATE TABLE core.personal_overlays (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner_key text NOT NULL CHECK (length(owner_key) BETWEEN 8 AND 80),
            material_content_item_uuid uuid NOT NULL REFERENCES core.content_items(id) ON DELETE CASCADE,
            kind text NOT NULL CHECK (kind IN (
                'viewport', 'lens_preset', 'track_preference', 'mask_layer',
                'structure_edit', 'note_layer', 'layout_mode'
            )),
            lens text,
            base_version_id uuid NOT NULL REFERENCES core.content_versions(id) ON DELETE RESTRICT,
            origin text NOT NULL DEFAULT 'personal' CHECK (origin IN ('personal', 'suggested', 'published')),
            status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'submitted', 'accepted', 'rejected')),
            proposed_change jsonb NOT NULL DEFAULT '{}'::jsonb,
            overlay jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX idx_personal_overlays_owner ON core.personal_overlays(owner_key, material_content_item_uuid, kind)")
    op.execute("CREATE INDEX idx_personal_overlays_material ON core.personal_overlays(material_content_item_uuid)")
    op.execute("CREATE INDEX idx_personal_overlays_base_version ON core.personal_overlays(base_version_id)")
    op.execute("CREATE UNIQUE INDEX uq_personal_viewport ON core.personal_overlays(owner_key, material_content_item_uuid, lens) WHERE kind = 'viewport'")

    op.execute(
        """
        CREATE TABLE core.viewer_states (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner_key text NOT NULL CHECK (length(owner_key) BETWEEN 8 AND 80),
            material_content_item_uuid uuid NOT NULL REFERENCES core.content_items(id) ON DELETE CASCADE,
            active_lens text NOT NULL DEFAULT 'preview',
            viewport_by_lens jsonb NOT NULL DEFAULT '{}'::jsonb,
            selection jsonb,
            playhead_ms integer NOT NULL DEFAULT 0 CHECK (playhead_ms >= 0),
            tracks jsonb NOT NULL DEFAULT '{"video": true, "audio": true, "text": true}'::jsonb,
            collapsed_uids jsonb NOT NULL DEFAULT '[]'::jsonb,
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (owner_key, material_content_item_uuid)
        )
        """
    )

    op.execute("ALTER TABLE core.activity_events DROP CONSTRAINT activity_events_event_type_check")
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _event_check(tuple(dict.fromkeys((*LEGACY_EVENTS, *WORKBENCH_EVENTS))))
    )
    op.execute("ALTER TABLE core.activity_events ADD COLUMN lens text")
    op.execute("ALTER TABLE core.activity_events ADD COLUMN state_digest char(64)")
    op.execute("CREATE INDEX idx_activity_events_lens ON core.activity_events(lens, created_at DESC) WHERE lens IS NOT NULL")
    op.execute("CREATE INDEX idx_viewer_states_material ON core.viewer_states(material_content_item_uuid)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_activity_events_lens")
    op.execute("ALTER TABLE core.activity_events DROP COLUMN IF EXISTS state_digest")
    op.execute("ALTER TABLE core.activity_events DROP COLUMN IF EXISTS lens")
    op.execute("ALTER TABLE core.activity_events DROP CONSTRAINT activity_events_event_type_check")
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _event_check(LEGACY_EVENTS)
    )
    op.execute("DROP TABLE IF EXISTS core.viewer_states")
    op.execute("DROP TABLE IF EXISTS core.personal_overlays")
    op.execute("DROP TABLE IF EXISTS core.annotation_targets")
    op.execute("DROP TABLE IF EXISTS core.annotations")
    op.execute("DROP TABLE IF EXISTS core.structure_segments")
    op.execute("DROP TABLE IF EXISTS core.content_versions")
