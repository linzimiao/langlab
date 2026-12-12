"""Learn slice: personal start intent, learning progress and playback rate.

Revision ID: 0018_learn_slice
Revises: 0017_workbench_slice
Create Date: 2026-12-09

Additive only. Existing viewer rows keep their values: the new columns have
defaults and the widened event whitelist only admits more names.
"""

from __future__ import annotations

from alembic import op

revision = "0018_learn_slice"
down_revision = "0017_workbench_slice"
branch_labels = None
depends_on = None

LEARN_EVENTS = (
    "start_intent_set",
    "start_intent_cleared",
    "feedback_light",
    "ai_question",
    "learning_goal_updated",
    "learning_progress",
    "learning_completed",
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
    "rate_change",
)


def _event_check(events: tuple[str, ...]) -> str:
    listed = ", ".join(f"'{event}'" for event in events)
    return f"CHECK (event_type IN ({listed}))"


def upgrade() -> None:
    op.execute("ALTER TABLE core.viewer_states ADD COLUMN start_intent jsonb")
    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN learning_state jsonb NOT NULL DEFAULT '{}'::jsonb"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN rate real NOT NULL DEFAULT 1.0 "
        "CHECK (rate >= 0.5 AND rate <= 2.0)"
    )
    op.execute("ALTER TABLE core.activity_events DROP CONSTRAINT activity_events_event_type_check")
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _event_check(tuple(dict.fromkeys((*PREVIOUS_EVENTS, *LEARN_EVENTS))))
    )


def downgrade() -> None:
    op.execute("ALTER TABLE core.activity_events DROP CONSTRAINT activity_events_event_type_check")
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        + _event_check(PREVIOUS_EVENTS)
    )
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS rate")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS learning_state")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS start_intent")
