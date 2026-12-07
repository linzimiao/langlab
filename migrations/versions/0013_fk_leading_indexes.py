"""Add leading indexes for foreign keys and event lookups.

Revision ID: 0013_fk_leading_indexes
Revises: 0012_hint_states
Create Date: 2026-12-07

The audit found 69 foreign-key columns without a leading index.  Without one,
``DELETE``/``UPDATE`` on the referenced row and owner-path queries fall back to
sequential scans.  ``RELATIONS`` lists the audited columns; three additional
``user_id`` columns only had partial indexes predicated on
``revoked_at IS NULL``, which cannot serve foreign-key checks, so they get full
indexes here as well.

Event tables also lacked lookup indexes on ``research_id`` / ``content_item_id``;
those are appended as partial indexes because both columns are optional.

All indexes are built concurrently with a short ``lock_timeout`` so a busy
writer cannot block the migration indefinitely.
"""

from __future__ import annotations

from alembic import op

revision = "0013_fk_leading_indexes"
down_revision = "0012_hint_states"
branch_labels = None
depends_on = None

RELATIONS = """
core.pronunciation_events.audio_asset_id
core.pronunciation_events.session_id
core.pronunciation_events.word_occurrence_id
guidance.feedback.hint_id
guidance.feedback.knowledge_entry_id
guidance.feedback.message_id
guidance.hints.knowledge_entry_id
guidance.messages.knowledge_entry_id
guidance.sessions.user_id
language.learner_languages.language
language.registry.fallback
language.settings.base_language
language.settings.content_language
language.settings.explanation_language
language.settings.target_language
language.settings.ui_language
listening.sessions.practice_session_id
public.content_selections.query_id
public.grammar_occurrences.end_occurrence_id
public.grammar_occurrences.start_occurrence_id
public.grammar_occurrences.utterance_id
public.magic_link_tokens.user_id
public.pauses.after_occurrence_id
public.phrase_occurrences.end_occurrence_id
public.phrase_occurrences.start_occurrence_id
public.practice_events.grammar_pattern_id
public.practice_events.phrase_id
public.practice_events.word_occurrence_id
public.practice_sessions.segment_id
public.processing_jobs.input_asset_id
public.processing_jobs.output_asset_id
public.subtitle_versions.segment_id
public.topics.parent_id
public.word_occurrences.speaker_id
reading.corrections.corrected_by
reading.documents.passage_id
reading.documents.transcript_id
reading.fold_groups.anchor_token_id
reading.fold_groups.leader_token_id
reading.fold_groups.sentence_id
reading.paraphrase_units.end_token_id
reading.paraphrase_units.sentence_id
reading.paraphrase_units.start_token_id
reading.passages.segment_id
reading.sentences.alignment_unit_id
reading.sentences.utterance_id
reading.sessions.passage_id
reading.token_links.source_token_id
reading.tokens.alignment_unit_id
reading.tokens.sentence_id
reading.tokens.word_occurrence_id
research.experiments.primary_metric
research.feature_flags.experiment_key
research.findings.effect_metric
research.findings.experiment_key
research.outcomes.assessment_id
speaking.attempt_actions.feedback_id
speaking.attempts.target_id
speaking.sessions.practice_session_id
speaking.sessions.segment_id
speaking.sessions.target_unit_id
writing.attempts.prompt_id
writing.attempts.revision_id
writing.drafts.prompt_id
writing.item_usage.attempt_id
writing.item_usage.session_id
writing.prompts.source_segment_id
writing.sessions.user_id
writing.submissions.prompt_id
public.sessions.user_id
public.user_credentials.user_id
public.user_identities.user_id
"""

EVENT_INDEXES = (
    ("idx_reading_events_research", "reading.events", "research_id"),
    ("idx_writing_events_content", "writing.events", "content_item_id"),
    ("idx_guidance_events_content", "guidance.events", "content_item_id"),
)


def _index_name(table: str, column: str) -> str:
    return f"idx_{table}_{column}"


def _relation_list() -> list[tuple[str, str, str]]:
    relations = []
    for line in RELATIONS.strip().splitlines():
        schema, table, column = line.strip().split(".")
        relations.append((schema, table, column))
    return relations


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        for schema, table, column in _relation_list():
            op.execute(
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS "
                f"{_index_name(table, column)} "
                f"ON {schema}.{table} ({column})"
            )
        for name, qualified, column in EVENT_INDEXES:
            op.execute(
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} "
                f"ON {qualified} ({column}) WHERE {column} IS NOT NULL"
            )
        op.execute("RESET lock_timeout")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        for name, qualified, _ in EVENT_INDEXES:
            schema = qualified.split(".", 1)[0]
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {schema}.{name}")
        for schema, table, column in _relation_list():
            op.execute(
                f"DROP INDEX CONCURRENTLY IF EXISTS "
                f"{schema}.{_index_name(table, column)}"
            )
        op.execute("RESET lock_timeout")
