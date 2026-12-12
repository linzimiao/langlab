"""Cut 2: eight structural levels, summary attachments, timing and view state.

Revision ID: 0020_workbench_cut_2
Revises: 0019_workbench_cut_0_1
Create Date: 2026-12-12

The migration is intentionally conservative:

* ``summary`` stops being a structure level.  Historical ``level='summary'``
  rows are moved into ``content_versions.payload.summaries[]`` (material scope,
  keeping the source segment/version marker) and deleted in the same
  transaction.  The guard afterwards aborts if any summary row remains.
* ``structure_segments`` gains ``timing_source`` (null means unknown).
* ``viewer_states`` gains the Cut 2 view fields with defaults so old rows keep
  working without a backfill.
* The event whitelist admits subtitle mode / translation / zoom / calibration
  / media source changes.
"""

from __future__ import annotations

import json
from typing import Any

from alembic import op
from sqlalchemy.engine import Connection

revision = "0020_workbench_cut_2"
down_revision = "0019_workbench_cut_0_1"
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
)

NEW_EVENTS = (
    "subtitle_mode_change",
    "translation_toggle",
    "zoom_change",
    "timing_calibration_change",
    "media_source_change",
    "caption_placement_change",
)


def _event_check(events: tuple[str, ...]) -> str:
    listed = ", ".join(f"'{event}'" for event in events)
    return f"CHECK (event_type IN ({listed}))"


SUMMARY_SOURCE = {
    "human": "human",
    "ai": "ai",
    "llm": "ai",
    "seed": "seed",
    "import": "seed",
    "platform": "seed",
    "asr": "seed",
    "hybrid": "seed",
}


def _payload_summaries(payload: Any) -> list[dict]:
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, dict):
        return []
    items = payload.get("summaries")
    if items is None:
        return []
    if not isinstance(items, list):
        raise RuntimeError("content_versions.payload.summaries must be a JSON array")
    return [item for item in items if isinstance(item, dict)]


def _migrate_summary_rows(connection: Connection) -> int:
    rows = connection.exec_driver_sql(
        "SELECT s.id, s.segment_uid, s.content_version_id, s.text_surface, "
        "s.text_normalized, s.label, s.stable_key, s.source, s.review_status, "
        "s.start_ms, s.end_ms, v.version_no, v.payload "
        "FROM core.structure_segments s "
        "JOIN core.content_versions v ON v.id = s.content_version_id "
        "WHERE s.level = 'summary' ORDER BY s.content_version_id, s.ordinal"
    ).mappings().all()
    if not rows:
        return 0

    moved = 0
    for row in rows:
        material_uid = connection.exec_driver_sql(
            "SELECT segment_uid FROM core.structure_segments "
            "WHERE content_version_id = %s AND level = 'material' LIMIT 1",
            (row["content_version_id"],),
        ).scalar_one_or_none()
        if material_uid is None:
            raise RuntimeError(
                "Cannot migrate summary segment "
                f"{row['segment_uid']}: content version {row['content_version_id']} "
                "has no material root for the payload scope."
            )
        body = (row["text_surface"] or row["text_normalized"] or row["label"] or "").strip()
        if not body:
            raise RuntimeError(
                f"Cannot migrate empty summary segment {row['segment_uid']} "
                f"in content version {row['content_version_id']}."
            )
        segment_uid = str(row["segment_uid"])
        existing = _payload_summaries(row["payload"])
        same_scope = [
            item
            for item in existing
            if str(item.get("scopeUid") or item.get("scope_uid") or "") == str(material_uid)
        ]
        already_moved = any(
            str((item.get("legacy") or {}).get("segmentUid") or "") == segment_uid
            for item in same_scope
        )
        if same_scope and not already_moved:
            raise RuntimeError(
                "Cannot migrate summary segment "
                f"{segment_uid}: content version {row['content_version_id']} already has a "
                "material summary without this segment marker."
            )
        if not already_moved:
            entry = {
                "scope": "material",
                "scopeUid": str(material_uid),
                "title": row["label"] or "素材摘要",
                "body": body,
                "source": SUMMARY_SOURCE.get(row["source"], "seed"),
                "legacy": {
                    "migratedFrom": "structure_segments.summary",
                    "segmentUid": segment_uid,
                    "stableKey": row["stable_key"],
                    "contentVersionId": str(row["content_version_id"]),
                    "versionNo": row["version_no"],
                    "source": row["source"],
                    "reviewStatus": row["review_status"],
                    "startMs": row["start_ms"],
                    "endMs": row["end_ms"],
                },
            }
            connection.exec_driver_sql(
                "UPDATE core.content_versions SET payload = jsonb_set("
                "payload, '{summaries}', "
                "COALESCE(payload->'summaries', '[]'::jsonb) || %s::jsonb, true) "
                "WHERE id = %s",
                (json.dumps([entry], ensure_ascii=False), row["content_version_id"]),
            )
        deleted = connection.exec_driver_sql(
            "DELETE FROM core.structure_segments WHERE id = %s AND level = 'summary'",
            (row["id"],),
        ).rowcount
        if deleted != 1:
            raise RuntimeError(f"Failed to delete migrated summary segment {segment_uid}.")
        moved += 1
    return moved


def upgrade() -> None:
    connection = op.get_bind()
    moved = _migrate_summary_rows(connection)
    summary_count = connection.exec_driver_sql(
        "SELECT count(*) FROM core.structure_segments WHERE level = 'summary'"
    ).scalar_one()
    if summary_count:
        raise RuntimeError(
            "Cut 2 migration aborted: "
            f"{summary_count} structure_segments row(s) still use level='summary' "
            f"after moving {moved} row(s) to payload.summaries[]."
        )

    op.execute(
        "ALTER TABLE core.structure_segments DROP CONSTRAINT structure_segments_level_check"
    )
    op.execute(
        "ALTER TABLE core.structure_segments ADD CONSTRAINT structure_segments_level_check "
        "CHECK (level IN ('material','chapter','paragraph','sentence','chunk','word',"
        "'morpheme','letter_cluster'))"
    )
    op.execute(
        "ALTER TABLE core.structure_segments ADD COLUMN timing_source text "
        "CHECK (timing_source IS NULL OR timing_source IN ("
        "'own','asr','forced_alignment','seed_interpolated','inherited','unknown'))"
    )

    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN layout jsonb NOT NULL "
        "DEFAULT '{\"splitPct\": 45}'::jsonb"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN subtitle_mode text NOT NULL DEFAULT 'app' "
        "CHECK (subtitle_mode IN ('app','original','off'))"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN show_translation boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN caption_placement text NOT NULL DEFAULT 'overlay' "
        "CHECK (caption_placement IN ('overlay','below'))"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN timing_calibration jsonb NOT NULL "
        "DEFAULT '{\"offsetMs\": 0, \"scale\": 1}'::jsonb"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD COLUMN media_source text NOT NULL DEFAULT 'video' "
        "CHECK (media_source IN ('video','audio'))"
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
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS media_source")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS timing_calibration")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS caption_placement")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS show_translation")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS subtitle_mode")
    op.execute("ALTER TABLE core.viewer_states DROP COLUMN IF EXISTS layout")
    op.execute("ALTER TABLE core.structure_segments DROP COLUMN IF EXISTS timing_source")
    op.execute(
        "ALTER TABLE core.structure_segments DROP CONSTRAINT structure_segments_level_check"
    )
    op.execute(
        "ALTER TABLE core.structure_segments ADD CONSTRAINT structure_segments_level_check "
        "CHECK (level IN ('material','chapter','paragraph','sentence','chunk','word',"
        "'morpheme','letter_cluster','summary'))"
    )
