"""Phase 2A onboarding state: one guide per owner, module and content item."""

from __future__ import annotations

import uuid

from api.main import app
from fastapi.testclient import TestClient


def _anon() -> str:
    return str(uuid.uuid4())


def test_onboarding_state_is_absent_until_marked(client):
    anonymous_id = _anon()
    response = client.get(
        "/api/v1/onboarding/state",
        params={
            "module_id": "listening",
            "content_item_id": "segment-01",
            "anonymous_id": anonymous_id,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] is None
    assert body["owner_type"] == "anonymous"


def test_onboarding_state_is_upserted_per_owner_module_and_item(client):
    anonymous_id = _anon()
    payload = {
        "anonymous_id": anonymous_id,
        "module_id": "listening",
        "content_item_id": "segment-01",
        "status": "completed",
    }
    first = client.put("/api/v1/onboarding/state", json=payload)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "completed"
    assert first.json()["version"] == "v1"

    repeated = client.put(
        "/api/v1/onboarding/state",
        json={**payload, "status": "skipped"},
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["status"] == "skipped"

    fetched = client.get(
        "/api/v1/onboarding/state",
        params={
            "module_id": "listening",
            "content_item_id": "segment-01",
            "anonymous_id": anonymous_id,
        },
    )
    assert fetched.json()["status"] == "skipped"

    other_module = client.get(
        "/api/v1/onboarding/state",
        params={
            "module_id": "reading",
            "content_item_id": "segment-01",
            "anonymous_id": anonymous_id,
        },
    )
    assert other_module.json()["status"] is None

    other_owner = client.get(
        "/api/v1/onboarding/state",
        params={
            "module_id": "listening",
            "content_item_id": "segment-01",
            "anonymous_id": _anon(),
        },
    )
    assert other_owner.json()["status"] is None


def test_onboarding_state_validates_module_and_owner(client):
    missing_owner = client.get(
        "/api/v1/onboarding/state",
        params={"module_id": "listening", "content_item_id": "segment-01"},
    )
    assert missing_owner.status_code == 400

    bad_module = client.put(
        "/api/v1/onboarding/state",
        json={
            "anonymous_id": _anon(),
            "module_id": "pronunciation",
            "content_item_id": "segment-01",
            "status": "completed",
        },
    )
    assert bad_module.status_code == 422

    bad_status = client.put(
        "/api/v1/onboarding/state",
        json={
            "anonymous_id": _anon(),
            "module_id": "reading",
            "content_item_id": "doc-01",
            "status": "maybe",
        },
    )
    assert bad_status.status_code == 422


def test_onboarding_state_follows_authenticated_user(client, auth_login):
    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}
    completed = login["client"].put(
        "/api/v1/onboarding/state",
        headers=headers,
        json={
            "module_id": "writing",
            "content_item_id": "prompt-01",
            "status": "completed",
        },
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["owner_type"] == "user"

    fetched = login["client"].get(
        "/api/v1/onboarding/state",
        params={"module_id": "writing", "content_item_id": "prompt-01"},
    )
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "completed"

    with TestClient(app) as anonymous_client:
        anonymous = anonymous_client.get(
            "/api/v1/onboarding/state",
            params={
                "module_id": "writing",
                "content_item_id": "prompt-01",
                "anonymous_id": _anon(),
            },
        )
    assert anonymous.status_code == 200
    assert anonymous.json()["owner_type"] == "anonymous"
    assert anonymous.json()["status"] is None
