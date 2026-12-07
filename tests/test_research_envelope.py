"""2B research envelope: listening events dual-write into core.activity_events."""

from __future__ import annotations

import uuid

import pytest
from api.platform.research_envelope import reconcile_listening
from sqlalchemy import text

pytestmark = pytest.mark.api


def _cleanup_sessions(engine, *session_ids: str) -> None:
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE listening.events DISABLE TRIGGER USER"))
        connection.execute(text("ALTER TABLE core.activity_events DISABLE TRIGGER USER"))
        try:
            connection.execute(
                text(
                    "DELETE FROM core.activity_events "
                    "WHERE module_id = 'listening' AND session_id::text = ANY(:ids)"
                ),
                {"ids": list(session_ids)},
            )
            connection.execute(
                text("DELETE FROM listening.sessions WHERE id::text = ANY(:ids)"),
                {"ids": list(session_ids)},
            )
        finally:
            connection.execute(text("ALTER TABLE listening.events ENABLE TRIGGER USER"))
            connection.execute(text("ALTER TABLE core.activity_events ENABLE TRIGGER USER"))


def _create_session(client, seed_ids, anonymous_id: str) -> dict:
    response = client.post(
        "/api/v1/listening/sessions",
        json={
            "segment_id": seed_ids["segment_id"],
            "anonymous_id": anonymous_id,
            "preview_mode": "skipped",
            "client": {"ua": "pytest-envelope"},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_listening_events_are_mirrored_with_unified_fields(client, engine, conn, seed_ids):
    anonymous_id = str(uuid.uuid4())
    session = _create_session(client, seed_ids, anonymous_id)
    session_id = session["id"]
    try:
        version_id = conn.execute(
            text(
                """
                SELECT id FROM core.alignment_versions
                WHERE segment_id = :sid
                ORDER BY created_at DESC, version DESC
                LIMIT 1
                """
            ),
            {"sid": seed_ids["segment_id"]},
        ).scalar_one()
        unit_id = conn.execute(
            text(
                """
                SELECT id FROM core.alignment_units
                WHERE segment_id = :sid AND alignment_version_id = :version
                  AND level = 'word'
                ORDER BY ordinal
                LIMIT 1
                """
            ),
            {"sid": seed_ids["segment_id"], "version": version_id},
        ).scalar_one()
        session_research_id = conn.execute(
            text("SELECT research_id FROM listening.sessions WHERE id = :sid"),
            {"sid": session_id},
        ).scalar_one()

        events = [
            {
                "client_event_id": f"env-{uuid.uuid4()}",
                "event_type": "session_start",
                "payload": {"entry": "direct"},
            },
            {
                "client_event_id": f"env-{uuid.uuid4()}",
                "event_type": "play",
                "position_ms": 1500,
                "playback_rate": 1.0,
                "payload": {"source": "test"},
            },
            {
                "client_event_id": f"env-{uuid.uuid4()}",
                "event_type": "unit_click",
                "alignment_unit_id": str(unit_id),
                "level": "word",
                "position_ms": 1600,
            },
            {
                "client_event_id": f"env-{uuid.uuid4()}",
                "event_type": "session_end",
                "payload": {"completed": True},
            },
        ]
        response = client.post(
            f"/api/v1/listening/sessions/{session_id}/events",
            json={"anonymous_id": anonymous_id, "events": events},
        )
        assert response.status_code == 201, response.text
        assert response.json()["accepted"] == 4

        listening_rows = conn.execute(
            text(
                """
                SELECT client_event_id, event_type, content_version_id, envelope_version
                FROM listening.events
                WHERE session_id = :sid
                ORDER BY seq
                """
            ),
            {"sid": session_id},
        ).mappings().all()
        assert len(listening_rows) == 4
        assert all(row["envelope_version"] == 1 for row in listening_rows)
        assert all(row["content_version_id"] == version_id for row in listening_rows)

        core_rows = conn.execute(
            text(
                """
                SELECT ae.*, ci.module, ci.kind, ci.source_id
                FROM core.activity_events ae
                JOIN core.content_items ci ON ci.id = ae.content_item_uuid
                WHERE ae.module_id = 'listening' AND ae.session_id = :sid
                ORDER BY ae.created_at
                """
            ),
            {"sid": session_id},
        ).mappings().all()
        assert len(core_rows) == 4
        by_type = {row["event_type"]: row for row in core_rows}
        assert set(by_type) == {event["event_type"] for event in events}
        play = by_type["play"]
        assert play["schema_version"] == "1.0"
        assert play["module_id"] == "listening"
        assert play["content_item_id"] == seed_ids["segment_id"]
        assert play["content_version_id"] == version_id
        assert play["annotation_id"] is None
        assert play["research_id"] == session_research_id
        assert play["payload"]["source"] == "test"
        assert play["payload"]["listening"]["position_ms"] == 1500
        assert play["payload"]["listening"]["playback_rate"] == 1.0

        click = by_type["unit_click"]
        assert click["annotation_id"] == str(unit_id)
        assert click["payload"]["listening"]["level"] == "word"

        assert all(row["module"] == "listening" for row in core_rows)
        assert all(row["kind"] == "segment" for row in core_rows)
        assert all(row["source_id"] == seed_ids["segment_id"] for row in core_rows)

        report = reconcile_listening(conn)
        assert report["ok"] is True
        assert report["diff"] == 0
        historical = conn.execute(
            text("SELECT count(*) FROM listening.events WHERE envelope_version IS NULL")
        ).scalar_one()
        assert report["new_listening_events"] == 4
        assert report["mirrored_listening_events"] == 4
        assert report["historical_unmirrored_events"] == historical
    finally:
        _cleanup_sessions(engine, session_id)


def test_mirror_failure_keeps_primary_event(client, engine, conn, monkeypatch, seed_ids):
    import api.platform.research_envelope as envelope

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated registry outage")

    monkeypatch.setattr(envelope, "content_item_uuid", _boom)
    anonymous_id = str(uuid.uuid4())
    session = _create_session(client, seed_ids, anonymous_id)
    session_id = session["id"]
    try:
        client_event_id = f"env-{uuid.uuid4()}"
        response = client.post(
            f"/api/v1/listening/sessions/{session_id}/events",
            json={
                "anonymous_id": anonymous_id,
                "events": [
                    {
                        "client_event_id": client_event_id,
                        "event_type": "play",
                        "position_ms": 250,
                    }
                ],
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["accepted"] == 1

        primary = conn.execute(
            text(
                """
                SELECT envelope_version FROM listening.events
                WHERE session_id = :sid AND client_event_id = :cid
                """
            ),
            {"sid": session_id, "cid": client_event_id},
        ).mappings().one()
        assert primary["envelope_version"] == 1
        core_count = conn.execute(
            text(
                """
                SELECT count(*) FROM core.activity_events
                WHERE module_id = 'listening' AND session_id = :sid
                """
            ),
            {"sid": session_id},
        ).scalar_one()
        assert core_count == 0

        report = reconcile_listening(conn)
        assert report["ok"] is False
        assert report["missing"]["count"] == 1
        assert report["mismatched"]["count"] == 0
        assert report["core_only"]["count"] == 0
        assert report["missing"]["samples"][0]["client_event_id"] == client_event_id
    finally:
        _cleanup_sessions(engine, session_id)


def test_duplicate_batch_does_not_duplicate_envelope(client, engine, conn, seed_ids):
    anonymous_id = str(uuid.uuid4())
    session = _create_session(client, seed_ids, anonymous_id)
    session_id = session["id"]
    try:
        events = [
            {
                "client_event_id": f"env-{uuid.uuid4()}",
                "event_type": "play",
                "position_ms": 100,
            },
            {
                "client_event_id": f"env-{uuid.uuid4()}",
                "event_type": "pause",
                "position_ms": 200,
            },
        ]
        first = client.post(
            f"/api/v1/listening/sessions/{session_id}/events",
            json={"anonymous_id": anonymous_id, "events": events},
        )
        assert first.status_code == 201, first.text
        assert first.json()["accepted"] == 2
        second = client.post(
            f"/api/v1/listening/sessions/{session_id}/events",
            json={"anonymous_id": anonymous_id, "events": events},
        )
        assert second.status_code == 201, second.text
        assert second.json()["accepted"] == 0
        assert second.json()["duplicates"] == 2

        core_count = conn.execute(
            text(
                """
                SELECT count(*) FROM core.activity_events
                WHERE module_id = 'listening' AND session_id = :sid
                """
            ),
            {"sid": session_id},
        ).scalar_one()
        assert core_count == 2
        report = reconcile_listening(conn)
        assert report["ok"] is True
        assert report["new_listening_events"] == 2
    finally:
        _cleanup_sessions(engine, session_id)
