"""Guidance MVP: sessions, frozen context, messages, hints, knowledge and events.

Revision ID: 0008_guidance_foundation
Revises: 0007_reading_pipeline
Create Date: 2026-12-06

Design notes
------------
* Every guidance request can freeze a context snapshot (module, content item,
  anchor, layer/fold state, last attempt, learner goal). The snapshot is stored
  on the session and on each message so advice can be reproduced and audited.
* Knowledge entries are first-class rows with definitions, morphology, word
  family, etymology, synonyms/antonyms, register, examples, sources and a
  confidence label. Etymology that is not documented is stored as
  ``uncertain`` instead of being invented.
* Hints are rate-limited by ``UNIQUE(session_id, dedupe_key)`` and carry an
  explicit lifecycle: shown -> accepted/ignored/later/dismissed. Ignoring a
  hint never interrupts playback because the frontend renders it asynchronously
  in the sidebar.
* Guidance events are append-only and carry module/content/annotation/anchor,
  trigger (user/proactive), knowledge entry and confidence.
"""

from __future__ import annotations

from alembic import op

revision = "0008_guidance_foundation"
down_revision = "0007_reading_pipeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS guidance")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS guidance.knowledge_entries (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            term              text NOT NULL CHECK (length(term) BETWEEN 1 AND 160),
            term_key          text NOT NULL CHECK (length(term_key) BETWEEN 1 AND 160),
            type              text NOT NULL
                              CHECK (type IN ('word', 'chunk', 'grammar', 'phenomenon', 'structure')),
            language          text NOT NULL DEFAULT 'en',
            pronunciation     text,
            definitions       jsonb NOT NULL DEFAULT '[]'::jsonb,
            morphology        jsonb NOT NULL DEFAULT '{}'::jsonb,
            word_family       jsonb NOT NULL DEFAULT '[]'::jsonb,
            etymology         jsonb NOT NULL DEFAULT '{}'::jsonb,
            synonyms          jsonb NOT NULL DEFAULT '[]'::jsonb,
            antonyms          jsonb NOT NULL DEFAULT '[]'::jsonb,
            register_culture  jsonb NOT NULL DEFAULT '{}'::jsonb,
            usage_examples    jsonb NOT NULL DEFAULT '[]'::jsonb,
            sources           jsonb NOT NULL DEFAULT '[]'::jsonb,
            confidence        text NOT NULL
                              CHECK (confidence IN ('high', 'medium', 'low', 'uncertain')),
            notes             text,
            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now(),
            UNIQUE (term_key, type, language)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_guidance_knowledge_type "
        "ON guidance.knowledge_entries(type, confidence)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS guidance.sessions (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id             uuid REFERENCES users(id) ON DELETE SET NULL,
            anonymous_id        uuid,
            client_session_id   text CHECK (length(client_session_id) BETWEEN 8 AND 120),
            module_id           text NOT NULL
                                CHECK (module_id IN ('listening', 'reading', 'speaking')),
            content_item_id     text NOT NULL,
            language            text NOT NULL DEFAULT 'zh' CHECK (language IN ('zh', 'en')),
            context             jsonb NOT NULL,
            context_hash        text NOT NULL,
            hints_enabled       boolean NOT NULL DEFAULT true,
            status              text NOT NULL DEFAULT 'active'
                                CHECK (status IN ('active', 'ended')),
            last_active_at      timestamptz NOT NULL DEFAULT now(),
            ended_at            timestamptz,
            created_at          timestamptz NOT NULL DEFAULT now(),
            UNIQUE (anonymous_id, client_session_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_guidance_sessions_module_time "
        "ON guidance.sessions(module_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_guidance_sessions_anon_time "
        "ON guidance.sessions(anonymous_id, created_at DESC) WHERE anonymous_id IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS guidance.messages (
            id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id            uuid NOT NULL REFERENCES guidance.sessions(id) ON DELETE CASCADE,
            role                  text NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
            intent                text NOT NULL
                                  CHECK (intent IN ('ask', 'map', 'explain', 'research', 'hint', 'feedback', 'system')),
            content               text NOT NULL,
            language              text NOT NULL DEFAULT 'zh' CHECK (language IN ('zh', 'en')),
            anchor                jsonb NOT NULL DEFAULT '{}'::jsonb,
            context_snapshot      jsonb NOT NULL DEFAULT '{}'::jsonb,
            knowledge_entry_id    uuid REFERENCES guidance.knowledge_entries(id) ON DELETE SET NULL,
            hint_id               uuid,
            client_message_id     text CHECK (length(client_message_id) BETWEEN 8 AND 120),
            created_at            timestamptz NOT NULL DEFAULT now(),
            UNIQUE (session_id, client_message_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_guidance_messages_session_time "
        "ON guidance.messages(session_id, created_at)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS guidance.hints (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id          uuid NOT NULL REFERENCES guidance.sessions(id) ON DELETE CASCADE,
            kind                text NOT NULL
                                CHECK (kind IN ('replay', 'pause', 'low_score', 'skip', 'confusion')),
            trigger             text NOT NULL CHECK (trigger IN ('user', 'proactive')),
            prompt              text NOT NULL,
            anchor              jsonb NOT NULL DEFAULT '{}'::jsonb,
            actions             jsonb NOT NULL DEFAULT '[]'::jsonb,
            status              text NOT NULL DEFAULT 'shown'
                                CHECK (status IN ('shown', 'accepted', 'ignored', 'later', 'dismissed')),
            dedupe_key          text NOT NULL,
            knowledge_entry_id  uuid REFERENCES guidance.knowledge_entries(id) ON DELETE SET NULL,
            created_at          timestamptz NOT NULL DEFAULT now(),
            responded_at        timestamptz,
            UNIQUE (session_id, dedupe_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_guidance_hints_session_time "
        "ON guidance.hints(session_id, created_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS guidance.feedback (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id          uuid NOT NULL REFERENCES guidance.sessions(id) ON DELETE CASCADE,
            message_id          uuid REFERENCES guidance.messages(id) ON DELETE SET NULL,
            hint_id             uuid REFERENCES guidance.hints(id) ON DELETE SET NULL,
            knowledge_entry_id  uuid REFERENCES guidance.knowledge_entries(id) ON DELETE SET NULL,
            rating              text NOT NULL CHECK (rating IN ('useful', 'not_useful')),
            reason              text,
            created_at          timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_guidance_feedback_session_time "
        "ON guidance.feedback(session_id, created_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS guidance.evidence_links (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            knowledge_entry_id  uuid NOT NULL
                                REFERENCES guidance.knowledge_entries(id) ON DELETE CASCADE,
            source_type         text NOT NULL
                                CHECK (source_type IN ('reading_sentence', 'listening_cue', 'speaking_unit', 'alignment_unit')),
            source_id           uuid NOT NULL,
            anchor              jsonb NOT NULL DEFAULT '{}'::jsonb,
            relation            text NOT NULL DEFAULT 'example'
                                CHECK (relation IN ('example', 'definition', 'contrast', 'pronunciation', 'syntax')),
            created_at          timestamptz NOT NULL DEFAULT now(),
            UNIQUE (knowledge_entry_id, source_type, source_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_guidance_evidence_source "
        "ON guidance.evidence_links(source_type, source_id)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS guidance.events (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id          uuid NOT NULL REFERENCES guidance.sessions(id) ON DELETE CASCADE,
            anonymous_id        uuid,
            client_event_id     text NOT NULL CHECK (length(client_event_id) BETWEEN 8 AND 80),
            event_type          text NOT NULL CHECK (event_type IN (
                                    'session_open', 'session_close', 'message_user', 'message_assistant',
                                    'hint_shown', 'hint_action', 'feedback', 'knowledge_open',
                                    'language_switch', 'tab_view', 'anchor_open', 'ask_submit'
                                )),
            module_id           text NOT NULL DEFAULT 'guidance',
            content_item_id     text,
            annotation_id       text,
            trigger             text NOT NULL DEFAULT 'user'
                                CHECK (trigger IN ('user', 'proactive')),
            knowledge_entry_id  uuid,
            confidence          text CHECK (confidence IN ('high', 'medium', 'low', 'uncertain')),
            payload             jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at          timestamptz NOT NULL DEFAULT now(),
            UNIQUE (session_id, client_event_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_guidance_events_session_time "
        "ON guidance.events(session_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_guidance_events_module_time "
        "ON guidance.events(module_id, created_at DESC)"
    )
    op.execute(
        """
        CREATE TRIGGER trg_guidance_events_immutable
        BEFORE UPDATE OR DELETE ON guidance.events
        FOR EACH ROW EXECUTE FUNCTION forbid_mutation()
        """
    )

    op.execute(
        """
        CREATE TRIGGER trg_guidance_knowledge_updated_at
        BEFORE UPDATE ON guidance.knowledge_entries
        FOR EACH ROW EXECUTE FUNCTION set_updated_at()
        """
    )


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS guidance CASCADE")
