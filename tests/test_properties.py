"""Property-based checks for corpus invariants and pagination boundaries."""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import text

pytestmark = [pytest.mark.db, pytest.mark.api]

SETTINGS = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture])


@settings(SETTINGS)
@given(index=st.integers(min_value=1, max_value=64))
def test_adjacent_cues_are_monotonic(conn, seed_ids, index):
    rows = conn.execute(
        text(
            """
            SELECT idx, start_seconds, end_seconds
            FROM utterances
            WHERE segment_id = :sid AND idx IN (:idx, :next)
            ORDER BY idx
            """
        ),
        {"sid": seed_ids["segment_id"], "idx": index, "next": index + 1},
    ).all()
    assert len(rows) == 2
    assert rows[0].start_seconds < rows[0].end_seconds
    assert rows[0].end_seconds <= rows[1].start_seconds


@settings(SETTINGS)
@given(index=st.integers(min_value=0, max_value=700))
def test_occurrence_stays_inside_its_utterance(conn, seed_ids, index):
    row = conn.execute(
        text(
            """
            SELECT wo.start_seconds, wo.end_seconds, u.start_seconds AS u_start, u.end_seconds AS u_end
            FROM word_occurrences wo
            JOIN utterances u ON u.id = wo.utterance_id
            WHERE wo.segment_id = :sid
            ORDER BY wo.idx
            LIMIT 1 OFFSET :idx
            """
        ),
        {"sid": seed_ids["segment_id"], "idx": index},
    ).one()
    assert row.start_seconds >= row.u_start
    assert row.end_seconds <= row.u_end
    assert row.start_seconds < row.end_seconds


@settings(SETTINGS)
@given(index=st.integers(min_value=0, max_value=65))
def test_word_count_matches_occurrence_rows(conn, seed_ids, index):
    row = conn.execute(
        text(
            """
            SELECT u.id, u.word_count,
                   (SELECT count(*) FROM word_occurrences wo WHERE wo.utterance_id = u.id) AS actual
            FROM utterances u
            WHERE u.segment_id = :sid
            ORDER BY u.idx
            LIMIT 1 OFFSET :idx
            """
        ),
        {"sid": seed_ids["segment_id"], "idx": index},
    ).one()
    assert row.word_count == row.actual


@settings(SETTINGS)
@given(index=st.integers(min_value=0, max_value=700))
def test_no_orphan_occurrences(conn, seed_ids, index):
    row = conn.execute(
        text(
            """
            SELECT wo.id, u.id AS utterance_id, w.id AS word_id
            FROM word_occurrences wo
            LEFT JOIN utterances u ON u.id = wo.utterance_id
            LEFT JOIN words w ON w.id = wo.word_id
            WHERE wo.segment_id = :sid
            ORDER BY wo.idx
            LIMIT 1 OFFSET :idx
            """
        ),
        {"sid": seed_ids["segment_id"], "idx": index},
    ).one()
    assert row.utterance_id is not None
    assert row.word_id is not None


@settings(SETTINGS)
@given(limit=st.integers(min_value=1, max_value=50), offset=st.integers(min_value=0, max_value=80))
def test_cue_pagination_matches_ordered_slice(client, conn, seed_ids, limit, offset):
    expected = [
        str(row[0])
        for row in conn.execute(
            text("SELECT id FROM utterances WHERE segment_id = :sid ORDER BY idx"),
            {"sid": seed_ids["segment_id"]},
        ).all()
    ]
    response = client.get(
        f"/api/v1/segments/{seed_ids['segment_id']}/cues",
        params={"limit": limit, "offset": offset},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 66
    assert body["limit"] == limit
    assert body["offset"] == offset
    assert [item["id"] for item in body["items"]] == expected[offset : offset + limit]
