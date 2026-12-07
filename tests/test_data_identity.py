"""2A data identity: subtitle/alignment versions and the content registry."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path
from uuid import UUID

import pytest
from api.domains.listening.service import _cues
from api.platform.content_registry import content_item_uuid
from api.platform.versioning import (
    alignment_content_hash,
    clone_alignment_version_for_edit,
    ensure_alignment_version,
    ensure_subtitle_version,
    subtitle_content_hash,
)
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.db

ROOT = Path(__file__).resolve().parents[1]

REGISTRY_TABLES = (
    "core.activity_events",
    "core.hint_states",
    "core.onboarding_states",
    "guidance.events",
    "guidance.sessions",
    "reading.events",
    "writing.events",
    "writing.item_usage",
    "writing.sessions",
)


def _baseline_alignment(conn, segment_id: str) -> dict:
    row = conn.execute(
        text(
            """
            SELECT id, segment_id, subtitle_version_id, version, content_hash
            FROM core.alignment_versions
            WHERE segment_id = :sid AND is_baseline
            ORDER BY created_at
            LIMIT 1
            """
        ),
        {"sid": segment_id},
    ).mappings().first()
    assert row is not None, "migration 0014 must create a baseline alignment version"
    return dict(row)


def _units(conn, version_id) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            text(
                """
                SELECT id, utterance_id, parent_id, level, ordinal, start_ms, end_ms,
                       text, spoken_text, phenomenon_kind, source
                FROM core.alignment_units
                WHERE alignment_version_id = :vid
                ORDER BY level, ordinal
                """
            ),
            {"vid": version_id},
        ).mappings()
    ]


def _links(conn, version_id) -> list[tuple[str, str, int]]:
    return [
        (str(row[0]), str(row[1]), int(row[2]))
        for row in conn.execute(
            text(
                """
                SELECT l.unit_id, l.word_occurrence_id, l.ordinal
                FROM core.alignment_unit_words l
                JOIN core.alignment_units a ON a.id = l.unit_id
                WHERE a.alignment_version_id = :vid
                ORDER BY l.unit_id, l.ordinal
                """
            ),
            {"vid": version_id},
        )
    ]


def test_subtitle_and_alignment_baseline_hashes_are_canonical(conn, seed_ids):
    subtitles = conn.execute(
        text(
            """
            SELECT id, content, content_hash, is_baseline
            FROM public.subtitle_versions
            WHERE segment_id = :sid
            """
        ),
        {"sid": seed_ids["segment_id"]},
    ).mappings().all()
    assert any(row["is_baseline"] for row in subtitles)
    for row in subtitles:
        assert row["content_hash"] == subtitle_content_hash(row["content"])
        assert len(row["content_hash"]) == 64

    version = _baseline_alignment(conn, seed_ids["segment_id"])
    subtitle_hash = conn.execute(
        text("SELECT content_hash FROM public.subtitle_versions WHERE id = :id"),
        {"id": version["subtitle_version_id"]},
    ).scalar_one()
    assert alignment_content_hash(_units(conn, version["id"]), subtitle_hash) == version["content_hash"]


def test_alignment_seed_version_is_idempotent(conn, seed_ids):
    version = _baseline_alignment(conn, seed_ids["segment_id"])
    units = _units(conn, version["id"])
    links = _links(conn, version["id"])
    version_id, created = ensure_alignment_version(
        conn,
        segment_id=seed_ids["segment_id"],
        subtitle_version_id=version["subtitle_version_id"],
        units=units,
        links=links,
        source="seed",
        metadata={"test": "idempotent"},
    )
    assert str(version_id) == str(version["id"])
    assert created is False


def test_changed_subtitle_creates_version_and_keeps_old(conn, seed_ids):
    source = conn.execute(
        text(
            """
            SELECT video_source_id, segment_id, content, content_sha256,
                   cue_count, word_count
            FROM public.subtitle_versions
            WHERE segment_id = :sid AND kind = 'verbatim' AND content IS NOT NULL
            ORDER BY created_at DESC, version DESC
            LIMIT 1
            """
        ),
        {"sid": seed_ids["segment_id"]},
    ).mappings().one()
    changed = source["content"] + "\n\n99\n00:03:44,000 --> 00:03:45,000\nchanged sentence\n"
    args = dict(
        video_source_id=source["video_source_id"],
        segment_id=source["segment_id"],
        kind="verbatim",
        language="en",
        format_="srt",
        source_path=None,
        content=changed,
        content_sha256=source["content_sha256"],
        cue_count=source["cue_count"],
        word_count=source["word_count"],
        is_authoritative=False,
    )
    version_id, created = ensure_subtitle_version(conn, **args)
    same_id, same_created = ensure_subtitle_version(conn, **args)
    assert created is True
    assert same_created is False
    assert version_id == same_id

    source_id = conn.execute(
        text(
            """
            SELECT id FROM public.subtitle_versions
            WHERE segment_id = :sid AND kind = 'verbatim' AND content = :content
            LIMIT 1
            """
        ),
        {"sid": seed_ids["segment_id"], "content": source["content"]},
    ).scalar_one()
    old = conn.execute(
        text("SELECT content FROM public.subtitle_versions WHERE id = :id"),
        {"id": source_id},
    ).scalar_one()
    # The original row is still queryable and unchanged.
    assert old == source["content"]
    assert version_id != source_id

    baseline = _baseline_alignment(conn, seed_ids["segment_id"])
    before_units = conn.execute(
        text("SELECT count(*) FROM core.alignment_units WHERE alignment_version_id = :vid"),
        {"vid": baseline["id"]},
    ).scalar_one()
    new_version_id, alignment_created = ensure_alignment_version(
        conn,
        segment_id=seed_ids["segment_id"],
        subtitle_version_id=version_id,
        units=_units(conn, baseline["id"]),
        links=_links(conn, baseline["id"]),
        source="seed",
    )
    assert alignment_created is True
    assert str(new_version_id) != str(baseline["id"])
    assert conn.execute(
        text("SELECT count(*) FROM core.alignment_units WHERE alignment_version_id = :vid"),
        {"vid": baseline["id"]},
    ).scalar_one() == before_units
    assert conn.execute(
        text("SELECT count(*) FROM core.alignment_units WHERE alignment_version_id = :vid"),
        {"vid": new_version_id},
    ).scalar_one() == before_units


def test_reads_resolve_latest_alignment_version(conn, seed_ids):
    version = _baseline_alignment(conn, seed_ids["segment_id"])
    units = _units(conn, version["id"])
    for unit in units:
        if unit["level"] == "sentence":
            unit["text"] = unit["text"] + " [v2]"
            break
    new_version_id, created = ensure_alignment_version(
        conn,
        segment_id=seed_ids["segment_id"],
        subtitle_version_id=version["subtitle_version_id"],
        units=units,
        links=_links(conn, version["id"]),
        source="human",
    )
    assert created is True
    _, out_units, levels = _cues(conn, UUID(seed_ids["segment_id"]))
    assert levels.sentence == 66
    assert levels.word == 701
    assert levels.chunk == 220
    assert levels.phenomenon == 102
    assert {str(unit.alignment_version_id) for unit in out_units} == {str(new_version_id)}


def test_alignment_edit_clones_whole_track(conn, seed_ids):
    version = _baseline_alignment(conn, seed_ids["segment_id"])
    before_units = conn.execute(
        text("SELECT count(*) FROM core.alignment_units WHERE alignment_version_id = :vid"),
        {"vid": version["id"]},
    ).scalar_one()
    target = conn.execute(
        text(
            """
            SELECT id, text
            FROM core.alignment_units
            WHERE alignment_version_id = :vid AND level = 'sentence'
            ORDER BY ordinal
            LIMIT 1
            """
        ),
        {"vid": version["id"]},
    ).mappings().one()

    new_unit_id = clone_alignment_version_for_edit(
        conn,
        unit_id=target["id"],
        edits={"text": target["text"] + " [edited]"},
        actor_id=uuid.uuid4(),
    )
    assert str(new_unit_id) != str(target["id"])

    edited = conn.execute(
        text(
            """
            SELECT alignment_version_id, text, source, confidence
            FROM core.alignment_units WHERE id = :id
            """
        ),
        {"id": new_unit_id},
    ).mappings().one()
    assert edited["text"].endswith("[edited]")
    assert edited["source"] == "human"
    assert float(edited["confidence"]) == 1.0
    assert str(edited["alignment_version_id"]) != str(version["id"])

    new_count = conn.execute(
        text("SELECT count(*) FROM core.alignment_units WHERE alignment_version_id = :vid"),
        {"vid": edited["alignment_version_id"]},
    ).scalar_one()
    assert new_count == before_units

    original = conn.execute(
        text("SELECT text FROM core.alignment_units WHERE id = :id"),
        {"id": target["id"]},
    ).scalar_one()
    assert original == target["text"]

    with pytest.raises(DBAPIError):
        with conn.begin_nested():
            conn.execute(
                text("UPDATE core.alignment_units SET text = 'mutated' WHERE id = :id"),
                {"id": new_unit_id},
            )


def test_alignment_uniqueness_is_scoped_to_version(conn, seed_ids):
    version = _baseline_alignment(conn, seed_ids["segment_id"])
    target = conn.execute(
        text(
            """
            SELECT level, ordinal, start_ms, end_ms
            FROM core.alignment_units
            WHERE alignment_version_id = :vid
            ORDER BY level, ordinal
            LIMIT 1
            """
        ),
        {"vid": version["id"]},
    ).mappings().one()
    with pytest.raises(DBAPIError):
        with conn.begin_nested():
            conn.execute(
                text(
                    """
                    INSERT INTO core.alignment_units
                        (segment_id, alignment_version_id, level, ordinal, start_ms,
                         end_ms, text, source)
                    VALUES (:sid, :vid, :level, :ordinal, :start_ms, :end_ms, 'dup', 'rule')
                    """
                ),
                {
                    "sid": seed_ids["segment_id"],
                    "vid": version["id"],
                    **dict(target),
                },
            )


def test_registry_links_every_legacy_text_value(conn):
    for table in REGISTRY_TABLES:
        pending = conn.execute(
            text(
                f"SELECT count(*) FROM {table} "
                "WHERE content_item_id IS NOT NULL AND content_item_uuid IS NULL"
            )
        ).scalar_one()
        assert pending == 0, f"{table} has {pending} unlinked content_item_id values"
        mismatch = conn.execute(
            text(
                f"""
                SELECT count(*) FROM {table} t
                JOIN core.content_items ci ON ci.id = t.content_item_uuid
                WHERE t.content_item_id IS NOT NULL
                  AND ci.source_id <> t.content_item_id
                """
            )
        ).scalar_one()
        assert mismatch == 0, f"{table} has {mismatch} mismatched registry links"


def test_registry_helper_dedupes_and_does_not_mark_new_rows_legacy(conn):
    source_id = f"pytest-{uuid.uuid4()}"
    first = content_item_uuid(conn, module="listening", kind="hint_content", source_id=source_id)
    second = content_item_uuid(conn, module="listening", kind="hint_content", source_id=source_id)
    assert first == second
    row = conn.execute(
        text(
            "SELECT is_legacy FROM core.content_items "
            "WHERE id = :id"
        ),
        {"id": first},
    ).one()
    assert row[0] is False


def test_content_ref_guard_rejects_mismatched_uuid(conn):
    source_a = f"pytest-{uuid.uuid4()}"
    source_b = f"pytest-{uuid.uuid4()}"
    item_a = content_item_uuid(conn, module="listening", kind="hint_content", source_id=source_a)
    item_b = content_item_uuid(conn, module="listening", kind="hint_content", source_id=source_b)
    assert item_a != item_b

    with pytest.raises(DBAPIError):
        with conn.begin_nested():
            conn.execute(
                text(
                    """
                    INSERT INTO core.hint_states
                        (anonymous_id, module_id, content_item_id, content_item_uuid,
                         hint_key, status)
                    VALUES (:anon, 'listening', :text, :uuid, 'guard_test', 'seen')
                    """
                ),
                {"anon": uuid.uuid4(), "text": source_a, "uuid": item_b},
            )

    # Legacy writers that only know the text column still work.
    inserted = conn.execute(
        text(
            """
            INSERT INTO core.hint_states
                (anonymous_id, module_id, content_item_id, hint_key, status)
            VALUES (:anon, 'listening', :text, 'legacy_test', 'seen')
            RETURNING id
            """
        ),
        {"anon": uuid.uuid4(), "text": f"legacy-{uuid.uuid4()}"},
    ).scalar_one()
    assert inserted is not None


def test_api_write_dual_writes_registry(client, engine):
    source_id = f"pytest-registry-{uuid.uuid4()}"
    anonymous_id = str(uuid.uuid4())
    payload = {
        "anonymous_id": anonymous_id,
        "module_id": "listening",
        "content_item_id": source_id,
        "hint_key": "registry_write",
        "status": "seen",
    }
    response = client.put("/api/v1/hints/state", json=payload)
    assert response.status_code == 200, response.text
    with engine.connect() as connection:
        row = connection.execute(
            text(
                """
                SELECT h.content_item_uuid, ci.module, ci.kind, ci.is_legacy
                FROM core.hint_states h
                JOIN core.content_items ci ON ci.id = h.content_item_uuid
                WHERE h.anonymous_id = :anon AND h.content_item_id = :text
                """
            ),
            {"anon": anonymous_id, "text": source_id},
        ).mappings().one()
    assert row["module"] == "listening"
    assert row["kind"] == "hint_content"
    assert row["is_legacy"] is False


def test_backfill_script_is_dry_run_by_default():
    url = os.environ.get("TEST_DATABASE_URL", "postgresql:///langlab_test")
    url = url.replace("postgresql+psycopg://", "postgresql://", 1)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts/backfill_content_items.py"), "--database-url", url],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    assert '"apply": false' in proc.stdout
    assert '"linked": 0' in proc.stdout
