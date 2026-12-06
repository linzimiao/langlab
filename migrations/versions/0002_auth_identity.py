"""Auth and identity model: identities, credentials, sessions, magic links, audit.

Revision ID: 0002_auth_identity
Revises: 0001_baseline
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op

revision = "0002_auth_identity"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


AUTH_TABLES = [
    "auth_events",
    "magic_link_tokens",
    "sessions",
    "user_credentials",
    "user_identities",
]


def upgrade() -> None:
    # users.email becomes a compatibility mirror of the primary email identity.
    # It is nullable so a user whose only login method is phone/OIDC does not
    # need a synthetic address. user_identities is the source of truth.
    op.execute("ALTER TABLE users ALTER COLUMN email DROP NOT NULL")
    op.execute(
        "COMMENT ON COLUMN users.email IS "
        "'Compatibility mirror of the primary verified email identity; user_identities is authoritative.'"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_identities (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id         uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            identity_type   text NOT NULL
                            CHECK (identity_type IN ('email', 'phone', 'oidc')),
            identifier      text NOT NULL,
            display_name    text,
            verified_at     timestamptz,
            is_primary      boolean NOT NULL DEFAULT false,
            last_used_at    timestamptz,
            metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now(),
            revoked_at      timestamptz,
            CHECK (length(identifier) BETWEEN 1 AND 320),
            CHECK (NOT is_primary OR revoked_at IS NULL)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_identities_active "
        "ON user_identities(identity_type, identifier) WHERE revoked_at IS NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_identities_one_primary "
        "ON user_identities(user_id) WHERE is_primary AND revoked_at IS NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_identities_user "
        "ON user_identities(user_id, identity_type) WHERE revoked_at IS NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_credentials (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id          uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            credential_type  text NOT NULL
                             CHECK (credential_type IN ('password', 'totp', 'recovery_code')),
            credential_hash  text NOT NULL,
            metadata         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at       timestamptz NOT NULL DEFAULT now(),
            updated_at       timestamptz NOT NULL DEFAULT now(),
            revoked_at       timestamptz
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_credentials_active "
        "ON user_credentials(user_id, credential_type) WHERE revoked_at IS NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id          uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash       char(64) NOT NULL UNIQUE
                             CHECK (token_hash ~ '^[0-9a-f]{64}$'),
            csrf_token_hash  char(64) NOT NULL
                             CHECK (csrf_token_hash ~ '^[0-9a-f]{64}$'),
            ip_address       text,
            user_agent       text,
            created_at       timestamptz NOT NULL DEFAULT now(),
            last_seen_at     timestamptz NOT NULL DEFAULT now(),
            expires_at       timestamptz NOT NULL,
            revoked_at       timestamptz,
            CHECK (expires_at > created_at)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_sessions_user_active "
        "ON sessions(user_id, expires_at DESC) WHERE revoked_at IS NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS magic_link_tokens (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id          uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            identity_id      uuid NOT NULL REFERENCES user_identities(id) ON DELETE CASCADE,
            purpose          text NOT NULL DEFAULT 'login'
                             CHECK (purpose IN ('login', 'link')),
            token_hash       char(64) NOT NULL UNIQUE
                             CHECK (token_hash ~ '^[0-9a-f]{64}$'),
            requested_ip     text,
            user_agent       text,
            created_at       timestamptz NOT NULL DEFAULT now(),
            expires_at       timestamptz NOT NULL,
            used_at          timestamptz,
            CHECK (expires_at > created_at)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_magic_link_tokens_identity "
        "ON magic_link_tokens(identity_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_magic_link_tokens_expiry "
        "ON magic_link_tokens(expires_at) WHERE used_at IS NULL"
    )

    # Audit rows intentionally have no foreign keys: they must survive account,
    # identity and session deletion, and the append-only trigger forbids the
    # ON DELETE SET NULL rewrite that a real FK would perform.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_events (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id          uuid,
            identity_id      uuid,
            session_id       uuid,
            event_type       text NOT NULL
                             CHECK (event_type IN (
                                 'magic_link_requested', 'magic_link_verified',
                                 'magic_link_failed', 'email_delivery_failed',
                                 'session_created', 'session_revoked',
                                 'identity_linked', 'identity_unlinked',
                                 'primary_identity_changed', 'profile_updated',
                                 'rate_limited'
                             )),
            ip_address       text,
            user_agent       text,
            metadata         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at       timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_auth_events_user_time "
        "ON auth_events(user_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_auth_events_type_time "
        "ON auth_events(event_type, created_at DESC)"
    )

    for table in ("user_identities", "user_credentials"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )
    op.execute("DROP TRIGGER IF EXISTS trg_auth_events_immutable ON auth_events")
    op.execute(
        "CREATE TRIGGER trg_auth_events_immutable BEFORE UPDATE OR DELETE ON auth_events "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_auth_events_immutable ON auth_events")
    for table in AUTH_TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    # Preserve a stable unique mirror for rows that only had phone/OIDC logins.
    op.execute("UPDATE users SET email = id::text || '@users.invalid' WHERE email IS NULL")
    op.execute("ALTER TABLE users ALTER COLUMN email SET NOT NULL")
    op.execute("COMMENT ON COLUMN users.email IS NULL")
