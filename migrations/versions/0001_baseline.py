"""Baseline schema v0.1 (30 tables, 2 views, triggers).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-06
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA_FILE = Path(__file__).resolve().parents[2] / "db" / "schema.sql"

DROP_ORDER = [
    "embeddings",
    "point_ledger",
    "mastery_states",
    "practice_events",
    "practice_sessions",
    "language_notes",
    "word_senses",
    "grammar_occurrences",
    "grammar_patterns",
    "phrase_occurrences",
    "phrases",
    "subtitle_versions",
    "processing_jobs",
    "media_assets",
    "pauses",
    "word_occurrences",
    "words",
    "utterances",
    "speakers",
    "segments",
    "content_selections",
    "discovery_results",
    "discovery_queries",
    "video_topics",
    "topics",
    "video_sources",
    "platforms",
    "learning_goals",
    "user_profiles",
    "users",
]


def upgrade() -> None:
    schema = SCHEMA_FILE.read_text(encoding="utf-8")
    # Execute through the raw psycopg cursor: the schema uses ``%`` inside
    # format()/LIKE expressions, which SQLAlchemy's paramstyle would treat as
    # placeholders. Alembic still owns the surrounding transaction.
    driver_connection = op.get_bind().connection.driver_connection
    with driver_connection.cursor() as cursor:
        cursor.execute(schema)


def downgrade() -> None:
    # Extensions are left in place: they may be shared by other schemas on the
    # same database and dropping them requires elevated privileges.
    op.execute("DROP VIEW IF EXISTS v_video_catalog")
    op.execute("DROP VIEW IF EXISTS v_segment_stats")
    for table in DROP_ORDER:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS forbid_mutation() CASCADE")
    op.execute("DROP FUNCTION IF EXISTS set_updated_at() CASCADE")
