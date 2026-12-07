"""Phase 2B contextual hints: durable seen/dismissed/acted state and cooldown."""

from __future__ import annotations

import uuid

from api.main import app
from fastapi.testclient import TestClient


def _anon() -> str:
    return str(uuid.uuid4())


def _params(anonymous_id: str, module_id: str = "listening") -> dict[str, str]:
    return {
        "module_id": module_id,
        "content_item_id": "segment-01",
        "anonymous_id": anonymous_id,
    }


def test_hint_state_is_empty_until_recorded(client):
    response = client.get("/api/v1/hints/state", params=_params(_anon()))
    assert response.status_code == 200, response.text
    assert response.json() == {"items": []}


def test_hint_seen_increments_count_and_sets_cooldown(client):
    anonymous_id = _anon()
    payload = {
        "anonymous_id": anonymous_id,
        "module_id": "listening",
        "content_item_id": "segment-01",
        "hint_key": "first_visit",
        "status": "seen",
        "cooldown_seconds": 600,
    }
    first = client.put("/api/v1/hints/state", json=payload)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["status"] == "seen"
    assert body["seen_count"] == 1
    assert body["last_shown_at"] is not None
    assert body["cooldown_until"] is not None

    second = client.put("/api/v1/hints/state", json=payload)
    assert second.status_code == 200, second.text
    assert second.json()["seen_count"] == 2

    fetched = client.get("/api/v1/hints/state", params=_params(anonymous_id))
    assert fetched.status_code == 200
    items = fetched.json()["items"]
    assert len(items) == 1
    assert items[0]["hint_key"] == "first_visit"
    assert items[0]["seen_count"] == 2


def test_hint_dismissal_is_permanent_and_scoped(client):
    anonymous_id = _anon()
    base = {
        "anonymous_id": anonymous_id,
        "module_id": "listening",
        "content_item_id": "segment-01",
        "hint_key": "stalled_90s",
    }
    assert client.put("/api/v1/hints/state", json={**base, "status": "seen"}).status_code == 200
    dismissed = client.put(
        "/api/v1/hints/state",
        json={**base, "status": "dismissed"},
    )
    assert dismissed.status_code == 200, dismissed.text
    assert dismissed.json()["status"] == "dismissed"
    assert dismissed.json()["cooldown_until"] is None

    other_content = client.get(
        "/api/v1/hints/state",
        params={
            "module_id": "listening",
            "content_item_id": "segment-02",
            "anonymous_id": anonymous_id,
        },
    )
    assert other_content.json()["items"] == []

    other_module = client.get(
        "/api/v1/hints/state",
        params=_params(anonymous_id, "reading"),
    )
    assert other_module.json()["items"] == []


def test_hint_state_validates_owner_key_and_status(client):
    missing_owner = client.get(
        "/api/v1/hints/state",
        params={"module_id": "listening", "content_item_id": "segment-01"},
    )
    assert missing_owner.status_code == 400

    bad_key = client.put(
        "/api/v1/hints/state",
        json={
            "anonymous_id": _anon(),
            "module_id": "listening",
            "content_item_id": "segment-01",
            "hint_key": "Bad Key!",
            "status": "seen",
        },
    )
    assert bad_key.status_code == 422

    bad_status = client.put(
        "/api/v1/hints/state",
        json={
            "anonymous_id": _anon(),
            "module_id": "listening",
            "content_item_id": "segment-01",
            "hint_key": "first_visit",
            "status": "later",
        },
    )
    assert bad_status.status_code == 422

    bad_cooldown = client.put(
        "/api/v1/hints/state",
        json={
            "anonymous_id": _anon(),
            "module_id": "listening",
            "content_item_id": "segment-01",
            "hint_key": "first_visit",
            "status": "seen",
            "cooldown_seconds": 86_401,
        },
    )
    assert bad_cooldown.status_code == 422


def test_hint_state_follows_authenticated_user(client, auth_login):
    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}
    recorded = login["client"].put(
        "/api/v1/hints/state",
        headers=headers,
        json={
            "module_id": "listening",
            "content_item_id": "segment-01",
            "hint_key": "replay_3x",
            "status": "acted",
        },
    )
    assert recorded.status_code == 200, recorded.text
    assert recorded.json()["owner_type"] == "user"

    fetched = login["client"].get(
        "/api/v1/hints/state",
        params={"module_id": "listening", "content_item_id": "segment-01"},
    )
    assert fetched.status_code == 200
    assert fetched.json()["items"][0]["status"] == "acted"

    with TestClient(app) as anonymous_client:
        anonymous = anonymous_client.get(
            "/api/v1/hints/state",
            params=_params(_anon()),
        )
    assert anonymous.status_code == 200
    assert anonymous.json()["items"] == []
