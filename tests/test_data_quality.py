"""Data-quality invariants for the seeded Segment 01 corpus."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from db.seed_media_manifest import expected_media_counts
from sqlalchemy import text

pytestmark = pytest.mark.db

ROOT = Path(__file__).resolve().parents[1]


def test_baseline_counts(conn):
    counts = conn.execute(
        text(
            """
            SELECT
              (SELECT count(*) FROM video_sources) AS videos,
              (SELECT count(*) FROM segments) AS segments,
              (SELECT count(*) FROM utterances) AS utterances,
              (SELECT count(*) FROM words) AS words,
              (SELECT count(*) FROM word_occurrences) AS occurrences,
              (SELECT count(*) FROM speakers) AS speakers,
              (SELECT count(*) FROM pauses) AS pauses,
              (SELECT count(*) FROM media_assets WHERE deleted_at IS NULL) AS assets,
              (SELECT count(*) FROM processing_jobs) AS jobs,
              (SELECT count(*) FROM subtitle_versions WHERE deleted_at IS NULL) AS subtitles,
              (SELECT count(*) FROM practice_sessions) AS sessions
            """
        )
    ).mappings().one()
    expected_assets, expected_jobs = expected_media_counts()
    assert dict(counts) == {
        "videos": 1,
        "segments": 1,
        "utterances": 66,
        "words": 275,
        "occurrences": 701,
        "speakers": 2,
        "pauses": 13,
        "assets": expected_assets,
        "jobs": expected_jobs,
        "subtitles": 2,
        "sessions": 0,
    }


def test_segment_duration(conn):
    duration = conn.execute(text("SELECT duration_seconds FROM segments")).scalar_one()
    assert float(duration) == pytest.approx(224.6, abs=0.001)


def test_utterances_inside_segment(conn):
    bad = conn.execute(
        text(
            """
            SELECT count(*) FROM utterances u JOIN segments s ON s.id = u.segment_id
            WHERE u.start_seconds < s.start_seconds OR u.end_seconds > s.end_seconds
               OR u.start_seconds >= u.end_seconds
            """
        )
    ).scalar_one()
    assert bad == 0


def test_words_inside_utterances(conn):
    bad = conn.execute(
        text(
            """
            SELECT count(*) FROM word_occurrences wo
            JOIN utterances u ON u.id = wo.utterance_id
            WHERE wo.start_seconds < u.start_seconds - 0.001
               OR wo.end_seconds > u.end_seconds + 0.001
               OR wo.start_seconds >= wo.end_seconds
            """
        )
    ).scalar_one()
    assert bad == 0


def test_utterance_word_counts_match(conn):
    bad = conn.execute(
        text(
            """
            SELECT count(*) FROM utterances u
            WHERE u.word_count <> (SELECT count(*) FROM word_occurrences wo WHERE wo.utterance_id = u.id)
            """
        )
    ).scalar_one()
    assert bad == 0


def test_occurrence_speaker_matches_utterance(conn):
    bad = conn.execute(
        text(
            """
            SELECT count(*) FROM word_occurrences wo
            JOIN utterances u ON u.id = wo.utterance_id
            WHERE wo.speaker_id <> u.speaker_id
            """
        )
    ).scalar_one()
    assert bad == 0


def test_view_stats_matches_direct_counts(conn):
    view = conn.execute(
        text(
            """
            SELECT utterance_count, word_occurrence_count, distinct_word_count,
                   speaker_count, pause_count
            FROM v_segment_stats
            """
        )
    ).mappings().one()
    direct = conn.execute(
        text(
            """
            SELECT
              (SELECT count(*) FROM utterances) AS utterance_count,
              (SELECT count(*) FROM word_occurrences) AS word_occurrence_count,
              (SELECT count(DISTINCT word_id) FROM word_occurrences) AS distinct_word_count,
              (SELECT count(*) FROM speakers) AS speaker_count,
              (SELECT count(*) FROM pauses) AS pause_count
            """
        )
    ).mappings().one()
    assert dict(view) == dict(direct)


def test_media_hashes_and_sizes(conn):
    bad = conn.execute(
        text(
            """
            SELECT count(*) FROM media_assets
            WHERE sha256 !~ '^[0-9a-f]{64}$' OR bytes <= 0
            """
        )
    ).scalar_one()
    assert bad == 0
    authoritative = conn.execute(
        text(
            """
            SELECT count(*) FROM subtitle_versions
            WHERE is_authoritative
            """
        )
    ).scalar_one()
    assert authoritative == 0
    verified = conn.execute(
        text(
            """
            SELECT count(*) FROM subtitle_versions
            WHERE metadata->>'verification' IS NULL
            """
        )
    ).scalar_one()
    assert verified == 0


def test_full_text_search(conn):
    rows = conn.execute(
        text(
            """
            SELECT count(*) FROM utterances
            WHERE text_tsv @@ websearch_to_tsquery('english', 'commitment')
            """
        )
    ).scalar_one()
    assert rows >= 1


def test_no_empty_utterances(conn):
    blank = conn.execute(
        text("SELECT count(*) FROM utterances WHERE length(btrim(text)) = 0")
    ).scalar_one()
    assert blank == 0


def test_verify_sql_passes():
    psql = shutil.which("psql")
    if psql is None:
        pytest.skip("psql client not installed")
    url = os.environ.get("TEST_DATABASE_URL", "postgresql:///langlab_test")
    url = url.replace("postgresql+psycopg://", "postgresql://", 1)
    expected_assets, expected_jobs = expected_media_counts()
    result = subprocess.run(
        [psql, url, "-v", "ON_ERROR_STOP=1", "-f", str(ROOT / "db" / "verify.sql")],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PGOPTIONS": (
                f"-c langlab.expected_assets={expected_assets} "
                f"-c langlab.expected_jobs={expected_jobs}"
            ),
        },
    )
    assert result.returncode == 0, result.stderr
    assert "ALL CHECKS PASSED" in result.stdout


def test_foreign_keys_have_leading_index(conn):
    missing = conn.execute(
        text(
            """
            WITH fk AS (
              SELECT c.conrelid, c.conkey,
                     ARRAY(
                       SELECT a.attname
                       FROM unnest(c.conkey) WITH ORDINALITY k(attnum, ord)
                       JOIN pg_attribute a
                         ON a.attrelid = c.conrelid AND a.attnum = k.attnum
                       ORDER BY k.ord
                     ) AS cols
              FROM pg_constraint c
              WHERE c.contype = 'f'
            )
            SELECT n.nspname || '.' || cl.relname || '.' || fk.cols[1]
            FROM fk
            JOIN pg_class cl ON cl.oid = fk.conrelid
            JOIN pg_namespace n ON n.oid = cl.relnamespace
            WHERE n.nspname IN (
              'public', 'core', 'listening', 'speaking', 'reading',
              'writing', 'guidance', 'language', 'research'
            )
              AND NOT EXISTS (
                SELECT 1
                FROM pg_index i
                WHERE i.indrelid = fk.conrelid
                  AND i.indisvalid
                  AND (
                    SELECT array_agg(a.attname ORDER BY k.ord)
                    FROM unnest(i.indkey) WITH ORDINALITY k(attnum, ord)
                    JOIN pg_attribute a
                      ON a.attrelid = i.indrelid AND a.attnum = k.attnum
                    WHERE k.ord <= array_length(fk.cols, 1)
                  ) = fk.cols
              )
            ORDER BY 1
            """
        )
    ).scalars().all()
    assert missing == []
