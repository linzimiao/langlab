"""Persistent contextual hint state (Phase 2B).

Revision ID: 0012_hint_states
Revises: 0011_onboarding_progress
Create Date: 2026-12-07

Hints are shell-level, per owner + module + content item + hint key.  The
server row is authoritative so a closed hint does not reappear on another
device, while ``seen`` rows keep a short cooldown instead of being permanent.
The table lives in ``core`` next to onboarding state: neither is learning data
and neither belongs to a domain schema.

``status`` semantics:
  seen       shown once; ``cooldown_until`` prevents immediate repetition
  dismissed  learner closed the hint; never shown again for this version
  acted      learner used the hint's action; treated like dismissed

Anonymous-first ownership mirrors telemetry and onboarding: exactly one of
``user_id`` and ``anonymous_id`` is set.
"""

from __future__ import annotations

from alembic import op

revision = "0012_hint_states"
down_revision = "0011_onboarding_progress"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS core.hint_states (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id         uuid REFERENCES users(id) ON DELETE CASCADE,
            anonymous_id    uuid,
            module_id       text NOT NULL
                            CHECK (module_id IN ('listening', 'reading', 'speaking', 'writing')),
            content_item_id text NOT NULL CHECK (length(content_item_id) BETWEEN 1 AND 120),
            hint_key        text NOT NULL
                            CHECK (hint_key ~ '^[a-z][a-z0-9_]{1,59}$'),
            version         text NOT NULL DEFAULT 'v1' CHECK (length(version) BETWEEN 1 AND 40),
            status          text NOT NULL CHECK (status IN ('seen', 'dismissed', 'acted')),
            seen_count      integer NOT NULL DEFAULT 0 CHECK (seen_count >= 0),
            last_shown_at   timestamptz,
            cooldown_until  timestamptz,
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now(),
            CHECK ((user_id IS NULL) <> (anonymous_id IS NULL))
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_hint_user_item "
        "ON core.hint_states(user_id, module_id, content_item_id, hint_key) "
        "WHERE user_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_hint_anon_item "
        "ON core.hint_states(anonymous_id, module_id, content_item_id, hint_key) "
        "WHERE anonymous_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_hint_module_time "
        "ON core.hint_states(module_id, updated_at DESC)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.hint_states")
