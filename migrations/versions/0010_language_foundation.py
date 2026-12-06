"""Language foundation: registry, learner repertoire, settings, UI strings,
content tags, assessment adapters and switch events.

Revision ID: 0010_language_foundation
Revises: 0009_writing_studio
Create Date: 2026-12-06

Design notes
------------
* A language pack is data, not code.  ``language.registry`` declares the pack
  version, status (active/stub), eight capability claims and an optional
  fallback chain.  Installing a new language means inserting a row plus its UI
  messages; no module code changes.
* ``learner_languages`` keeps the full repertoire (several base and target
  languages).  ``settings`` stores the current primary selection used by the
  shell: UI language, base language, target language, explanation language and
  content language.
* UI messages are versioned per language, so a stub pack can ship a handful of
  keys while the resolver falls back per key (exact -> primary base -> zh).
* Existing content lives in ``public``/domain schemas that must not change.
  ``content_tags`` therefore attaches language tags out of band instead of
  adding columns to public tables.
* Assessment adapters are an interface registry only.  No model is trained; a
  stub adapter is an explicit placeholder.
* Switch events are append-only and idempotent per owner and client event id.
"""

from __future__ import annotations

from alembic import op

revision = "0010_language_foundation"
down_revision = "0009_writing_studio"
branch_labels = None
depends_on = None

UPDATED_AT_TABLES = [
    "language.registry",
    "language.learner_languages",
    "language.settings",
    "language.ui_messages",
    "language.assessment_adapters",
]

CAPABILITY_LEVELS = ("full", "partial", "minimal", "stub", "none")
CONTENT_TYPES = (
    "material",
    "segment",
    "lexeme",
    "phrase",
    "transcript",
    "reading_document",
    "writing_prompt",
    "speaking_segment",
)


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS language")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS language.registry (
            code          text PRIMARY KEY
                          CHECK (code ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'),
            name          text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
            native_name   text NOT NULL CHECK (length(native_name) BETWEEN 1 AND 80),
            script        text NOT NULL DEFAULT 'Latn',
            direction     text NOT NULL DEFAULT 'ltr'
                          CHECK (direction IN ('ltr', 'rtl')),
            version       text NOT NULL CHECK (length(version) BETWEEN 1 AND 40),
            status        text NOT NULL DEFAULT 'active'
                          CHECK (status IN ('active', 'stub')),
            fallback      text REFERENCES language.registry(code) ON DELETE SET NULL,
            capabilities  jsonb NOT NULL DEFAULT '{}'::jsonb,
            metadata      jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at    timestamptz NOT NULL DEFAULT now(),
            updated_at    timestamptz NOT NULL DEFAULT now(),
            CHECK (fallback IS NULL OR fallback <> code)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_language_registry_status "
        "ON language.registry(status)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS language.learner_languages (
            id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id       uuid REFERENCES users(id) ON DELETE CASCADE,
            anonymous_id  uuid,
            language      text NOT NULL REFERENCES language.registry(code) ON DELETE RESTRICT,
            role          text NOT NULL CHECK (role IN ('base', 'target')),
            proficiency   text NOT NULL DEFAULT 'intermediate'
                          CHECK (proficiency IN (
                              'beginner', 'elementary', 'intermediate',
                              'upper_intermediate', 'advanced', 'native'
                          )),
            is_primary    boolean NOT NULL DEFAULT false,
            since         timestamptz NOT NULL DEFAULT now(),
            created_at    timestamptz NOT NULL DEFAULT now(),
            updated_at    timestamptz NOT NULL DEFAULT now(),
            CHECK ((user_id IS NULL) <> (anonymous_id IS NULL))
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_language_learner_user_lang_role "
        "ON language.learner_languages(user_id, language, role) WHERE user_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_language_learner_anon_lang_role "
        "ON language.learner_languages(anonymous_id, language, role) "
        "WHERE anonymous_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_language_learner_user_primary "
        "ON language.learner_languages(user_id, role) "
        "WHERE is_primary AND user_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_language_learner_anon_primary "
        "ON language.learner_languages(anonymous_id, role) "
        "WHERE is_primary AND anonymous_id IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS language.settings (
            id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id               uuid REFERENCES users(id) ON DELETE CASCADE,
            anonymous_id          uuid,
            ui_language           text NOT NULL DEFAULT 'zh'
                                  REFERENCES language.registry(code) ON DELETE RESTRICT,
            base_language         text NOT NULL DEFAULT 'zh'
                                  REFERENCES language.registry(code) ON DELETE RESTRICT,
            target_language       text NOT NULL DEFAULT 'en'
                                  REFERENCES language.registry(code) ON DELETE RESTRICT,
            explanation_language  text NOT NULL DEFAULT 'zh'
                                  REFERENCES language.registry(code) ON DELETE RESTRICT,
            content_language      text NOT NULL DEFAULT 'en'
                                  REFERENCES language.registry(code) ON DELETE RESTRICT,
            metadata              jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at            timestamptz NOT NULL DEFAULT now(),
            updated_at            timestamptz NOT NULL DEFAULT now(),
            CHECK ((user_id IS NULL) <> (anonymous_id IS NULL))
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_language_settings_user "
        "ON language.settings(user_id) WHERE user_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_language_settings_anon "
        "ON language.settings(anonymous_id) WHERE anonymous_id IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS language.ui_messages (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            language    text NOT NULL REFERENCES language.registry(code) ON DELETE CASCADE,
            version     text NOT NULL CHECK (length(version) BETWEEN 1 AND 40),
            key         text NOT NULL CHECK (length(key) BETWEEN 1 AND 160),
            value       text NOT NULL,
            status      text NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'deprecated')),
            source      text NOT NULL DEFAULT 'seed'
                        CHECK (source IN ('seed', 'human', 'import')),
            created_at  timestamptz NOT NULL DEFAULT now(),
            updated_at  timestamptz NOT NULL DEFAULT now(),
            UNIQUE (language, version, key)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_language_ui_messages_lookup "
        "ON language.ui_messages(language, version, status)"
    )

    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS language.content_tags (
            id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            content_type  text NOT NULL
                          CHECK (content_type IN ({", ".join(f"'{item}'" for item in CONTENT_TYPES)})),
            content_id    text NOT NULL CHECK (length(content_id) BETWEEN 1 AND 160),
            language      text NOT NULL REFERENCES language.registry(code) ON DELETE CASCADE,
            is_primary    boolean NOT NULL DEFAULT true,
            source        text NOT NULL DEFAULT 'seed'
                          CHECK (source IN ('seed', 'human', 'import')),
            metadata      jsonb NOT NULL DEFAULT '{{}}'::jsonb,
            created_at    timestamptz NOT NULL DEFAULT now(),
            UNIQUE (content_type, content_id, language)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_language_content_type_lang "
        "ON language.content_tags(content_type, language)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_language_content_lang "
        "ON language.content_tags(language)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS language.assessment_adapters (
            id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            language      text NOT NULL REFERENCES language.registry(code) ON DELETE CASCADE,
            adapter_key   text NOT NULL CHECK (length(adapter_key) BETWEEN 1 AND 120),
            version       text NOT NULL CHECK (length(version) BETWEEN 1 AND 40),
            status        text NOT NULL DEFAULT 'stub'
                          CHECK (status IN ('active', 'stub')),
            capabilities  text[] NOT NULL DEFAULT '{}'::text[],
            config        jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at    timestamptz NOT NULL DEFAULT now(),
            updated_at    timestamptz NOT NULL DEFAULT now(),
            UNIQUE (language, adapter_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_language_adapters_language "
        "ON language.assessment_adapters(language, status)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS language.events (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            seq             bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
            user_id         uuid,
            anonymous_id    uuid,
            owner_key       text NOT NULL CHECK (length(owner_key) BETWEEN 8 AND 120),
            client_event_id text NOT NULL CHECK (length(client_event_id) BETWEEN 8 AND 80),
            event_type      text NOT NULL CHECK (event_type IN (
                                'settings_update', 'language_switch', 'missing_key',
                                'content_filter', 'registry_view', 'pack_view',
                                'ui_resolve', 'adapter_view'
                            )),
            language        text,
            base_language   text,
            target_language text,
            payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (owner_key, client_event_id),
            CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_language_events_type_time "
        "ON language.events(event_type, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_language_events_owner_time "
        "ON language.events(owner_key, created_at DESC)"
    )

    for table in UPDATED_AT_TABLES:
        trigger = "trg_" + table.replace(".", "_") + "_updated_at"
        op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
        op.execute(
            f"CREATE TRIGGER {trigger} BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )

    op.execute("DROP TRIGGER IF EXISTS trg_language_events_immutable ON language.events")
    op.execute(
        "CREATE TRIGGER trg_language_events_immutable "
        "BEFORE UPDATE OR DELETE ON language.events "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS language CASCADE")
