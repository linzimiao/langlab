"""Module-scoped activity event ledger for support modules.

Revision ID: 0004_platform_activity_events
Revises: 0003_four_domains
Create Date: 2026-12-06

The table is intentionally module-agnostic: ``module_id`` is part of the
idempotency key so subtitles, guidance and future modules can share one
append-only ledger without cross-module foreign keys.
"""

from __future__ import annotations

from alembic import op

revision = "0004_platform_activity_events"
down_revision = "0003_four_domains"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS core.activity_events (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            schema_version  text NOT NULL DEFAULT '1.0',
            module_id       text NOT NULL CHECK (length(module_id) BETWEEN 2 AND 64),
            session_id      uuid NOT NULL,
            anonymous_id    uuid,
            client_event_id text NOT NULL CHECK (length(client_event_id) BETWEEN 8 AND 80),
            event_type      text NOT NULL CHECK (event_type IN (
                                'subtitle_fold', 'subtitle_layer',
                                'subtitle_anchor_click', 'subtitle_mode',
                                'module_open'
                            )),
            experiment_id   text,
            variant         text,
            content_item_id text,
            annotation_id   text,
            model_version   text,
            payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (module_id, session_id, client_event_id)
        )
        """
    )
    op.execute(
        "COMMENT ON COLUMN core.activity_events.schema_version IS "
        "'Event envelope version; research layer may replay without schema changes'"
    )
    op.execute(
        "COMMENT ON COLUMN core.activity_events.content_item_id IS "
        "'Learning item id (segment, passage, prompt); nullable for module-level events'"
    )
    op.execute(
        "COMMENT ON COLUMN core.activity_events.annotation_id IS "
        "'Token, fold group or annotation id; nullable for module-level events'"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_activity_events_module_time "
        "ON core.activity_events(module_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_activity_events_session_time "
        "ON core.activity_events(session_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_activity_events_content "
        "ON core.activity_events(content_item_id, created_at DESC) "
        "WHERE content_item_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_activity_events_experiment "
        "ON core.activity_events(experiment_id, variant) "
        "WHERE experiment_id IS NOT NULL"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_activity_events_immutable ON core.activity_events"
    )
    op.execute(
        "CREATE TRIGGER trg_activity_events_immutable "
        "BEFORE UPDATE OR DELETE ON core.activity_events "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.activity_events")
