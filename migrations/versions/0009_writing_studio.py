"""Writing studio MVP: prompts, sessions, drafts, revisions, attempts and feedback.

Revision ID: 0009_writing_studio
Revises: 0008_guidance_foundation
Create Date: 2026-12-06

Design notes
------------
* ``writing.prompts`` already existed as a phase-2 read contract.  The MVP adds
  task metadata (goal, interests, difficulty, target items, Chinese
  instructions) without replacing the existing rubric/prompt contract.
* A session owns one current draft.  Every saved revision is an immutable
  snapshot with a rule-generated word diff, so the learner can compare before
  and after and the backend can reproduce a metric at a point in time.
* ``writing.item_usage`` links a draft to items learned in listening, reading
  or speaking, including the source content item and anchor.  The unique key
  makes repeated insert clicks idempotent and keeps the coverage denominator
  stable.
* ``writing.events`` is append-only and carries prompt/draft/metric-version
  fields required for later research exports.
"""

from __future__ import annotations

from alembic import op

revision = "0009_writing_studio"
down_revision = "0008_guidance_foundation"
branch_labels = None
depends_on = None

UPDATED_AT_TABLES = [
    "writing.sessions",
    "writing.drafts",
    "writing.feedback",
    "writing.item_usage",
]


def upgrade() -> None:
    # Extend the read-only phase-2 prompt table with task metadata.
    op.execute(
        """
        ALTER TABLE writing.prompts
            ADD COLUMN IF NOT EXISTS difficulty text
                CHECK (difficulty IN ('word', 'short', 'paragraph', 'full')),
            ADD COLUMN IF NOT EXISTS goal text,
            ADD COLUMN IF NOT EXISTS interests text[] NOT NULL DEFAULT '{}'::text[],
            ADD COLUMN IF NOT EXISTS target_items jsonb NOT NULL DEFAULT '[]'::jsonb,
            ADD COLUMN IF NOT EXISTS instructions_zh text,
            ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'seed'
                CHECK (source IN ('seed', 'rule', 'human')),
            ADD COLUMN IF NOT EXISTS generator_version text,
            ADD COLUMN IF NOT EXISTS metadata jsonb NOT NULL DEFAULT '{}'::jsonb
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS writing.sessions (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id           uuid REFERENCES users(id) ON DELETE SET NULL,
            anonymous_id      uuid,
            client_session_id text CHECK (length(client_session_id) BETWEEN 8 AND 120),
            prompt_id         uuid NOT NULL REFERENCES writing.prompts(id) ON DELETE RESTRICT,
            content_item_id   text,
            goal              text,
            interests         text[] NOT NULL DEFAULT '{}'::text[],
            context           jsonb NOT NULL DEFAULT '{}'::jsonb,
            status            text NOT NULL DEFAULT 'active'
                              CHECK (status IN ('active', 'completed', 'abandoned')),
            started_at        timestamptz NOT NULL DEFAULT now(),
            last_active_at    timestamptz NOT NULL DEFAULT now(),
            ended_at          timestamptz,
            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now(),
            UNIQUE (anonymous_id, client_session_id),
            CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL),
            CHECK (ended_at IS NULL OR ended_at >= started_at)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_writing_sessions_prompt_time "
        "ON writing.sessions(prompt_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_writing_sessions_anon_time "
        "ON writing.sessions(anonymous_id, created_at DESC) WHERE anonymous_id IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS writing.drafts (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id  uuid NOT NULL UNIQUE REFERENCES writing.sessions(id) ON DELETE CASCADE,
            prompt_id   uuid NOT NULL REFERENCES writing.prompts(id) ON DELETE RESTRICT,
            version     integer NOT NULL DEFAULT 1 CHECK (version >= 1),
            content     text NOT NULL DEFAULT '',
            word_count  integer NOT NULL DEFAULT 0 CHECK (word_count >= 0),
            status      text NOT NULL DEFAULT 'draft'
                        CHECK (status IN ('draft', 'submitted', 'archived')),
            metrics     jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at  timestamptz NOT NULL DEFAULT now(),
            updated_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS writing.revisions (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            draft_id    uuid NOT NULL REFERENCES writing.drafts(id) ON DELETE CASCADE,
            version     integer NOT NULL CHECK (version >= 1),
            content     text NOT NULL,
            word_count  integer NOT NULL DEFAULT 0 CHECK (word_count >= 0),
            diff        jsonb NOT NULL DEFAULT '{}'::jsonb,
            metrics     jsonb NOT NULL DEFAULT '{}'::jsonb,
            note        text,
            created_at  timestamptz NOT NULL DEFAULT now(),
            UNIQUE (draft_id, version)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_writing_revisions_draft_time "
        "ON writing.revisions(draft_id, version DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS writing.attempts (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id       uuid NOT NULL REFERENCES writing.sessions(id) ON DELETE CASCADE,
            prompt_id        uuid NOT NULL REFERENCES writing.prompts(id) ON DELETE RESTRICT,
            draft_id         uuid NOT NULL REFERENCES writing.drafts(id) ON DELETE CASCADE,
            revision_id      uuid NOT NULL REFERENCES writing.revisions(id) ON DELETE RESTRICT,
            status           text NOT NULL DEFAULT 'evaluated'
                             CHECK (status IN ('evaluated')),
            metric_version   text NOT NULL,
            metrics          jsonb NOT NULL,
            target_coverage  numeric(5, 4) CHECK (target_coverage BETWEEN 0 AND 1),
            created_at       timestamptz NOT NULL DEFAULT now(),
            UNIQUE (draft_id, revision_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_writing_attempts_session_time "
        "ON writing.attempts(session_id, created_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS writing.feedback (
            id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            attempt_id    uuid NOT NULL REFERENCES writing.attempts(id) ON DELETE CASCADE,
            draft_id      uuid NOT NULL REFERENCES writing.drafts(id) ON DELETE CASCADE,
            code          text NOT NULL,
            severity      text NOT NULL DEFAULT 'info'
                          CHECK (severity IN ('info', 'warn')),
            message       text NOT NULL,
            suggestion    text NOT NULL,
            evidence      jsonb NOT NULL DEFAULT '{}'::jsonb,
            metric        text,
            status        text NOT NULL DEFAULT 'active'
                          CHECK (status IN ('active', 'accepted', 'dismissed')),
            created_at    timestamptz NOT NULL DEFAULT now(),
            responded_at  timestamptz,
            updated_at    timestamptz NOT NULL DEFAULT now(),
            UNIQUE (attempt_id, code)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_writing_feedback_draft_status "
        "ON writing.feedback(draft_id, status, created_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS writing.item_usage (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id       uuid NOT NULL REFERENCES writing.sessions(id) ON DELETE CASCADE,
            draft_id         uuid NOT NULL REFERENCES writing.drafts(id) ON DELETE CASCADE,
            attempt_id       uuid REFERENCES writing.attempts(id) ON DELETE SET NULL,
            source_module    text NOT NULL
                             CHECK (source_module IN ('listening', 'reading', 'speaking')),
            content_item_id  text NOT NULL,
            anchor_id        text NOT NULL,
            item_type        text NOT NULL CHECK (item_type IN ('word', 'chunk', 'sentence')),
            text             text NOT NULL CHECK (length(text) BETWEEN 1 AND 1000),
            normalized       text NOT NULL CHECK (length(normalized) BETWEEN 1 AND 1000),
            used             boolean NOT NULL DEFAULT true,
            count            integer NOT NULL DEFAULT 1 CHECK (count >= 0),
            metadata         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at       timestamptz NOT NULL DEFAULT now(),
            updated_at       timestamptz NOT NULL DEFAULT now(),
            UNIQUE (draft_id, source_module, content_item_id, anchor_id, normalized)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_writing_item_usage_draft "
        "ON writing.item_usage(draft_id, source_module, used)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS writing.events (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            seq             bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
            session_id      uuid NOT NULL REFERENCES writing.sessions(id) ON DELETE CASCADE,
            anonymous_id    uuid,
            client_event_id text NOT NULL CHECK (length(client_event_id) BETWEEN 8 AND 80),
            event_type      text NOT NULL CHECK (event_type IN (
                                'session_open', 'session_end', 'prompt_generate', 'prompt_select',
                                'item_insert', 'draft_save', 'revision_save', 'evaluate',
                                'feedback_action', 'source_jump', 'metric_view'
                            )),
            module_id       text NOT NULL DEFAULT 'writing' CHECK (module_id = 'writing'),
            content_item_id text,
            annotation_id   text,
            prompt_id       uuid,
            draft_id        uuid,
            metric_version  text,
            payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (session_id, client_event_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_writing_events_session_time "
        "ON writing.events(session_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_writing_events_prompt_time "
        "ON writing.events(prompt_id, created_at DESC)"
    )

    for table in UPDATED_AT_TABLES:
        trigger = "trg_" + table.replace(".", "_") + "_updated_at"
        op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
        op.execute(
            f"CREATE TRIGGER {trigger} BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )

    for table in ("writing.revisions", "writing.attempts", "writing.events"):
        trigger = "trg_" + table.replace(".", "_") + "_immutable"
        op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
        op.execute(
            f"CREATE TRIGGER {trigger} BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
        )


def downgrade() -> None:
    for table in ("writing.events", "writing.item_usage", "writing.feedback",
                  "writing.attempts", "writing.revisions", "writing.drafts", "writing.sessions"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.execute(
        """
        ALTER TABLE writing.prompts
            DROP COLUMN IF EXISTS metadata,
            DROP COLUMN IF EXISTS generator_version,
            DROP COLUMN IF EXISTS source,
            DROP COLUMN IF EXISTS instructions_zh,
            DROP COLUMN IF EXISTS target_items,
            DROP COLUMN IF EXISTS interests,
            DROP COLUMN IF EXISTS goal,
            DROP COLUMN IF EXISTS difficulty
        """
    )
