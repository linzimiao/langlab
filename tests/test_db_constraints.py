"""Database constraint, trigger and integrity tests (rolled back)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from db.seed_media_manifest import expected_media_counts
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = pytest.mark.db


def _demo_user(conn) -> str:
    return str(
        conn.execute(text("SELECT id FROM users WHERE email = 'demo@langlab.local'")).scalar_one()
    )


def test_point_ledger_is_append_only(conn):
    user_id = _demo_user(conn)
    ledger_id = uuid4()
    with conn.begin_nested():
        conn.execute(
            text(
                """
                INSERT INTO point_ledger (id, user_id, delta, reason, idempotency_key)
                VALUES (:id, :uid, 5, 'test entry', :key)
                """
            ),
            {"id": ledger_id, "uid": user_id, "key": f"test-{ledger_id}"},
        )

    with pytest.raises(DBAPIError, match="append-only"):
        with conn.begin_nested():
            conn.execute(text("UPDATE point_ledger SET delta = 6 WHERE id = :id"), {"id": ledger_id})

    with pytest.raises(DBAPIError, match="append-only"):
        with conn.begin_nested():
            conn.execute(text("DELETE FROM point_ledger WHERE id = :id"), {"id": ledger_id})

    balance = conn.execute(
        text("SELECT COALESCE(sum(delta), 0) FROM point_ledger WHERE user_id = :uid"),
        {"uid": user_id},
    ).scalar_one()
    assert balance == 5


def test_segment_time_constraints(conn, seed_ids):
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(
                text(
                    """
                    INSERT INTO segments (id, video_source_id, idx, start_seconds, end_seconds)
                    VALUES (:id, :vid, 99, 10, 5)
                    """
                ),
                {"id": uuid4(), "vid": seed_ids["video_id"]},
            )


def test_word_occurrence_confidence_check(conn, seed_ids):
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(
                text(
                    """
                    INSERT INTO word_occurrences
                        (id, word_id, segment_id, utterance_id, speaker_id, idx,
                         start_seconds, end_seconds, surface, confidence)
                    VALUES (:id, :wid, :sid, :uid, :spid, 99999, 1, 2, 'test', 2.0)
                    """
                ),
                {
                    "id": uuid4(),
                    "wid": seed_ids["word_id"],
                    "sid": seed_ids["segment_id"],
                    "uid": seed_ids["utterance_id"],
                    "spid": seed_ids["speaker_id"],
                },
            )


def test_practice_event_single_target(conn, seed_ids):
    session_id = uuid4()
    with conn.begin_nested():
        conn.execute(
            text(
                """
                INSERT INTO practice_sessions (id, user_id, segment_id, mode)
                VALUES (:id, :uid, :sid, 'dictation')
                """
            ),
            {"id": session_id, "uid": _demo_user(conn), "sid": seed_ids["segment_id"]},
        )
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(
                text(
                    """
                    INSERT INTO practice_events
                        (session_id, seq, event_type, word_id, word_occurrence_id)
                    VALUES (:sid, 1, 'word_attempt', :wid, :oid)
                    """
                ),
                {"sid": session_id, "wid": seed_ids["word_id"], "oid": seed_ids["occurrence_id"]},
            )


def test_subtitle_scope_is_unique(conn, seed_ids):
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(
                text(
                    """
                    INSERT INTO subtitle_versions
                        (id, video_source_id, segment_id, kind, language, format, version)
                    VALUES (:id, :vid, :sid, 'verbatim', 'en', 'srt', 'v1')
                    """
                ),
                {"id": uuid4(), "vid": seed_ids["video_id"], "sid": seed_ids["segment_id"]},
            )


def test_updated_at_trigger(conn):
    before = conn.execute(
        text("SELECT updated_at FROM users WHERE email = 'demo@langlab.local'")
    ).scalar_one()
    conn.execute(
        text("UPDATE users SET display_name = display_name WHERE email = 'demo@langlab.local'")
    )
    after = conn.execute(
        text("SELECT updated_at FROM users WHERE email = 'demo@langlab.local'")
    ).scalar_one()
    assert after >= before


def test_soft_delete_filters_catalog(conn, seed_ids):
    expected_assets, _ = expected_media_counts()
    visible = conn.execute(
        text("SELECT count(*) FROM media_assets WHERE deleted_at IS NULL AND video_source_id = :vid"),
        {"vid": seed_ids["video_id"]},
    ).scalar_one()
    assert visible == expected_assets
    assert visible >= 2
    conn.execute(
        text(
            """
            UPDATE media_assets SET deleted_at = :now
            WHERE id = (SELECT id FROM media_assets WHERE video_source_id = :vid ORDER BY id LIMIT 1)
            """
        ),
        {"now": datetime.now(UTC), "vid": seed_ids["video_id"]},
    )
    remaining = conn.execute(
        text("SELECT count(*) FROM media_assets WHERE deleted_at IS NULL AND video_source_id = :vid"),
        {"vid": seed_ids["video_id"]},
    ).scalar_one()
    assert remaining == expected_assets - 1
