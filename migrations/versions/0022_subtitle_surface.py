"""Subtitle surface state machine: flow / caption / original / off.

Revision ID: 0022_subtitle_surface
Revises: 0021_subtitle_provenance
Create Date: 2026-12-13

The workbench replaces the legacy ``app`` subtitle mode with two mutually
exclusive reading surfaces: ``flow`` (default) and ``caption``. Existing rows
stored as ``app`` become ``flow``; ``app`` is still accepted by the API and
normalized to ``flow`` for older clients.
"""

from __future__ import annotations

from alembic import op

revision = "0022_subtitle_surface"
down_revision = "0021_subtitle_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE core.viewer_states DROP CONSTRAINT IF EXISTS "
        "viewer_states_subtitle_mode_check"
    )
    op.execute("UPDATE core.viewer_states SET subtitle_mode = 'flow' WHERE subtitle_mode = 'app'")
    op.execute(
        "ALTER TABLE core.viewer_states ALTER COLUMN subtitle_mode SET DEFAULT 'flow'"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD CONSTRAINT viewer_states_subtitle_mode_check "
        "CHECK (subtitle_mode IN ('flow','caption','original','off','app'))"
    )
    op.execute(
        "UPDATE core.content_versions SET payload = jsonb_set("
        "payload, '{media,burnedInMask}', '{\"topPct\": 69, \"heightPct\": 28.5}'::jsonb, false) "
        "WHERE payload->'media'->'burnedInMask' = "
        "'{\"topPct\": 78, \"heightPct\": 22}'::jsonb"
    )
    op.execute(
        "UPDATE core.content_items SET metadata = jsonb_set("
        "metadata, '{media,burnedInMask}', '{\"topPct\": 69, \"heightPct\": 28.5}'::jsonb, false) "
        "WHERE metadata->'media'->'burnedInMask' = "
        "'{\"topPct\": 78, \"heightPct\": 22}'::jsonb"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE core.content_versions SET payload = jsonb_set("
        "payload, '{media,burnedInMask}', '{\"topPct\": 78, \"heightPct\": 22}'::jsonb, false) "
        "WHERE payload->'media'->'burnedInMask' = "
        "'{\"topPct\": 69, \"heightPct\": 28.5}'::jsonb"
    )
    op.execute(
        "UPDATE core.content_items SET metadata = jsonb_set("
        "metadata, '{media,burnedInMask}', '{\"topPct\": 78, \"heightPct\": 22}'::jsonb, false) "
        "WHERE metadata->'media'->'burnedInMask' = "
        "'{\"topPct\": 69, \"heightPct\": 28.5}'::jsonb"
    )
    op.execute(
        "ALTER TABLE core.viewer_states DROP CONSTRAINT IF EXISTS "
        "viewer_states_subtitle_mode_check"
    )
    op.execute(
        "UPDATE core.viewer_states SET subtitle_mode = 'app' "
        "WHERE subtitle_mode IN ('flow','caption')"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ALTER COLUMN subtitle_mode SET DEFAULT 'app'"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD CONSTRAINT viewer_states_subtitle_mode_check "
        "CHECK (subtitle_mode IN ('app','original','off'))"
    )
