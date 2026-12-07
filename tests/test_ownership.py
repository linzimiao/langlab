"""Resource-level ownership gates: session UUIDs alone must not grant access."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

pytestmark = pytest.mark.api


@pytest.fixture()
def fresh_client():
    from api.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def cleanup_sessions(engine):
    writing_ids: list[str] = []
    guidance_ids: list[str] = []
    yield writing_ids, guidance_ids
    with engine.begin() as connection:
        if writing_ids:
            for table in ("writing.revisions", "writing.attempts", "writing.events"):
                connection.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER USER"))
            try:
                connection.execute(
                    text("DELETE FROM writing.sessions WHERE id = ANY(CAST(:ids AS uuid[]))"),
                    {"ids": writing_ids},
                )
            finally:
                for table in ("writing.revisions", "writing.attempts", "writing.events"):
                    connection.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER USER"))
        if guidance_ids:
            connection.execute(text("ALTER TABLE guidance.events DISABLE TRIGGER USER"))
            try:
                connection.execute(
                    text("DELETE FROM guidance.sessions WHERE id = ANY(CAST(:ids AS uuid[]))"),
                    {"ids": guidance_ids},
                )
            finally:
                connection.execute(text("ALTER TABLE guidance.events ENABLE TRIGGER USER"))


def _writing_prompt(client: TestClient) -> dict:
    response = client.get("/api/v1/writing/prompts", params={"limit": 100})
    assert response.status_code == 200, response.text
    return response.json()[0]


def _create_writing(
    client: TestClient, anonymous_id: str | None, headers: dict | None = None
) -> dict:
    payload = {"prompt_id": _writing_prompt(client)["id"]}
    if anonymous_id is not None:
        payload["anonymous_id"] = anonymous_id
        payload["client_session_id"] = f"owner-{uuid.uuid4().hex}"
    response = client.post("/api/v1/writing/sessions", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _reading_document(client: TestClient) -> str:
    response = client.get("/api/v1/reading/documents")
    assert response.status_code == 200, response.text
    return response.json()[0]["id"]


def _create_guidance(
    client: TestClient, anonymous_id: str | None, headers: dict | None = None
) -> dict:
    payload = {
        "module_id": "reading",
        "content_item_id": _reading_document(client),
        "language": "zh",
        "anchor": {"type": "sentence", "text": "commitment", "ordinal": 9},
        "layer": "faithful",
    }
    if anonymous_id is not None:
        payload["anonymous_id"] = anonymous_id
        payload["client_session_id"] = f"owner-{uuid.uuid4().hex}"
    response = client.post("/api/v1/guidance/sessions", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _writing_event_payload() -> dict:
    return {
        "events": [
            {
                "client_event_id": f"owner-event-{uuid.uuid4().hex}",
                "event_type": "draft_save",
            }
        ]
    }


def _guidance_event_payload() -> dict:
    return {
        "client_event_id": f"owner-batch-{uuid.uuid4().hex}",
        "events": [
            {
                "client_event_id": f"owner-event-{uuid.uuid4().hex}",
                "event_type": "tab_view",
            }
        ],
    }


def test_anonymous_session_uuid_alone_does_not_grant_writing_access(
    client, fresh_client, cleanup_sessions
):
    writing_ids, _ = cleanup_sessions
    anonymous_id = str(uuid.uuid4())
    panel = _create_writing(client, anonymous_id)
    session_id = panel["session"]["id"]
    writing_ids.append(session_id)

    base = f"/api/v1/writing/sessions/{session_id}"
    assert fresh_client.get(base).status_code == 404
    assert fresh_client.get(f"{base}/revisions").status_code == 404
    assert fresh_client.get(f"{base}/items").status_code == 404
    assert fresh_client.patch(base, json={"goal": "stolen"}).status_code == 404
    assert (
        fresh_client.put(f"{base}/draft", json={"content": "stolen draft"}).status_code
        == 404
    )
    assert fresh_client.post(f"{base}/evaluate", json={}).status_code == 404
    assert (
        fresh_client.post(
            f"{base}/items",
            json={
                "source_module": "listening",
                "content_item_id": "seg01",
                "anchor_id": "anchor-1",
                "item_type": "word",
                "text": "courage",
            },
        ).status_code
        == 404
    )
    assert (
        fresh_client.post(f"{base}/events", json=_writing_event_payload()).status_code
        == 404
    )

    # The session UUID is not an ownership secret.
    assert (
        fresh_client.get(base, headers={"X-Anonymous-Id": session_id}).status_code
        == 404
    )
    assert (
        fresh_client.get(base, headers={"X-Anonymous-Id": str(uuid.uuid4())}).status_code
        == 404
    )

    # The browser cookie (set at creation) is the anonymous proof.
    assert client.get(base).status_code == 200
    assert (
        fresh_client.get(base, headers={"X-Anonymous-Id": anonymous_id}).status_code
        == 200
    )
    assert fresh_client.get(base, params={"anonymous_id": anonymous_id}).status_code == 200


def test_anonymous_session_uuid_alone_does_not_grant_guidance_access(
    client, fresh_client, cleanup_sessions
):
    _, guidance_ids = cleanup_sessions
    anonymous_id = str(uuid.uuid4())
    panel = _create_guidance(client, anonymous_id)
    session_id = panel["session"]["id"]
    guidance_ids.append(session_id)

    base = f"/api/v1/guidance/sessions/{session_id}"
    anchor = {"type": "sentence", "text": "commitment", "ordinal": 9}
    assert fresh_client.get(base).status_code == 404
    assert fresh_client.get(f"{base}/messages").status_code == 404
    assert fresh_client.get(f"{base}/hints").status_code == 404
    assert fresh_client.patch(base, json={"language": "en"}).status_code == 404
    assert (
        fresh_client.post(
            f"{base}/messages",
            json={
                "client_message_id": f"owner-msg-{uuid.uuid4().hex}",
                "intent": "explain",
            },
        ).status_code
        == 404
    )
    assert (
        fresh_client.post(
            f"{base}/hints/evaluate",
            json={
                "client_event_id": f"owner-hint-{uuid.uuid4().hex}",
                "signals": [{"kind": "replay", "value": 3}],
                "anchor": anchor,
            },
        ).status_code
        == 404
    )
    assert (
        fresh_client.post(
            f"{base}/feedback", json={"rating": "useful"}
        ).status_code
        == 404
    )
    assert (
        fresh_client.post(f"{base}/events", json=_guidance_event_payload()).status_code
        == 404
    )
    assert (
        fresh_client.get(base, headers={"X-Anonymous-Id": session_id}).status_code
        == 404
    )

    assert client.get(base).status_code == 200
    assert (
        fresh_client.get(base, headers={"X-Anonymous-Id": anonymous_id}).status_code
        == 200
    )


def test_feedback_and_hint_child_ids_are_owner_scoped(
    client, fresh_client, cleanup_sessions
):
    writing_ids, guidance_ids = cleanup_sessions

    panel = _create_writing(client, str(uuid.uuid4()))
    session_id = panel["session"]["id"]
    writing_ids.append(session_id)
    saved = client.put(
        f"/api/v1/writing/sessions/{session_id}/draft",
        json={
            "content": "这是一个中文句子，用来触发反馈。We write one English line."
        },
    )
    assert saved.status_code == 200, saved.text
    evaluated = client.post(f"/api/v1/writing/sessions/{session_id}/evaluate", json={})
    assert evaluated.status_code == 201, evaluated.text
    feedback = evaluated.json()["feedback"]
    assert feedback
    feedback_id = feedback[0]["id"]
    assert (
        fresh_client.patch(
            f"/api/v1/writing/feedback/{feedback_id}", json={"action": "accept"}
        ).status_code
        == 404
    )
    accepted = client.patch(
        f"/api/v1/writing/feedback/{feedback_id}", json={"action": "accept"}
    )
    assert accepted.status_code == 200, accepted.text

    guidance = _create_guidance(client, str(uuid.uuid4()))
    guidance_id = guidance["session"]["id"]
    guidance_ids.append(guidance_id)
    hint_response = client.post(
        f"/api/v1/guidance/sessions/{guidance_id}/hints/evaluate",
        json={
            "client_event_id": f"owner-hint-{uuid.uuid4().hex}",
            "signals": [{"kind": "replay", "value": 3}],
            "anchor": {"type": "sentence", "text": "commitment", "ordinal": 9},
        },
    )
    assert hint_response.status_code == 201, hint_response.text
    hint = hint_response.json()["hint"]
    assert hint is not None
    assert (
        fresh_client.patch(
            f"/api/v1/guidance/hints/{hint['id']}", json={"action": "ignore"}
        ).status_code
        == 404
    )
    ignored = client.patch(
        f"/api/v1/guidance/hints/{hint['id']}", json={"action": "ignore"}
    )
    assert ignored.status_code == 200, ignored.text


def test_authenticated_users_and_anonymous_visitors_are_isolated(
    client, fresh_client, auth_login, cleanup_sessions
):
    writing_ids, guidance_ids = cleanup_sessions
    user_a = auth_login()
    user_b = auth_login(test_client=fresh_client)
    a_headers = {"X-CSRF-Token": user_a["csrf"]}
    b_headers = {"X-CSRF-Token": user_b["csrf"]}

    writing = _create_writing(client, None, headers=a_headers)
    writing_id = writing["session"]["id"]
    writing_ids.append(writing_id)

    assert fresh_client.get(f"/api/v1/writing/sessions/{writing_id}").status_code == 404
    assert (
        fresh_client.patch(
            f"/api/v1/writing/sessions/{writing_id}",
            json={"goal": "stolen"},
            headers=b_headers,
        ).status_code
        == 404
    )
    assert (
        fresh_client.put(
            f"/api/v1/writing/sessions/{writing_id}/draft",
            json={"content": "stolen"},
            headers=b_headers,
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/writing/sessions/{writing_id}").status_code == 200

    guidance = _create_guidance(client, None, headers=a_headers)
    guidance_id = guidance["session"]["id"]
    guidance_ids.append(guidance_id)
    assert fresh_client.get(f"/api/v1/guidance/sessions/{guidance_id}").status_code == 404
    assert client.get(f"/api/v1/guidance/sessions/{guidance_id}").status_code == 200

    # An authenticated visitor cannot pick up someone else's anonymous session.
    anonymous_client = TestClient(client.app)
    with anonymous_client:
        anonymous_panel = _create_guidance(anonymous_client, str(uuid.uuid4()))
        anonymous_id = anonymous_panel["session"]["id"]
        guidance_ids.append(anonymous_id)
        assert (
            fresh_client.get(f"/api/v1/guidance/sessions/{anonymous_id}").status_code
            == 404
        )
        assert client.get(f"/api/v1/guidance/sessions/{anonymous_id}").status_code == 404
        assert anonymous_client.get(f"/api/v1/guidance/sessions/{anonymous_id}").status_code == 200

    assert user_a["user_id"] != user_b["user_id"]
