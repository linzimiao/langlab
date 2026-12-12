"""Listening MVP API: player payload, anchors, sessions, telemetry, corrections."""

from __future__ import annotations

import uuid

import pytest
from db.seed_media_manifest import asset_present
from sqlalchemy import text

pytestmark = pytest.mark.api


def _session_payload(segment_id: str, anonymous_id: str, preview_mode: str = "skipped") -> dict:
    return {
        "segment_id": segment_id,
        "anonymous_id": anonymous_id,
        "preview_mode": preview_mode,
        "client": {"ua": "pytest", "viewport": "1280x720"},
    }


def _event(event_type: str, **extra) -> dict:
    payload = {"client_event_id": f"test-{uuid.uuid4()}", "event_type": event_type}
    payload.update(extra)
    return payload


def _delete_sessions(engine, *session_ids: str) -> None:
    """Test-only cleanup: events are append-only, so suspend the guards briefly."""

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


def test_listening_capabilities(client):
    response = client.get("/api/v1/listening/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["domain"] == "listening"
    assert body["status"] == "mvp"
    assert "core.alignment_units" in body["tables"]
    assert any("0.25x" in feature for feature in body["features"])


def test_segment_list_and_player_payload(client, seed_ids):
    segments = client.get("/api/v1/listening/segments")
    assert segments.status_code == 200
    assert len(segments.json()) == 1
    item = segments.json()[0]
    assert item["id"] == seed_ids["segment_id"]
    assert item["alignment_ready"] is True
    assert item["preview_ready"] is True
    assert item["sentence_count"] == 66

    response = client.get(f"/api/v1/listening/segments/{seed_ids['segment_id']}/player")
    assert response.status_code == 200
    body = response.json()
    assert body["levels"] == {"word": 701, "chunk": 220, "sentence": 66, "phenomenon": 102}
    assert len(body["cues"]) == 66
    assert body["playback"]["speeds"] == [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 3.0, 4.0]
    assert body["playback"]["speed_step"] == 0.25
    if asset_present("wav"):
        assert body["media"]["audio_url"].startswith("/media/demo/seg01/")
        assert body["media"]["video_url"].endswith("/proto_media.mp4")
        assert body["media"]["license_status"] == "unknown_public"
    else:
        assert body["media"] is not None
        assert body["media"]["audio_url"] is None
        assert body["media"]["video_url"] is None
    assert body["preview"]["quiz"]

    first = body["cues"][0]
    assert first["words"], "word anchors drive per-word seek"
    assert first["phenomena"], "phenomenon anchors are attached to their sentence"
    assert any(cue["spoken_text"] != cue["text"] for cue in body["cues"]), "dual subtitles need a reduction"

    sentence_units = [unit for unit in body["units"] if unit["level"] == "sentence"]
    assert len(sentence_units) == 66
    assert any(unit["level"] == "phenomenon" and unit["phenomenon_kind"] for unit in body["units"])


def test_preview_and_alignment_pages(client, seed_ids):
    preview = client.get(f"/api/v1/listening/segments/{seed_ids['segment_id']}/preview")
    assert preview.status_code == 200
    body = preview.json()
    assert body["status"] == "published"
    assert len(body["structure"]) >= 4
    assert len(body["key_points"]) >= 3
    assert len(body["quiz"]) >= 2
    assert body["mind_map"]["root"]
    assert body["glossary"]

    for level, expected in {"word": 701, "chunk": 220, "sentence": 66, "phenomenon": 102}.items():
        page = client.get(
            f"/api/v1/listening/segments/{seed_ids['segment_id']}/alignments",
            params={"level": level, "limit": 1},
        )
        # list_alignments ignores pagination params; it returns the full level.
        assert page.status_code == 200
        assert page.json()["level"] == level
        assert page.json()["total"] == expected


def test_anonymous_session_telemetry_roundtrip(client, seed_ids, engine):
    anon = str(uuid.uuid4())
    created = client.post("/api/v1/listening/sessions", json=_session_payload(seed_ids["segment_id"], anon))
    assert created.status_code == 201
    session = created.json()
    assert session["user_id"] is None
    assert session["anonymous_id"] == anon
    session_id = session["id"]

    try:
        phenomenon = client.get(
            f"/api/v1/listening/segments/{seed_ids['segment_id']}/alignments",
            params={"level": "phenomenon"},
        ).json()["items"][0]
        events = {
            "anonymous_id": anon,
            "events": [
                _event("preview_skip", reason_code="know_topic", payload={"reason": "topic known", "dwell_ms": 4200}),
                _event("preview_section", payload={"section": "structure"}),
                _event("play", position_ms=1000, playback_rate=1.25),
                _event(
                    "loop_start",
                    alignment_unit_id=phenomenon["id"],
                    level="phenomenon",
                    start_ms=int(phenomenon["start"] * 1000),
                    end_ms=int(phenomenon["end"] * 1000),
                    loop_count=1,
                ),
                _event("subtitle_mode", subtitle_mode="dual"),
                _event("level_mode", level_mode="phenomenon"),
                _event("unit_click", alignment_unit_id=phenomenon["id"], level="phenomenon", position_ms=500),
                _event("feedback", payload={"helpful": True}),
                _event("session_end", payload={"seconds_listened": 95, "loops": 1}),
            ],
        }
        ingested = client.post(f"/api/v1/listening/sessions/{session_id}/events", json=events)
        assert ingested.status_code == 201, ingested.text
        assert ingested.json()["accepted"] == 9

        duplicate = client.post(f"/api/v1/listening/sessions/{session_id}/events", json=events)
        assert duplicate.status_code == 201
        assert duplicate.json()["accepted"] == 0
        assert duplicate.json()["duplicates"] == 9

        summary = client.get(f"/api/v1/listening/sessions/{session_id}", params={"anonymous_id": anon})
        assert summary.status_code == 200
        body = summary.json()
        assert body["status"] == "completed"
        assert body["event_count"] == 9
        assert body["loop_count"] == 1
        assert body["distinct_units"] == 1
        assert body["preview_skipped"] is True
        assert body["skip_reason"] == "topic known"
        assert body["summary"]["seconds_listened"] == 95

        wrong = client.get(f"/api/v1/listening/sessions/{session_id}", params={"anonymous_id": str(uuid.uuid4())})
        assert wrong.status_code == 404
    finally:
        _delete_sessions(engine, session_id)


def test_session_validation_and_anonymous_requirement(client, seed_ids, engine):
    missing_anon = client.post(
        "/api/v1/listening/sessions", json={"segment_id": seed_ids["segment_id"], "preview_mode": "none"}
    )
    assert missing_anon.status_code == 422

    anon = str(uuid.uuid4())
    created = client.post(
        "/api/v1/listening/sessions", json=_session_payload(seed_ids["segment_id"], anon, preview_mode="none")
    )
    assert created.status_code == 201
    session_id = created.json()["id"]

    try:
        unknown_unit = client.post(
            f"/api/v1/listening/sessions/{session_id}/events",
            json={"anonymous_id": anon, "events": [_event("unit_click", alignment_unit_id=str(uuid.uuid4()))]},
        )
        assert unknown_unit.status_code == 422

        bad_rate = client.post(
            f"/api/v1/listening/sessions/{session_id}/events",
            json={"anonymous_id": anon, "events": [_event("rate_change", playback_rate=5.0)]},
        )
        assert bad_rate.status_code == 422

        bad_range = client.post(
            f"/api/v1/listening/sessions/{session_id}/events",
            json={
                "anonymous_id": anon,
                "events": [_event("loop_start", start_ms=5000, end_ms=4000)],
            },
        )
        assert bad_range.status_code == 422

        ended = client.patch(
            f"/api/v1/listening/sessions/{session_id}",
            params={"anonymous_id": anon},
            json={},
        )
        assert ended.status_code == 200
        assert ended.json()["status"] == "completed"
    finally:
        _delete_sessions(engine, session_id)


def test_authenticated_session_uses_practice_session(client, seed_ids, auth_login):
    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}
    payload = _session_payload(seed_ids["segment_id"], str(uuid.uuid4()), preview_mode="full")
    payload.pop("anonymous_id")

    forbidden = client.post("/api/v1/listening/sessions", json=payload)
    assert forbidden.status_code == 403

    created = client.post("/api/v1/listening/sessions", json=payload, headers=headers)
    assert created.status_code == 201
    body = created.json()
    assert body["user_id"] == login["user_id"]
    assert body["practice_session_id"] is not None

    summary = client.get(f"/api/v1/listening/sessions/{body['id']}")
    assert summary.status_code == 200


def test_alignment_patch_requires_editor_role(client, seed_ids, auth_login, engine):
    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}
    unit_id = str(uuid.uuid4())
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO core.alignment_units
                    (id, segment_id, utterance_id, level, ordinal, start_ms, end_ms,
                     text, spoken_text, phenomenon_kind, source)
                VALUES (:id, :sid, :uid, 'phenomenon', 999, 0, 100,
                        'test unit', 'test unit', 'other', 'rule')
                """
            ),
            {"id": unit_id, "sid": seed_ids["segment_id"], "uid": seed_ids["utterance_id"]},
        )

    try:
        from api.main import app
        from fastapi.testclient import TestClient

        with TestClient(app) as anonymous_client:
            anonymous = anonymous_client.patch(f"/api/v1/listening/alignments/{unit_id}", json={"text": "nope"})
        assert anonymous.status_code == 401

        member = client.patch(
            f"/api/v1/listening/alignments/{unit_id}",
            json={"text": "nope"},
            headers=headers,
        )
        assert member.status_code == 403

        with engine.begin() as connection:
            connection.execute(
                text("UPDATE users SET role = 'editor' WHERE id = :uid"),
                {"uid": login["user_id"]},
            )
        edited = client.patch(
            f"/api/v1/listening/alignments/{unit_id}",
            json={"text": "linked /t/", "spoken_text": "linked", "is_verified": True},
            headers=headers,
        )
        assert edited.status_code == 200
        body = edited.json()
        assert body["text"] == "linked /t/"
        assert body["source"] == "human"
        assert body["confidence"] == 1.0
        assert body["is_verified"] is True
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM core.alignment_units WHERE id = :id"), {"id": unit_id})
