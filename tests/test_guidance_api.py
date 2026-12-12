"""Guidance MVP: frozen context, map, knowledge, hints, feedback and events."""

from __future__ import annotations

import hashlib
import uuid

import pytest
from db.seed_media_manifest import asset_present
from sqlalchemy import text

pytestmark = pytest.mark.api


@pytest.fixture()
def cleanup_sessions(engine):
    session_ids: list[str] = []
    yield session_ids
    if not session_ids:
        return
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE guidance.events DISABLE TRIGGER USER"))
        try:
            connection.execute(
                text("DELETE FROM guidance.sessions WHERE id = ANY(CAST(:ids AS uuid[]))"),
                {"ids": session_ids},
            )
        finally:
            connection.execute(text("ALTER TABLE guidance.events ENABLE TRIGGER USER"))


def _reading_document(client) -> str:
    response = client.get("/api/v1/reading/documents")
    assert response.status_code == 200
    return response.json()[0]["id"]


def _segment(client) -> str:
    response = client.get("/api/v1/listening/segments")
    assert response.status_code == 200
    return response.json()[0]["id"]


def _speaking_target(client, engine, segment_id: str) -> dict:
    practice = client.get(
        f"/api/v1/speaking/segments/{segment_id}/practice",
        params={"level": "sentence"},
    )
    assert practice.status_code == 200, practice.text
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT target_unit_id, text FROM speaking.segments "
                "WHERE segment_id = CAST(:sid AS uuid) ORDER BY start_ms LIMIT 1"
            ),
            {"sid": segment_id},
        ).mappings().one()
    return dict(row)


def _create_session(client, session_ids: list[str], **overrides) -> dict:
    payload = {
        "module_id": "reading",
        "content_item_id": _reading_document(client),
        "language": "zh",
        "anonymous_id": str(uuid.uuid4()),
        "client_session_id": f"client-{uuid.uuid4().hex}",
        "anchor": {"type": "sentence", "text": "commitment", "ordinal": 9},
        "layer": "faithful",
        "fold_state": {"faithful": ["fold-1"]},
        "learner": {"goal": "sales English", "interests": ["sales"], "level": "B1"},
    }
    payload.update(overrides)
    response = client.post("/api/v1/guidance/sessions", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    session_ids.append(body["session"]["id"])
    return body


def test_guidance_capabilities_and_knowledge(client):
    response = client.get("/api/v1/guidance/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["domain"] == "guidance"
    assert body["status"] == "mvp"
    assert "guidance.knowledge_entries" in body["tables"]
    assert any("hints/evaluate" in endpoint for endpoint in body["endpoints"])

    response = client.get("/api/v1/guidance/knowledge", params={"limit": 100})
    assert response.status_code == 200
    knowledge = response.json()
    assert knowledge["total"] == 28
    assert len(knowledge["items"]) == 28
    types = {item["type"] for item in knowledge["items"]}
    assert types == {"word", "chunk", "grammar", "phenomenon", "structure"}
    assert any(item["confidence"] == "uncertain" for item in knowledge["items"])
    assert all(item["sources"] for item in knowledge["items"])
    assert all(item["definitions"] for item in knowledge["items"])
    rainmaker = next(item for item in knowledge["items"] if item["term"] == "rainmaker")
    assert rainmaker["confidence"] == "uncertain"
    assert rainmaker["etymology"]["status"] == "partly_uncertain"

    search = client.get("/api/v1/guidance/knowledge", params={"q": "commitment"}).json()
    assert search["total"] == 1
    item = search["items"][0]
    assert item["term"] == "commitment"
    assert item["morphology"]["root"] == "mittere (to send)"
    assert item["word_family"]
    assert item["evidence"]


def test_reading_session_freezes_context_and_builds_three_layers(client, cleanup_sessions):
    payload = _create_session(client, cleanup_sessions)
    session = payload["session"]
    assert session["module_id"] == "reading"
    assert session["content_item_id"] == _reading_document(client)
    assert session["language"] == "zh"
    assert session["status"] == "active"
    assert len(session["context_hash"]) == hashlib.sha256(b"").hexdigest().__len__()
    context = payload["context"]
    assert context["anchor"]["ordinal"] == 9
    assert context["layer"] == "faithful"
    assert context["fold_state"] == {"faithful": ["fold-1"]}
    assert context["learner"]["goal"] == "sales English"
    assert context["frozen_at"]

    global_map = payload["global_map"]
    assert global_map["source"] == "reading"
    assert global_map["sentence_count"] == 66
    assert [section["ordinal_start"] for section in global_map["sections"]][:2] == [1, 7]
    assert global_map["sections"][1]["question"] == "What makes a good salesman?"
    assert len(global_map["questions"]) == 3

    explanation = payload["explanation"]
    assert "commitment" in explanation["what"].lower()
    assert explanation["action"].count("。") == 1
    assert explanation["knowledge_entry_id"]
    assert explanation["start_ms"] == 26180

    cards = {card["term"]: card for card in payload["research"]}
    assert "commitment" in cards
    assert cards["commitment"]["confidence"] == "high"
    assert cards["commitment"]["etymology"]["status"] == "documented"
    assert cards["commitment"]["usage_examples"]


def test_session_idempotent_create_and_language_patch(client, cleanup_sessions):
    anonymous = str(uuid.uuid4())
    client_id = f"client-{uuid.uuid4().hex}"
    first = _create_session(
        client,
        cleanup_sessions,
        anonymous_id=anonymous,
        client_session_id=client_id,
    )
    second = _create_session(
        client,
        cleanup_sessions,
        anonymous_id=anonymous,
        client_session_id=client_id,
    )
    assert first["session"]["id"] == second["session"]["id"]
    assert first["session"]["context_hash"] == second["session"]["context_hash"]

    patched = client.patch(
        f"/api/v1/guidance/sessions/{first['session']['id']}",
        json={"language": "en", "hints_enabled": False},
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["language"] == "en"
    assert body["hints_enabled"] is False
    panel = client.get(f"/api/v1/guidance/sessions/{first['session']['id']}").json()
    assert panel["global_map"]["language"] == "en"
    assert panel["explanation"]["language"] == "en"


def test_context_patch_rebuilds_frozen_snapshot(client, cleanup_sessions):
    payload = _create_session(client, cleanup_sessions)
    session_id = payload["session"]["id"]
    original_hash = payload["session"]["context_hash"]

    patched = client.patch(
        f"/api/v1/guidance/sessions/{session_id}",
        json={
            "anchor": {"type": "sentence", "text": "courage", "ordinal": 14},
            "layer": "natural",
            "fold_state": {"natural": ["fold-2"]},
            "last_attempt": {"score": 58, "dimension": "prosody", "attempt_id": "a1"},
            "learner": {"goal": "interview English", "interests": ["career"], "level": "B2"},
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["context_hash"] != original_hash

    context = client.get(f"/api/v1/guidance/sessions/{session_id}").json()["context"]
    assert context["anchor"]["text"] == "Courage is number two."
    assert context["anchor"]["ordinal"] == 14
    assert context["layer"] == "natural"
    assert context["fold_state"] == {"natural": ["fold-2"]}
    assert context["last_attempt"]["score"] == 58
    assert context["last_attempt"]["attempt_id"] == "a1"
    assert context["learner"]["goal"] == "interview English"
    assert context["content_item_id"] == payload["session"]["content_item_id"]

    language_only = client.patch(
        f"/api/v1/guidance/sessions/{session_id}", json={"language": "en"}
    )
    assert language_only.status_code == 200
    assert language_only.json()["context"]["layer"] == "natural"
    assert language_only.json()["context"]["anchor"]["ordinal"] == 14


def test_non_uuid_token_anchor_does_not_break_related_lookup(client, cleanup_sessions):
    payload = _create_session(
        client,
        cleanup_sessions,
        anchor={"type": "token", "id": "token-not-a-uuid", "text": "commitment", "ordinal": 9},
    )
    assert payload["context"]["anchor"]["id"] == "token-not-a-uuid"
    assert any(card["term"] == "commitment" for card in payload["research"])

    panel = client.get(f"/api/v1/guidance/sessions/{payload['session']['id']}")
    assert panel.status_code == 200, panel.text
    assert any(card["term"] == "commitment" for card in panel.json()["research"])


def test_messages_ask_and_research_are_persisted(client, cleanup_sessions):
    payload = _create_session(client, cleanup_sessions)
    session_id = payload["session"]["id"]
    response = client.post(
        f"/api/v1/guidance/sessions/{session_id}/messages",
        json={
            "client_message_id": "ask-commitment-0001",
            "intent": "ask",
            "question": "commitment 在材料里怎么用？",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert [message["role"] for message in body["messages"]] == ["user", "assistant"]
    assert "投入" in body["reply"]["content"]
    assert "第 9 句" in body["reply"]["content"]
    assert body["reply"]["knowledge_entry_id"]
    assert body["research"][0]["term"] == "commitment"

    history = client.get(f"/api/v1/guidance/sessions/{session_id}/messages")
    assert history.status_code == 200
    assert len(history.json()) == 2

    duplicate = client.post(
        f"/api/v1/guidance/sessions/{session_id}/messages",
        json={"client_message_id": "ask-commitment-0001", "intent": "ask", "question": "commitment 在材料里怎么用？"},
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["reply"]["content"] == body["reply"]["content"]


@pytest.mark.skipif(
    not asset_present("wav"),
    reason=(
        "external media-lab wav asset absent; db/seed_seg01.py skipped the audio "
        "asset, so the speaking side of the shared anchor contract is unavailable"
    ),
)
def test_listening_and_speaking_sessions_share_anchor_contract(client, engine, cleanup_sessions):
    segment_id = _segment(client)
    listening = _create_session(
        client,
        cleanup_sessions,
        module_id="listening",
        content_item_id=segment_id,
        anchor={"type": "sentence", "text": "What makes a good salesman?", "start_ms": 24280, "end_ms": 26180},
        layer=None,
    )
    assert listening["global_map"]["source"] == "listening"
    assert listening["global_map"]["sentence_count"] == 66
    assert listening["explanation"]["sentence_ordinal"] == 8
    assert any(card["term"] == "opening-Q&A-closing structure" for card in listening["research"])

    target = _speaking_target(client, engine, segment_id)
    speaking = _create_session(
        client,
        cleanup_sessions,
        module_id="speaking",
        content_item_id=segment_id,
        anchor={
            "type": "unit",
            "id": str(target["target_unit_id"]),
            "text": target["text"],
            "start_ms": 66,
            "end_ms": 2560,
        },
        last_attempt={"score": 58, "dimension": "prosody", "feedback": "重音位置偏后"},
    )
    labels = [section["label"] for section in speaking["global_map"]["sections"]]
    assert labels == ["练习目标", "评分维度", "最近一次尝试"]
    assert speaking["context"]["last_attempt"]["score"] == 58
    assert speaking["explanation"]["sentence_ordinal"] == 1
    assert any(card["term"] == "opening-Q&A-closing structure" for card in speaking["research"])


def test_proactive_hints_are_rate_limited_and_dismissible(client, cleanup_sessions):
    payload = _create_session(client, cleanup_sessions)
    session_id = payload["session"]["id"]
    anchor = {"type": "sentence", "text": "commitment", "ordinal": 9, "start_ms": 26180, "end_ms": 28520}
    first = client.post(
        f"/api/v1/guidance/sessions/{session_id}/hints/evaluate",
        json={
            "client_event_id": "hint-event-0001",
            "signals": [{"kind": "replay", "value": 3}],
            "anchor": anchor,
        },
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["reason"] == "created"
    hint = first_body["hint"]
    assert hint["trigger"] == "proactive"
    assert hint["kind"] == "replay"
    assert set(hint["actions"]) == {"accept", "later", "ignore", "dismiss"}
    assert "重听" in hint["prompt"]

    existing = client.post(
        f"/api/v1/guidance/sessions/{session_id}/hints/evaluate",
        json={
            "client_event_id": "hint-event-0002",
            "signals": [{"kind": "replay", "value": 4}],
            "anchor": anchor,
        },
    ).json()
    assert existing["reason"] == "existing"
    assert existing["hint"]["id"] == hint["id"]

    ignored = client.patch(
        f"/api/v1/guidance/hints/{hint['id']}", json={"action": "ignore"}
    )
    assert ignored.status_code == 200
    assert ignored.json()["status"] == "ignored"

    dismissed = client.post(
        f"/api/v1/guidance/sessions/{session_id}/hints/evaluate",
        json={
            "client_event_id": "hint-event-0003",
            "signals": [{"kind": "replay", "value": 5}],
            "anchor": anchor,
        },
    ).json()
    assert dismissed["reason"] == "dismissed"

    disabled = _create_session(
        client,
        cleanup_sessions,
        language="zh",
        anchor={"type": "sentence", "text": "courage", "ordinal": 14},
    )
    client.patch(
        f"/api/v1/guidance/sessions/{disabled['session']['id']}",
        json={"hints_enabled": False},
    )
    off = client.post(
        f"/api/v1/guidance/sessions/{disabled['session']['id']}/hints/evaluate",
        json={
            "client_event_id": "hint-event-0004",
            "signals": [{"kind": "low_score", "value": 40}],
        },
    ).json()
    assert off["reason"] == "disabled"
    assert off["hint"] is None


def test_feedback_and_events_are_idempotent(client, engine, cleanup_sessions):
    payload = _create_session(client, cleanup_sessions)
    session_id = payload["session"]["id"]
    entry_id = payload["research"][0]["id"]
    feedback = client.post(
        f"/api/v1/guidance/sessions/{session_id}/feedback",
        json={"rating": "useful", "knowledge_entry_id": entry_id, "reason": "example was clear"},
    )
    assert feedback.status_code == 201, feedback.text
    assert feedback.json()["rating"] == "useful"

    event = {
        "client_event_id": "event-open-0001",
        "event_type": "session_open",
        "trigger": "user",
        "content_item_id": payload["session"]["content_item_id"],
        "knowledge_entry_id": entry_id,
        "confidence": "high",
        "payload": {"tab": "explain"},
    }
    batch = {"client_event_id": "batch-0001", "events": [event]}
    first = client.post(f"/api/v1/guidance/sessions/{session_id}/events", json=batch)
    assert first.status_code == 201, first.text
    assert first.json()["accepted"] == 1
    second = client.post(f"/api/v1/guidance/sessions/{session_id}/events", json=batch)
    assert second.status_code == 201
    assert second.json()["duplicates"] == 1

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT module_id, content_item_id, annotation_id, trigger, knowledge_entry_id, confidence, payload "
                "FROM guidance.events WHERE session_id = CAST(:sid AS uuid) AND event_type = 'session_open'"
            ),
            {"sid": session_id},
        ).mappings().one()
    assert row["module_id"] == "guidance"
    assert row["content_item_id"] == payload["session"]["content_item_id"]
    assert row["trigger"] == "user"
    assert str(row["knowledge_entry_id"]) == entry_id
    assert row["confidence"] == "high"
    assert row["payload"] == {"tab": "explain"}

    with pytest.raises(Exception, match="append-only"):
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE guidance.events SET payload = '{}' WHERE session_id = CAST(:sid AS uuid)"),
                {"sid": session_id},
            )
