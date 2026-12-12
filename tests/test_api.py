"""HTTP contract and hardening tests against a real PostgreSQL database."""

from __future__ import annotations

import pytest
from api import main as api_main
from api.security import RateLimiter
from db.seed_media_manifest import expected_media_counts
from fastapi import HTTPException
from sqlalchemy import text

pytestmark = pytest.mark.api


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "langlab_test" or body["database"].startswith("langlab")
    assert body["tables"] == 114
    assert body["views"] == 12
    assert body["schemas"] == 9
    assert body["schema_version"].startswith("002")
    assert "vector" in body["extensions"]
    assert body["latency_ms"] >= 0


def test_health_error_is_sanitized():
    class BrokenConnection:
        def execute(self, *args, **kwargs):
            raise RuntimeError("password=super-secret host=10.0.0.1")

    with pytest.raises(HTTPException) as excinfo:
        api_main.health(conn=BrokenConnection())
    assert excinfo.value.status_code == 503
    assert excinfo.value.detail == "database unavailable"
    assert "secret" not in str(excinfo.value.detail)


def test_request_id_echoed_and_generated(client):
    echoed = client.get("/health", headers={"x-request-id": "abc-123"})
    assert echoed.headers["x-request-id"] == "abc-123"

    generated = client.get("/health", headers={"x-request-id": "bad id with spaces"})
    assert generated.headers["x-request-id"] != "bad id with spaces"
    assert len(generated.headers["x-request-id"]) == 32


def test_security_headers(client):
    response = client.get("/api/v1/videos")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_error_envelope(client):
    missing = client.get("/api/v1/videos/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404
    error = missing.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"] == "video not found"
    assert error["request_id"] == missing.headers["x-request-id"]

    invalid = client.get("/api/v1/segments/not-a-uuid")
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"
    assert invalid.json()["error"]["details"]


def test_payload_too_large(client):
    body = b"{" + b" " * 1_100_000
    response = client.post(
        "/api/v1/practice-sessions",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_rate_limiter_unit():
    limiter = RateLimiter(limit=2, window_seconds=60)
    assert limiter.allow("a")[0] is True
    assert limiter.allow("a")[0] is True
    allowed, retry_after = limiter.allow("a")
    assert allowed is False
    assert retry_after >= 1
    assert limiter.allow("b")[0] is True


def test_videos_and_detail(client):
    response = client.get("/api/v1/videos")
    assert response.status_code == 200
    videos = response.json()
    assert len(videos) == 1
    video = videos[0]
    assert video["platform"] == "bilibili"
    assert video["external_id"] == "BV136HQ6WEY8"
    assert video["segment_count"] == 1
    expected_assets, _ = expected_media_counts()
    assert video["asset_count"] == expected_assets

    detail = client.get(f"/api/v1/videos/{video['id']}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["title"]
    assert len(body["segments"]) == 1
    assert body["selection"]["reason"]
    assert body["discovery"]["query_type"] == "manual_url"
    assert len(body["assets"]) == expected_assets


def test_segment_cues_and_words(client, seed_ids):
    segment = client.get(f"/api/v1/segments/{seed_ids['segment_id']}")
    assert segment.status_code == 200
    body = segment.json()
    assert body["stats"]["utterance_count"] == 66
    assert body["stats"]["word_occurrence_count"] == 701
    assert body["stats"]["speaker_count"] == 2
    assert body["stats"]["pause_count"] == 13
    assert len(body["subtitle_versions"]) == 3

    cues = client.get(f"/api/v1/segments/{seed_ids['segment_id']}/cues", params={"limit": 5})
    assert cues.status_code == 200
    page = cues.json()
    assert page["total"] == 66
    assert len(page["items"]) == 5
    first = page["items"][0]
    assert first["words"]
    assert first["speaker"]
    assert first["start_seconds"] < first["end_seconds"]

    word = client.get(f"/api/v1/words/{first['words'][0]['word']['id']}")
    assert word.status_code == 200
    word_body = word.json()
    assert word_body["occurrence_count"] >= 1
    assert word_body["occurrences"][0]["segment_id"] == seed_ids["segment_id"]


def test_search_and_blank_query(client):
    found = client.get("/api/v1/search", params={"q": "welcome"})
    assert found.status_code == 200
    body = found.json()
    assert body["total"] >= 1
    assert "<mark>" in body["items"][0]["snippet"]

    blank = client.get("/api/v1/search", params={"q": " "})
    assert blank.status_code == 422
    assert blank.json()["error"]["code"] == "validation_error"


def test_stats(client):
    response = client.get("/api/v1/stats")
    assert response.status_code == 200
    body = response.json()
    assert body["tables"] == 114
    assert body["views"] == 12
    assert body["schemas"] == 9
    assert body["schema_version"].startswith("002")
    assert body["videos"] == 1
    assert body["segments"] == 1
    assert body["utterances"] == 66
    assert body["words"] == 275
    assert body["word_occurrences"] == 701
    assert body["speakers"] == 2
    assert body["pauses"] == 13
    expected_assets, _ = expected_media_counts()
    assert body["media_assets"] == expected_assets
    assert body["subtitle_versions"] == 3
    assert body["practice_sessions"] == 0


def test_practice_write_flow(auth_login, client, engine, seed_ids):
    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}
    created = client.post(
        "/api/v1/practice-sessions",
        json={"mode": "dictation", "segment_id": seed_ids["segment_id"], "details": {"test": True}},
        headers=headers,
    )
    assert created.status_code == 201
    session = created.json()
    assert session["status"] == "active"
    session_id = session["id"]

    try:
        event = client.post(
            f"/api/v1/practice-sessions/{session_id}/events",
            json={"seq": 1, "event_type": "word_attempt", "word_id": seed_ids["word_id"], "is_correct": True},
            headers=headers,
        )
        assert event.status_code == 201
        assert event.json()["seq"] == 1

        duplicate = client.post(
            f"/api/v1/practice-sessions/{session_id}/events",
            json={"seq": 1, "event_type": "word_attempt", "word_id": seed_ids["word_id"]},
            headers=headers,
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "conflict"

        two_targets = client.post(
            f"/api/v1/practice-sessions/{session_id}/events",
            json={
                "seq": 2,
                "event_type": "word_attempt",
                "word_id": seed_ids["word_id"],
                "word_occurrence_id": seed_ids["occurrence_id"],
            },
            headers=headers,
        )
        assert two_targets.status_code == 422

        missing = client.post(
            "/api/v1/practice-sessions/00000000-0000-0000-0000-000000000000/events",
            json={"seq": 1, "event_type": "hint"},
            headers=headers,
        )
        assert missing.status_code == 404
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM practice_sessions WHERE id = :sid"),
                {"sid": session_id},
            )
    assert client.get("/api/v1/stats").json()["practice_sessions"] == 0


def test_openapi_contract(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    document = response.json()
    assert document["openapi"].startswith("3.1")
    assert len(document["paths"]) == 128
    assert "/api/v1/segments/{segment_id}/cues" in document["paths"]
    assert "/api/v1/listening/segments/{segment_id}/player" in document["paths"]
    assert "HealthOut" in document["components"]["schemas"]
