"""Add the global content registry and dual-write reference columns.

Revision ID: 0015_content_registry
Revises: 0014_subtitle_versioning
Create Date: 2026-12-07

``core.content_items`` namespaces legacy ``content_item_id`` text values by
``(module, kind, source_id)`` and gives each one a global UUID.  Nine tables get
a nullable ``content_item_uuid`` foreign key; legacy rows are backfilled and
marked ``is_legacy = true``.  The original text columns stay in place for one
compatibility cycle, so old processes keep reading and writing them.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import text

revision = "0015_content_registry"
down_revision = "0014_subtitle_versioning"
branch_labels = None
depends_on = None

# table -> (module expression, kind, alias)
TABLES = (
    ("core.activity_events", "COALESCE(NULLIF(module_id, ''), 'core')", "activity_content"),
    ("core.hint_states", "COALESCE(NULLIF(module_id, ''), 'core')", "hint_content"),
    ("core.onboarding_states", "COALESCE(NULLIF(module_id, ''), 'core')", "onboarding_content"),
    ("guidance.events", "COALESCE(NULLIF(module_id, ''), 'guidance')", "guidance_content"),
    ("guidance.sessions", "COALESCE(NULLIF(module_id, ''), 'guidance')", "guidance_content"),
    ("reading.events", "COALESCE(NULLIF(module_id, ''), 'reading')", "reading_content"),
    ("writing.events", "COALESCE(NULLIF(module_id, ''), 'writing')", "writing_content"),
    ("writing.item_usage", "COALESCE(NULLIF(source_module, ''), 'writing')", "writing_item"),
    ("writing.sessions", "'writing'", "writing_content"),
)


def _append_only_triggers(table: str) -> list[str]:
    rows = op.get_bind().execute(
        text(
            """
            SELECT t.tgname
            FROM pg_trigger t
            JOIN pg_proc p ON p.oid = t.tgfoid
            WHERE t.tgrelid = CAST(:table AS regclass)
              AND p.proname = 'forbid_mutation'
              AND NOT t.tgisinternal
            """
        ),
        {"table": table},
    )
    return [row[0] for row in rows]


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE core.content_items (
            id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            module       text NOT NULL CHECK (length(module) BETWEEN 1 AND 40),
            kind         text NOT NULL CHECK (length(kind) BETWEEN 1 AND 60),
            source_id    text NOT NULL CHECK (length(source_id) BETWEEN 1 AND 200),
            content_hash char(64) CHECK (content_hash ~ '^[0-9a-f]{64}$'),
            is_legacy    boolean NOT NULL DEFAULT false,
            metadata     jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at   timestamptz NOT NULL DEFAULT now(),
            updated_at   timestamptz NOT NULL DEFAULT now(),
            UNIQUE (module, kind, source_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX idx_content_items_source ON core.content_items (source_id)"
    )
    op.execute(
        "CREATE INDEX idx_content_items_legacy ON core.content_items (is_legacy)"
    )
    op.execute(
        "CREATE TRIGGER trg_content_items_updated_at BEFORE UPDATE ON core.content_items "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    for table, module_expr, kind in TABLES:
        op.execute(
            f"ALTER TABLE {table} ADD COLUMN content_item_uuid uuid "
            "REFERENCES core.content_items(id) ON DELETE RESTRICT"
        )
        op.execute(
            f"CREATE INDEX idx_{table.replace('.', '_')}_content_item_uuid "
            f"ON {table} (content_item_uuid)"
        )
        op.execute(
            f"""
            INSERT INTO core.content_items (module, kind, source_id, is_legacy)
            SELECT DISTINCT {module_expr}, '{kind}', content_item_id, true
            FROM {table}
            WHERE content_item_id IS NOT NULL AND length(content_item_id) BETWEEN 1 AND 200
            ON CONFLICT (module, kind, source_id) DO NOTHING
            """
        )
        append_only_triggers = _append_only_triggers(table)
        for trigger in append_only_triggers:
            op.execute(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}")
        op.execute(
            f"""
            UPDATE {table} AS t
            SET content_item_uuid = ci.id
            FROM core.content_items ci
            WHERE ci.module = {module_expr}
              AND ci.kind = '{kind}'
              AND ci.source_id = t.content_item_id
              AND t.content_item_uuid IS NULL
              AND t.content_item_id IS NOT NULL
            """
        )
        for trigger in append_only_triggers:
            op.execute(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}")

    op.execute(
        """
        CREATE FUNCTION core.content_item_ref_guard() RETURNS trigger AS $$
        BEGIN
            IF NEW.content_item_uuid IS NOT NULL THEN
                IF NEW.content_item_id IS NULL THEN
                    RAISE EXCEPTION 'content_item_uuid requires content_item_id';
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM core.content_items ci
                    WHERE ci.id = NEW.content_item_uuid
                      AND ci.source_id = NEW.content_item_id
                ) THEN
                    RAISE EXCEPTION
                        'content_item_uuid % does not match content_item_id %',
                        NEW.content_item_uuid, NEW.content_item_id;
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table, _module_expr, _kind in TABLES:
        trigger = "trg_" + table.replace(".", "_") + "_content_item_ref"
        op.execute(
            f"CREATE TRIGGER {trigger} BEFORE INSERT OR UPDATE OF "
            f"content_item_uuid, content_item_id ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION core.content_item_ref_guard()"
        )


def downgrade() -> None:
    for table, _module_expr, _kind in TABLES:
        schema, name = table.split(".", 1)
        trigger = "trg_" + table.replace(".", "_") + "_content_item_ref"
        op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
        op.execute(f"DROP INDEX IF EXISTS {schema}.idx_{schema}_{name}_content_item_uuid")
        op.execute(f"ALTER TABLE {table} DROP COLUMN content_item_uuid")
    op.execute("DROP FUNCTION IF EXISTS core.content_item_ref_guard()")
    op.execute("DROP TABLE IF EXISTS core.content_items")
