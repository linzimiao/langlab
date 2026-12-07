"""2B lexical layer: stable lemma/form identity and cross-material reuse."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from api.platform.lexicon import ensure_word, lemma_uuid, word_form_uuid
from sqlalchemy import text

pytestmark = pytest.mark.api

ROOT = Path(__file__).resolve().parents[1]


def _test_url() -> str:
    return os.environ.get("TEST_DATABASE_URL", "postgresql:///langlab_test").replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


def _snapshot() -> dict[str, object]:
    with psycopg.connect(_test_url()) as connection:
        words = connection.execute(
            "SELECT count(*), md5(string_agg(id::text || ':' || coalesce(lemma_id::text, '') "
            "|| ':' || coalesce(word_form_id::text, ''), ',' ORDER BY id)) FROM words"
        ).fetchone()
        lemmas = connection.execute(
            "SELECT count(*), md5(string_agg(id::text, ',' ORDER BY id)) FROM core.lemmas"
        ).fetchone()
        forms = connection.execute(
            "SELECT count(*), md5(string_agg(id::text, ',' ORDER BY id)) FROM core.word_forms"
        ).fetchone()
        occurrences = connection.execute(
            "SELECT count(*), count(word_form_id), "
            "md5(string_agg(id::text || ':' || coalesce(word_form_id::text, ''), ',' ORDER BY id)) "
            "FROM word_occurrences"
        ).fetchone()
    return {
        "words": words,
        "lemmas": lemmas,
        "forms": forms,
        "occurrences": occurrences,
    }


def test_backfill_links_every_word_and_occurrence(conn):
    missing_words = conn.execute(
        text("SELECT count(*) FROM words WHERE lemma_id IS NULL OR word_form_id IS NULL")
    ).scalar_one()
    assert missing_words == 0
    missing_occurrences = conn.execute(
        text("SELECT count(*) FROM word_occurrences WHERE word_form_id IS NULL")
    ).scalar_one()
    assert missing_occurrences == 0

    lemma_mismatch = conn.execute(
        text(
            """
            SELECT count(*) FROM words w
            JOIN core.lemmas l ON l.id = w.lemma_id
            WHERE l.language <> w.language OR l.normalized <> w.normalized
            """
        )
    ).scalar_one()
    assert lemma_mismatch == 0
    form_mismatch = conn.execute(
        text(
            """
            SELECT count(*) FROM words w
            JOIN core.word_forms f ON f.id = w.word_form_id
            WHERE f.lemma_id <> w.lemma_id
               OR f.language <> w.language
               OR f.normalized <> w.normalized
            """
        )
    ).scalar_one()
    assert form_mismatch == 0
    occurrence_mismatch = conn.execute(
        text(
            """
            SELECT count(*) FROM word_occurrences wo
            JOIN words w ON w.id = wo.word_id
            WHERE wo.word_form_id <> w.word_form_id
            """
        )
    ).scalar_one()
    assert occurrence_mismatch == 0

    words, lemmas, forms = conn.execute(
        text(
            """
            SELECT (SELECT count(*) FROM words),
                   (SELECT count(*) FROM core.lemmas),
                   (SELECT count(*) FROM core.word_forms)
            """
        )
    ).one()
    assert (words, lemmas, forms) == (275, 275, 275)
    baseline = conn.execute(
        text("SELECT count(*) FROM core.lemmas WHERE rule_set_version = 'baseline-v1'")
    ).scalar_one()
    assert baseline == lemmas
    assert conn.execute(text("SELECT count(*) FROM word_occurrences")).scalar_one() == 701


def test_seed_is_idempotent_for_the_lexical_layer():
    before = _snapshot()
    assert before["words"][0] == 275
    assert before["lemmas"][0] == 275
    assert before["forms"][0] == 275
    assert before["occurrences"][0] == 701
    assert before["occurrences"][1] == 701

    env = dict(os.environ)
    env["DATABASE_URL"] = _test_url()
    env["LANG_LAB_MEDIA_ROOT"] = "/tmp/langlab-media-unavailable"
    for _ in range(2):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "db/seed_seg01.py")],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert proc.returncode == 0, proc.stderr

    after = _snapshot()
    assert after == before
    with psycopg.connect(_test_url()) as connection:
        rows = connection.execute(
            "SELECT w.id, w.lemma_id, w.word_form_id, l.id, f.id "
            "FROM words w JOIN core.lemmas l ON l.id = w.lemma_id "
            "JOIN core.word_forms f ON f.id = w.word_form_id "
            "WHERE w.normalized IN ('commitment', 'you', 'sit') ORDER BY w.normalized"
        ).fetchall()
    assert len(rows) == 3
    for _word_id, lemma_id, form_id, joined_lemma, joined_form in rows:
        assert (lemma_id, form_id) == (joined_lemma, joined_form)


def test_same_word_in_second_material_reuses_ids(conn):
    existing = conn.execute(
        text(
            """
            SELECT w.id, w.lemma_id, w.word_form_id
            FROM words w WHERE w.language = 'en' AND w.normalized = 'commitment'
            """
        )
    ).mappings().one()
    assert existing["lemma_id"] == lemma_uuid("en", "commitment")
    assert existing["word_form_id"] == word_form_uuid("en", "commitment")

    word_id, lemma_id, form_id = ensure_word(
        conn,
        language="en",
        normalized="commitment",
        lemma="commitment",
        display_form="commitment",
        frequency=1,
        rule_set_version="test-material-v2",
    )
    assert word_id == existing["id"]
    assert lemma_id == existing["lemma_id"]
    assert form_id == existing["word_form_id"]

    platform_id = conn.execute(text("SELECT id FROM platforms LIMIT 1")).scalar_one()
    video_id = uuid.uuid4()
    conn.execute(
        text(
            """
            INSERT INTO video_sources (id, platform_id, external_id, url, title)
            VALUES (:id, :platform_id, :external_id, :url, :title)
            """
        ),
        {
            "id": video_id,
            "platform_id": platform_id,
            "external_id": f"pytest-{uuid.uuid4()}",
            "url": "https://example.invalid/pytest-second-material",
            "title": "Second material (synthetic)",
        },
    )
    segment_id = uuid.uuid4()
    conn.execute(
        text(
            """
            INSERT INTO segments (id, video_source_id, idx, start_seconds, end_seconds, title)
            VALUES (:id, :video_id, 1, 0, 5, 'Second material segment')
            """
        ),
        {"id": segment_id, "video_id": video_id},
    )
    speaker_id = uuid.uuid4()
    conn.execute(
        text(
            """
            INSERT INTO speakers (id, segment_id, label, display_name)
            VALUES (:id, :segment_id, 'A', 'Speaker A')
            """
        ),
        {"id": speaker_id, "segment_id": segment_id},
    )
    utterance_id = uuid.uuid4()
    conn.execute(
        text(
            """
            INSERT INTO utterances
                (id, segment_id, idx, speaker_id, start_seconds, end_seconds, text)
            VALUES (:id, :segment_id, 1, :speaker_id, 0, 2, 'commitment')
            """
        ),
        {
            "id": utterance_id,
            "segment_id": segment_id,
            "speaker_id": speaker_id,
        },
    )
    conn.execute(
        text(
            """
            INSERT INTO word_occurrences
                (id, word_id, segment_id, utterance_id, speaker_id, idx,
                 start_seconds, end_seconds, surface, word_form_id)
            VALUES
                (:id, :word_id, :segment_id, :utterance_id, :speaker_id, 0,
                 0, 1, 'commitment', :word_form_id)
            """
        ),
        {
            "id": uuid.uuid4(),
            "word_id": word_id,
            "segment_id": segment_id,
            "utterance_id": utterance_id,
            "speaker_id": speaker_id,
            "word_form_id": form_id,
        },
    )

    stored = conn.execute(
        text(
            """
            SELECT wo.word_id, wo.word_form_id
            FROM word_occurrences wo WHERE wo.segment_id = :sid
            """
        ),
        {"sid": segment_id},
    ).mappings().one()
    assert stored["word_id"] == existing["id"]
    assert stored["word_form_id"] == existing["word_form_id"]
    assert conn.execute(text("SELECT count(*) FROM words")).scalar_one() == 275
    assert conn.execute(text("SELECT count(*) FROM core.lemmas")).scalar_one() == 275
    assert conn.execute(text("SELECT count(*) FROM core.word_forms")).scalar_one() == 275
    assert (
        conn.execute(
            text(
                "SELECT count(*) FROM word_occurrences wo WHERE wo.segment_id = :sid"
            ),
            {"sid": segment_id},
        ).scalar_one()
        == 1
    )
