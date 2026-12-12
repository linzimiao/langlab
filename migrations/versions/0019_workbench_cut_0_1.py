"""Cut 0+1: one transcript, two projections.

Revision ID: 0019_workbench_cut_0_1
Revises: 0018_learn_slice
Create Date: 2026-12-10

Additive workbench changes for the 0+1 slice:

* ``structure_segments`` gains speaker fields so sentences can be projected with
  a speaker label/colour and an overlap flag.
* ``annotations`` gains a mandatory ``content_version_id``; every row can now
  answer which content version it belongs to.  Existing demo notes are
  backfilled from their material's latest structure version.
* ``viewer_states`` gains the separated view fields (overlay mode, panel,
  semantic zoom level, explicit expansions, focus, follow) and is keyed by
  viewer + material + lens so each lens keeps its own state.
* A minimal ``core.published_pointers`` table records the published pointer per
  content item/kind/language; the workbench read model consumes it as the
  single published truth.
* The activity event whitelist admits the new overlay/panel/follow events.
"""

from __future__ import annotations

from alembic import op

revision = "0019_workbench_cut_0_1"
down_revision = "0018_learn_slice"
branch_labels = None
depends_on = None

NEW_EVENTS = (
    "overlay_change",
    "panel_change",
    "follow_change",
    "stale_dropped",
    "viewer_state_saved",
)

PREVIOUS_EVENTS = (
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
    "start_intent_set",
    "start_intent_cleared",
    "feedback_light",
    "ai_question",
    "learning_goal_updated",
    "learning_progress",
    "learning_completed",
)


def _event_check(events: tuple[str, ...]) -> str:
    listed = ", ".join(f"'{event}'" for event in events)
    return f"CHECK (event_type IN ({listed}))"


def upgrade() -> None:
    op.execute("ALTER TABLE core.structure_segments ADD COLUMN speaker_id text")
    op.execute("ALTER TABLE core.structure_segments ADD COLUMN speaker_label text")
    op.execute("ALTER TABLE core.structure_segments ADD COLUMN speaker_color_token text")
    op.execute(
        "ALTER TABLE core.structure_segments ADD COLUMN overlap boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "CREATE INDEX idx_structure_speaker ON core.structure_segments(content_version_id, speaker_id)"
    )

    op.execute(
        "CREATE TABLE core.published_pointers ("
        "id uuid PRIMARY KEY DEFAULT gen_random_uuid(), "
        "content_item_uuid uuid NOT NULL REFERENCES core.content_items(id) ON DELETE CASCADE, "
        "kind text NOT NULL, "
        "language text NOT NULL DEFAULT 'en', "
        "content_version_id uuid NOT NULL REFERENCES core.content_versions(id) ON DELETE RESTRICT, "
        "published_at timestamptz NOT NULL DEFAULT now(), "
        "UNIQUE (content_item_uuid, kind, language)"
        ")"
    )
    op.execute(
        "CREATE INDEX idx_published_pointers_version ON core.published_pointers(content_version_id)"
    )
    op.execute(
        """
        INSERT INTO core.published_pointers
            (content_item_uuid, kind, language, content_version_id)
        SELECT DISTINCT ON (cv.content_item_uuid, cv.kind)
            cv.content_item_uuid, cv.kind, 'en', cv.id
        FROM core.content_versions cv
        WHERE cv.kind = 'structure' AND cv.status = 'published'
        ORDER BY cv.content_item_uuid, cv.kind, cv.version_no DESC
        ON CONFLICT (content_item_uuid, kind, language) DO NOTHING
        """
    )

    op.execute(
        "ALTER TABLE core.annotations ADD COLUMN content_version_id uuid "
        "REFERENCES core.content_versions(id) ON DELETE RESTRICT"
    )
    op.execute(
        """
        UPDATE core.annotations a
        SET content_version_id = (
            SELECT cv.id FROM core.content_versions cv
            WHERE cv.content_item_uuid = a.material_content_item_uuid
              AND cv.kind = 'structure'
            ORDER BY cv.version_no DESC
            LIMIT 1
        )
        WHERE a.content_version_id IS NULL
        """
    )
    op.execute("DELETE FROM core.annotations WHERE content_version_id IS NULL")
    op.execute("ALTER TABLE core.annotations ALTER COLUMN content_version_id SET NOT NULL")
    op.execute(
        "CREATE INDEX idx_annotations_version ON core.annotations(content_version_id)"
    )

    op.execute("ALTER TABLE core.viewer_states ADD COLUMN overlay_mode text NOT NULL DEFAULT 'hidden' "
               "CHECK (overlay_mode IN ('hidden', 'peek', 'pinned'))")
    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN panel jsonb NOT NULL "
        "DEFAULT '{\"inspectorOpen\": false, \"activeTab\": \"object\"}'::jsonb"
    )
    op.execute("ALTER TABLE core.viewer_states ADD COLUMN zoom_level text NOT NULL DEFAULT 'L0' "
               "CHECK (zoom_level IN ('L0', 'L1', 'L2', 'L3', 'L4'))")
    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN expanded_node_ids jsonb NOT NULL DEFAULT '[]'::jsonb"
    )
    op.execute("ALTER TABLE core.viewer_states ADD COLUMN focus_node_id text")
    op.execute("ALTER TABLE core.viewer_states ADD COLUMN follow boolean NOT NULL DEFAULT true")
    op.execute(
        "ALTER TABLE core.viewer_states DROP CONSTRAINT viewer_states_owner_key_material_content_item_uuid_key"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD CONSTRAINT uq_viewer_state_scope "
        "UNIQUE (owner_key, material_content_item_uuid, active_lens)"
    )

    op.execute("ALTER TABLE core.activity_events DROP CONSTRAINT activity_events_event_type_check")
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _event_check(tuple(dict.fromkeys((*PREVIOUS_EVENTS, *NEW_EVENTS))))
    )


def downgrade() -> None:
    op.execute("ALTER TABLE core.activity_events DROP CONSTRAINT activity_events_event_type_check")
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _event_check(PREVIOUS_EVENTS)
    )
    op.execute("ALTER TABLE core.viewer_states DROP CONSTRAINT uq_viewer_state_scope")
    op.execute(
        "ALTER TABLE core.viewer_states ADD CONSTRAINT viewer_states_owner_key_material_content_item_uuid_key "
        "UNIQUE (owner_key, material_content_item_uuid)"
    )
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS follow")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS focus_node_id")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS expanded_node_ids")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS zoom_level")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS panel")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS overlay_mode")
    op.execute("DROP INDEX IF EXISTS idx_annotations_version")
    op.execute("ALTER TABLE core.annotations DROP COLUMN IF EXISTS content_version_id")
    op.execute("DROP TABLE IF EXISTS core.published_pointers")
    op.execute("DROP INDEX IF EXISTS idx_structure_speaker")
    op.execute("ALTER TABLE core.structure_segments DROP COLUMN IF EXISTS overlap")
    op.execute("ALTER TABLE core.structure_segments DROP COLUMN IF EXISTS speaker_color_token")
    op.execute("ALTER TABLE core.structure_segments DROP COLUMN IF EXISTS speaker_label")
    op.execute("ALTER TABLE core.structure_segments DROP COLUMN IF EXISTS speaker_id")
