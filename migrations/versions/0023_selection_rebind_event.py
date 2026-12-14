"""Allow the selection_rebind workbench event.

Revision ID: 0023_selection_rebind
Revises: 0022b_subtitle_surface_backfill
Create Date: 2026-12-13
"""

from __future__ import annotations

from alembic import op

revision = "0023_selection_rebind"
down_revision = "0022b_subtitle_surface_backfill"
branch_labels = None
depends_on = None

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
    "overlay_change",
    "panel_change",
    "follow_change",
    "stale_dropped",
    "viewer_state_saved",
    "subtitle_mode_change",
    "translation_toggle",
    "zoom_change",
    "timing_calibration_change",
    "media_source_change",
    "caption_placement_change",
)

NEW_EVENTS = (*PREVIOUS_EVENTS, "selection_rebind")


def _event_check(events: tuple[str, ...]) -> str:
    listed = ", ".join(f"'{event}'" for event in events)
    return f"CHECK (event_type IN ({listed}))"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE core.activity_events "
        "DROP CONSTRAINT IF EXISTS activity_events_event_type_check"
    )
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _event_check(NEW_EVENTS)
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE core.activity_events "
        "DROP CONSTRAINT IF EXISTS activity_events_event_type_check"
    )
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _event_check(PREVIOUS_EVENTS)
    )
