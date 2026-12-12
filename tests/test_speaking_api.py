"""Speaking MVP API: practice payloads, attempts, feedback, history, events and audio."""

from __future__ import annotations

import uuid
from dataclasses import replace
from pathlib import Path

import pytest
from api.domains.speaking import features
from db.seed_media_manifest import asset_present
from sqlalchemy import text

pytestmark = [
    pytest.mark.api,
    pytest.mark.skipif(
        not asset_present("wav"),
        reason=(
            "external media-lab wav asset absent; db/seed_seg01.py skipped the audio "
            "asset, so speaking practice endpoints have no seeded target audio"
        ),
    ),
]

ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "web/public/media/demo/seg01/seg01_16k_mono.wav"


@pytest.fixture()
def sessions(engine):
    created: list[str] = []
    yield created
    with engine.begin() as connection:
        for session_id in created:
            connection.execute(
                text("DELETE FROM speaking.attempts WHERE session_id = :sid"),
                {"sid": session_id},
            )


def _practice(client, segment_id: str, direction: str = "forward", level: str = "sentence") -> dict:
    response = client.get(
        f"/api/v1/speaking/segments/{segment_id}/practice",
        params={"direction": direction, "level": level},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _reference_features(practice: dict) -> features.VoiceFeatures:
    target = practice["target"]
    return features.extract_features_from_wav(WAV, target["start_ms"], target["end_ms"])


def _payload(
    practice: dict,
    voice: features.VoiceFeatures,
    *,
    session_id: str,
    anonymous_id: str | None,
    direction: str = "forward",
    playback_rate: float = 1.0,
    retention: str = "ephemeral",
    experiment_id: str | None = None,
    variant: str | None = None,
) -> dict:
    payload = {
        "session_id": session_id,
        "client_attempt_id": f"attempt-{uuid.uuid4()}",
        "target_unit_id": practice["target"]["unit_id"],
        "direction": direction,
        "playback_rate": playback_rate,
        "duration_ms": voice.duration_ms,
        "rubric_version": "speech-1.0",
        "retention": retention,
        "features": voice.to_dict(),
    }
    if anonymous_id is not None:
        payload["anonymous_id"] = anonymous_id
    if experiment_id is not None:
        payload["experiment_id"] = experiment_id
    if variant is not None:
        payload["variant"] = variant
    return payload


def _create(
    client,
    sessions: list[str],
    practice: dict,
    voice: features.VoiceFeatures,
    *,
    session_id: str | None = None,
    anonymous_id: str | None = None,
    **kwargs,
):
    session_id = session_id or str(uuid.uuid4())
    anonymous_id = anonymous_id or str(uuid.uuid4())
    if session_id not in sessions:
        sessions.append(session_id)
    payload = _payload(
        practice,
        voice,
        session_id=session_id,
        anonymous_id=anonymous_id,
        **kwargs,
    )
    response = client.post("/api/v1/speaking/attempts", json=payload)
    return response, payload


def test_capabilities_and_practice_payload(client, seed_ids):
    capabilities = client.get("/api/v1/speaking/capabilities")
    assert capabilities.status_code == 200
    body = capabilities.json()
    assert body["status"] == "mvp"
    assert body["maturity"] == "scoring-baseline"
    assert "speaking.attempts" in body["tables"]

    practice = _practice(client, seed_ids["segment_id"])
    assert practice["feature_version"] == "feat-1.0"
    assert practice["model_version"] == "local-baseline-1.0"
    assert practice["scoring_available"] is True
    assert practice["reverse_experimental"] is True
    assert practice["verification_warning"]
    assert practice["target"]["verification"] == "auto_demo"
    assert practice["words"][0]["text"]
    assert practice["reference"]["frames"]
    assert practice["reference"]["summary"]["voiced_ratio"] > 0
    assert {item["id"] for item in practice["rubric"]["dimensions"]} == {
        "segmental",
        "prosody",
        "fluency",
        "completeness",
    }

    reverse = _practice(client, seed_ids["segment_id"], direction="reverse")
    assert reverse["direction"] == "reverse"
    assert reverse["playback"]["max"] == 1.0
    assert reverse["reference"]["frames"]


def test_attempt_scoring_versions_events_and_history(client, engine, seed_ids, sessions):
    practice = _practice(client, seed_ids["segment_id"])
    reference = _reference_features(practice)
    session_id = str(uuid.uuid4())
    anonymous_id = str(uuid.uuid4())
    response, payload = _create(
        client,
        sessions,
        practice,
        reference,
        session_id=session_id,
        anonymous_id=anonymous_id,
        experiment_id="exp-speaking-shadow",
        variant="forward",
    )
    assert response.status_code == 201, response.text
    attempt = response.json()
    assert attempt["overall"] >= 95.0
    assert attempt["confidence"] > 0.7
    assert attempt["low_confidence"] is False
    assert attempt["model_version"] == "local-baseline-1.0"
    assert attempt["rubric_version"] == "speech-1.0"
    assert attempt["feedback_version"] == "feedback-1.0"
    assert len(attempt["scores"]) == 4
    assert sum(item["weight"] for item in attempt["scores"]) == pytest.approx(1.0)
    assert attempt["word_heatmap"]
    assert len(attempt["compare"]["points"]) == 120
    assert attempt["attempts_in_session"] == 1
    assert attempt["feedback_due"] is True

    duplicated = client.post("/api/v1/speaking/attempts", json=payload)
    assert duplicated.status_code == 201
    assert duplicated.json()["duplicate"] is True
    assert duplicated.json()["id"] == attempt["id"]

    fetched = client.get(
        f"/api/v1/speaking/attempts/{attempt['id']}",
        params={"anonymous_id": anonymous_id},
    )
    assert fetched.status_code == 200
    assert fetched.json()["id"] == attempt["id"]

    history = client.get(
        "/api/v1/speaking/attempts",
        params={
            "target_unit_id": practice["target"]["unit_id"],
            "session_id": session_id,
            "anonymous_id": anonymous_id,
        },
    )
    assert history.status_code == 200
    assert history.json()["count"] == 1
    assert history.json()["items"][0]["overall"] >= 95.0

    with engine.connect() as connection:
        row = connection.execute(
            text(
                """
                SELECT schema_version, module_id, experiment_id, variant,
                       content_item_id, annotation_id, model_version, event_type
                FROM core.activity_events
                WHERE module_id = 'speaking' AND session_id = :sid
                  AND event_type = 'speaking_attempt_scored'
                """
            ),
            {"sid": session_id},
        ).one()
        event_count = connection.execute(
            text(
                "SELECT count(*) FROM core.activity_events "
                "WHERE module_id = 'speaking' AND session_id = :sid"
            ),
            {"sid": session_id},
        ).scalar_one()
    assert tuple(row) == (
        "1.0",
        "speaking",
        "exp-speaking-shadow",
        "forward",
        practice["target"]["unit_id"],
        row.annotation_id,
        "local-baseline-1.0",
        "speaking_attempt_scored",
    )
    assert event_count == 1


def test_reverse_attempt_and_low_confidence(client, seed_ids, sessions):
    practice = _practice(client, seed_ids["segment_id"], direction="reverse")
    reference = _reference_features(practice)
    response, _ = _create(
        client,
        sessions,
        practice,
        features.reverse_features(reference),
        direction="reverse",
    )
    assert response.status_code == 201, response.text
    reverse = response.json()
    assert reverse["direction"] == "reverse"
    assert reverse["overall"] >= 92.0

    silent = features.VoiceFeatures(
        sample_rate=features.SAMPLE_RATE,
        duration_ms=900,
        frame_hop_ms=features.HOP_MS,
        rms=(0.0,) * 90,
        f0=(0.0,) * 90,
        bands=tuple((0.0,) * 16 for _ in range(90)),
    )
    low_response, _ = _create(client, sessions, practice, silent)
    assert low_response.status_code == 201, low_response.text
    low = low_response.json()
    assert low["low_confidence"] is True
    assert low["confidence"] <= 0.3
    assert low["overall"] < 40.0
    assert low["feedback"] == []
    assert "样本太短" in low["feedback_hold_message"]


def test_feedback_cadence_self_assessment_and_actions(client, seed_ids, sessions):
    practice = _practice(client, seed_ids["segment_id"])
    reference = _reference_features(practice)
    damaged = replace(
        reference,
        f0=tuple(0.0 if index % 2 else value for index, value in enumerate(reference.f0)),
    )
    session_id = str(uuid.uuid4())
    anonymous_id = str(uuid.uuid4())
    attempts = []
    for _ in range(5):
        response, _ = _create(
            client,
            sessions,
            practice,
            damaged,
            session_id=session_id,
            anonymous_id=anonymous_id,
        )
        assert response.status_code == 201, response.text
        attempts.append(response.json())

    assert [item["feedback_due"] for item in attempts] == [True, False, False, False, True]
    assert attempts[0]["feedback"]
    assert attempts[1]["feedback"] == []
    assert attempts[1]["next_feedback_in"] == 3
    assert attempts[4]["feedback"]
    assert attempts[4]["attempts_in_session"] == 5

    feedback = attempts[0]["feedback"][0]
    assert feedback["status"] == "active"
    assert feedback["suggestion"]

    action_payload = {
        "client_action_id": f"action-{uuid.uuid4()}",
        "action": "self_rate",
        "self_rating": 2,
        "feedback_id": feedback["id"],
    }
    action = client.post(
        f"/api/v1/speaking/attempts/{attempts[0]['id']}/actions",
        params={"anonymous_id": anonymous_id},
        json=action_payload,
    )
    assert action.status_code == 201, action.text
    assert action.json()["self_rating"] == 2

    duplicate = client.post(
        f"/api/v1/speaking/attempts/{attempts[0]['id']}/actions",
        params={"anonymous_id": anonymous_id},
        json=action_payload,
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["duplicate"] is True
    assert duplicate.json()["id"] == action.json()["id"]

    invalid = client.post(
        f"/api/v1/speaking/attempts/{attempts[0]['id']}/actions",
        params={"anonymous_id": anonymous_id},
        json={"client_action_id": f"action-{uuid.uuid4()}", "action": "self_rate"},
    )
    assert invalid.status_code == 422

    accept = client.post(
        f"/api/v1/speaking/attempts/{attempts[0]['id']}/actions",
        params={"anonymous_id": anonymous_id},
        json={
            "client_action_id": f"action-{uuid.uuid4()}",
            "action": "accept",
            "feedback_id": feedback["id"],
            "new_attempt_id": attempts[1]["id"],
        },
    )
    assert accept.status_code == 201, accept.text
    refreshed = client.get(
        f"/api/v1/speaking/attempts/{attempts[0]['id']}",
        params={"anonymous_id": anonymous_id},
    )
    assert refreshed.json()["feedback"][0]["status"] == "accepted"


def test_ownership_and_anonymous_requirement(client, auth_login, seed_ids, sessions):
    practice = _practice(client, seed_ids["segment_id"])
    reference = _reference_features(practice)
    owner = str(uuid.uuid4())
    response, payload = _create(
        client,
        sessions,
        practice,
        reference,
        anonymous_id=owner,
    )
    assert response.status_code == 201

    stranger = client.get(
        f"/api/v1/speaking/attempts/{response.json()['id']}",
        params={"anonymous_id": str(uuid.uuid4())},
    )
    assert stranger.status_code == 404

    missing = client.post(
        "/api/v1/speaking/attempts",
        json=_payload(
            practice,
            reference,
            session_id=str(uuid.uuid4()),
            anonymous_id=None,
        ),
    )
    assert missing.status_code == 422

    auth = auth_login()
    authenticated_payload = _payload(
        practice,
        reference,
        session_id=str(uuid.uuid4()),
        anonymous_id=None,
    )
    sessions.append(authenticated_payload["session_id"])
    created = auth["client"].post(
        "/api/v1/speaking/attempts",
        json=authenticated_payload,
        headers={"x-csrf-token": auth["csrf"]},
    )
    assert created.status_code == 201, created.text
    assert created.json()["attempts_in_session"] == 1
    client.cookies.clear()
    anon_view = client.get(
        f"/api/v1/speaking/attempts/{created.json()['id']}",
        params={"anonymous_id": str(uuid.uuid4())},
    )
    assert anon_view.status_code == 404


def test_speaking_events_are_idempotent(client, engine):
    session_id = str(uuid.uuid4())
    anonymous_id = str(uuid.uuid4())
    payload = {
        "session_id": session_id,
        "anonymous_id": anonymous_id,
        "events": [
            {
                "client_event_id": f"event-{uuid.uuid4()}",
                "event_type": "speaking_practice_open",
                "experiment_id": "exp-speaking-shadow",
                "variant": "reverse",
                "content_item_id": "speaking:seg01:s1",
                "annotation_id": "sp-1",
                "model_version": "local-baseline-1.0",
                "payload": {"mode": "reverse"},
            }
        ],
    }
    first = client.post("/api/v1/speaking/events", json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["accepted"] == 1
    second = client.post("/api/v1/speaking/events", json=payload)
    assert second.status_code == 201
    assert second.json()["accepted"] == 0
    assert second.json()["duplicates"] == 1

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT schema_version, experiment_id, variant, content_item_id, "
                "annotation_id, model_version FROM core.activity_events "
                "WHERE module_id = 'speaking' AND session_id = :sid"
            ),
            {"sid": session_id},
        ).one()
    assert tuple(row) == (
        "1.0",
        "exp-speaking-shadow",
        "reverse",
        "speaking:seg01:s1",
        "sp-1",
        "local-baseline-1.0",
    )


def test_audio_upload_requires_explicit_retention(client, engine, monkeypatch, tmp_path, seed_ids, sessions):
    practice = _practice(client, seed_ids["segment_id"])
    reference = _reference_features(practice)
    monkeypatch.setenv("SPEAKING_AUDIO_DIR", str(tmp_path))

    saved, saved_payload = _create(client, sessions, practice, reference, retention="saved")
    assert saved.status_code == 201
    attempt_id = saved.json()["id"]
    owner = saved_payload["anonymous_id"]

    history = client.get(
        "/api/v1/speaking/attempts",
        params={
            "target_unit_id": practice["target"]["unit_id"],
            "session_id": saved_payload["session_id"],
            "anonymous_id": owner,
        },
    )
    assert history.status_code == 200
    assert history.json()["count"] == 1

    wrong_type = client.post(
        f"/api/v1/speaking/attempts/{attempt_id}/audio",
        params={"anonymous_id": owner},
        content=b"not audio",
        headers={"content-type": "text/plain"},
    )
    assert wrong_type.status_code == 415

    uploaded = client.post(
        f"/api/v1/speaking/attempts/{attempt_id}/audio",
        params={"anonymous_id": owner},
        content=b"RIFF0000WAVEdata",
        headers={"content-type": "audio/wav"},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["bytes"] == 16
    assert list(tmp_path.rglob("*.wav"))

    refreshed = client.get(
        f"/api/v1/speaking/attempts/{attempt_id}",
        params={"anonymous_id": owner},
    )
    assert refreshed.json()["audio_saved"] is True
    assert refreshed.json()["retention"] == "saved"

    ephemeral, ephemeral_payload = _create(client, sessions, practice, reference)
    assert ephemeral.status_code == 201
    rejected = client.post(
        f"/api/v1/speaking/attempts/{ephemeral.json()['id']}/audio",
        params={"anonymous_id": ephemeral_payload["anonymous_id"]},
        content=b"RIFF0000WAVEdata",
        headers={"content-type": "audio/wav"},
    )
    assert rejected.status_code == 409
