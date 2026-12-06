"""Speaking practice targets, attempts, scores, feedback and actions.

Revision ID: 0005_speaking_scoring
Revises: 0004_platform_activity_events
Create Date: 2026-12-06

Stage 3 stores only derived acoustic features by default. Raw recordings are
optional and referenced by an opaque object key; the browser never receives a
public audio URL for learner recordings.
"""

from __future__ import annotations

from alembic import op

revision = "0005_speaking_scoring"
down_revision = "0004_platform_activity_events"

SPEAKING_EVENTS = (
    "speaking_practice_open",
    "speaking_target_select",
    "speaking_direction_change",
    "speaking_record_start",
    "speaking_record_stop",
    "speaking_attempt_scored",
    "speaking_self_assess",
    "speaking_compare_open",
    "speaking_feedback_action",
)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS speaking.segments (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            segment_id          uuid NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
            target_unit_id      uuid NOT NULL UNIQUE
                                REFERENCES core.alignment_units(id) ON DELETE CASCADE,
            level               text NOT NULL
                                CHECK (level IN ('word', 'chunk', 'sentence', 'phenomenon')),
            text                text NOT NULL,
            spoken_text         text,
            start_ms            integer NOT NULL CHECK (start_ms >= 0),
            end_ms              integer NOT NULL CHECK (end_ms > start_ms),
            audio_url           text NOT NULL,
            language_tag        text NOT NULL DEFAULT 'en',
            is_verified         boolean NOT NULL DEFAULT false,
            reference_features  jsonb NOT NULL DEFAULT '{}'::jsonb,
            feature_version     text NOT NULL DEFAULT 'feat-1.0',
            rubric_version      text NOT NULL DEFAULT 'speech-1.0',
            created_at          timestamptz NOT NULL DEFAULT now(),
            updated_at          timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_segments_segment_level "
        "ON speaking.segments(segment_id, level, start_ms)"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_speaking_segments_updated_at ON speaking.segments"
    )
    op.execute(
        "CREATE TRIGGER trg_speaking_segments_updated_at "
        "BEFORE UPDATE ON speaking.segments "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS speaking.attempts (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id          uuid NOT NULL,
            client_attempt_id   text NOT NULL
                                CHECK (length(client_attempt_id) BETWEEN 8 AND 80),
            user_id             uuid REFERENCES users(id) ON DELETE SET NULL,
            anonymous_id        uuid,
            target_id           uuid NOT NULL
                                REFERENCES speaking.segments(id) ON DELETE RESTRICT,
            target_unit_id      uuid NOT NULL,
            target_segment_id   uuid NOT NULL,
            direction           text NOT NULL CHECK (direction IN ('forward', 'reverse')),
            playback_rate       numeric(4,2) NOT NULL
                                CHECK (playback_rate >= 0.25 AND playback_rate <= 2.0),
            duration_ms         integer NOT NULL
                                CHECK (duration_ms >= 300 AND duration_ms <= 20000),
            status              text NOT NULL DEFAULT 'scored'
                                CHECK (status IN ('recorded', 'scored', 'failed')),
            rubric_version      text NOT NULL,
            model_version       text NOT NULL,
            feature_version     text NOT NULL,
            feedback_version    text NOT NULL,
            features            jsonb NOT NULL DEFAULT '{}'::jsonb,
            overall_score       numeric(5,2) CHECK (overall_score BETWEEN 0 AND 100),
            confidence          numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
            feedback_due        boolean NOT NULL DEFAULT false,
            result              jsonb NOT NULL DEFAULT '{}'::jsonb,
            retention           text NOT NULL DEFAULT 'ephemeral'
                                CHECK (retention IN ('ephemeral', 'saved')),
            audio_asset_id      uuid,
            audio_object_key    text,
            experiment_id       text,
            variant             text,
            client_meta         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at          timestamptz NOT NULL DEFAULT now(),
            CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL),
            UNIQUE (session_id, client_attempt_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_attempts_session_time "
        "ON speaking.attempts(session_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_attempts_target_time "
        "ON speaking.attempts(target_unit_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_attempts_owner_time "
        "ON speaking.attempts(user_id, created_at DESC) WHERE user_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_attempts_anon_time "
        "ON speaking.attempts(anonymous_id, created_at DESC) WHERE anonymous_id IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS speaking.attempt_scores (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            attempt_id          uuid NOT NULL
                                REFERENCES speaking.attempts(id) ON DELETE CASCADE,
            dimension           text NOT NULL
                                CHECK (dimension IN ('segmental', 'prosody', 'fluency', 'completeness')),
            score               numeric(5,2) NOT NULL CHECK (score BETWEEN 0 AND 100),
            weight              numeric(4,3) NOT NULL CHECK (weight BETWEEN 0 AND 1),
            confidence          numeric(4,3) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
            evidence            jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at          timestamptz NOT NULL DEFAULT now(),
            UNIQUE (attempt_id, dimension)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS speaking.feedback_items (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            attempt_id          uuid NOT NULL
                                REFERENCES speaking.attempts(id) ON DELETE CASCADE,
            dimension           text NOT NULL
                                CHECK (dimension IN ('segmental', 'prosody', 'fluency', 'completeness')),
            severity            text NOT NULL CHECK (severity IN ('info', 'warn', 'block')),
            start_ms            integer,
            end_ms              integer,
            token_ref           text,
            message_key         text NOT NULL,
            params              jsonb NOT NULL DEFAULT '{}'::jsonb,
            suggestion          text NOT NULL,
            status              text NOT NULL DEFAULT 'active'
                                CHECK (status IN ('active', 'accepted', 'dismissed')),
            created_at          timestamptz NOT NULL DEFAULT now(),
            CHECK (start_ms IS NULL OR end_ms IS NULL OR end_ms > start_ms)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_feedback_attempt "
        "ON speaking.feedback_items(attempt_id, dimension)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS speaking.attempt_actions (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            attempt_id          uuid NOT NULL
                                REFERENCES speaking.attempts(id) ON DELETE CASCADE,
            feedback_id         uuid
                                REFERENCES speaking.feedback_items(id) ON DELETE SET NULL,
            action              text NOT NULL
                                CHECK (action IN ('retry', 'accept', 'dismiss', 'skip', 'self_rate', 'compare_open')),
            self_rating         smallint CHECK (self_rating BETWEEN 1 AND 5),
            new_attempt_id      uuid REFERENCES speaking.attempts(id) ON DELETE SET NULL,
            client_action_id    text NOT NULL
                                CHECK (length(client_action_id) BETWEEN 8 AND 80),
            metadata            jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at          timestamptz NOT NULL DEFAULT now(),
            UNIQUE (attempt_id, client_action_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_actions_attempt "
        "ON speaking.attempt_actions(attempt_id, created_at)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_actions_new_attempt "
        "ON speaking.attempt_actions(new_attempt_id) WHERE new_attempt_id IS NOT NULL"
    )

    # The shared ledger stays append-only; stage 3 only widens the event vocabulary.
    op.execute(
        "ALTER TABLE core.activity_events "
        "DROP CONSTRAINT IF EXISTS activity_events_event_type_check"
    )
    events = ", ".join(f"'{event}'" for event in SPEAKING_EVENTS)
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        "CHECK (event_type IN ("
        "'subtitle_fold', 'subtitle_layer', 'subtitle_anchor_click', 'subtitle_mode', "
        f"'module_open', {events}))"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE core.activity_events "
        "DROP CONSTRAINT IF EXISTS activity_events_event_type_check"
    )
    op.execute(
        "ALTER TABLE core.activity_events ADD CONSTRAINT activity_events_event_type_check "
        "CHECK (event_type IN ('subtitle_fold', 'subtitle_layer', "
        "'subtitle_anchor_click', 'subtitle_mode', 'module_open'))"
    )
    op.execute("DROP TABLE IF EXISTS speaking.attempt_actions")
    op.execute("DROP TABLE IF EXISTS speaking.feedback_items")
    op.execute("DROP TABLE IF EXISTS speaking.attempt_scores")
    op.execute("DROP TABLE IF EXISTS speaking.attempts")
    op.execute("DROP TABLE IF EXISTS speaking.segments")
