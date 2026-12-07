"""Learner onboarding completion state (Phase 2A).

Revision ID: 0011_onboarding_progress
Revises: 0010_language_foundation
Create Date: 2026-12-06

A single additive table keeps "seen / skipped" state per owner, module and
content item.  It lives in ``core`` because onboarding is cross-module and must
not change any listening, reading, speaking or writing business table.

Anonymous-first accounts are supported: exactly one of ``user_id`` and
``anonymous_id`` is set, mirroring the existing telemetry and language settings
ownership conventions.  ``version`` allows a future guide revision to be shown
once more without deleting history.
"""

from __future__ import annotations

from alembic import op

revision = "0011_onboarding_progress"
down_revision = "0010_language_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS core.onboarding_states (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id         uuid REFERENCES users(id) ON DELETE CASCADE,
            anonymous_id    uuid,
            module_id       text NOT NULL
                            CHECK (module_id IN ('listening', 'reading', 'speaking', 'writing')),
            content_item_id text NOT NULL CHECK (length(content_item_id) BETWEEN 1 AND 120),
            status          text NOT NULL CHECK (status IN ('completed', 'skipped')),
            version         text NOT NULL DEFAULT 'v1' CHECK (length(version) BETWEEN 1 AND 40),
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now(),
            CHECK ((user_id IS NULL) <> (anonymous_id IS NULL))
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_onboarding_user_item "
        "ON core.onboarding_states(user_id, module_id, content_item_id) "
        "WHERE user_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_onboarding_anon_item "
        "ON core.onboarding_states(anonymous_id, module_id, content_item_id) "
        "WHERE anonymous_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_onboarding_module_time "
        "ON core.onboarding_states(module_id, updated_at DESC)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.onboarding_states")
