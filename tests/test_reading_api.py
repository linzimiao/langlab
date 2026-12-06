"""Reading MVP: three-layer pipeline, folds, comparison, corrections, events."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.api


def _document_id(client) -> str:
    response = client.get("/api/v1/reading/documents")
    assert response.status_code == 200
    documents = response.json()
    assert len(documents) == 1
    return documents[0]["id"]


def _render(client, document_id: str, layer: str) -> dict:
    response = client.get(
        f"/api/v1/reading/documents/{document_id}/render", params={"layer": layer}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _delete_reading_events(engine, document_id: str, session_id: str) -> None:
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE reading.events DISABLE TRIGGER USER"))
        try:
            connection.execute(
                text(
                    "DELETE FROM reading.events "
                    "WHERE document_id = :did AND session_id = :sid"
                ),
                {"did": document_id, "sid": session_id},
            )
        finally:
            connection.execute(text("ALTER TABLE reading.events ENABLE TRIGGER USER"))


def test_reading_capabilities(client):
    response = client.get("/api/v1/reading/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["domain"] == "reading"
    assert body["status"] == "mvp"
    assert "reading.tokens" in body["tables"]
    assert "reading.corrections" in body["tables"]
    assert any("render" in endpoint for endpoint in body["endpoints"])
    assert any("three" in feature or "faithful" in feature for feature in body["features"])


def test_reading_document_detail_and_layers(client, seed_ids):
    document_id = _document_id(client)
    response = client.get(f"/api/v1/reading/documents/{document_id}")
    assert response.status_code == 200
    detail = response.json()
    assert detail["segment_id"] == seed_ids["segment_id"]
    assert detail["sentence_count"] == 66
    assert detail["token_count"] == 701
    assert detail["fold_group_count"] == 388
    assert detail["paraphrase_count"] == 26
    assert detail["source_kind"] == "bilibili_demo"
    assert detail["media"]["non_commercial_demo"] is True
    assert detail["media"]["video_url"].endswith("proto_media.mp4")
    assert {layer["layer"] for layer in detail["layers"]} == {"faithful", "clean", "written"}


def test_render_three_layers_share_token_anchors(client, seed_ids):
    document_id = _document_id(client)
    faithful = _render(client, document_id, "faithful")
    clean = _render(client, document_id, "clean")
    written = _render(client, document_id, "written")

    assert faithful["contract_version"] == "1.0.0"
    assert faithful["source_module"] == "reading"
    assert faithful["source_id"] == seed_ids["segment_id"]
    assert faithful["mode"] == "faithful"
    assert len(faithful["tokens"]) == 701
    assert clean["mode"] == "clean"
    assert written["mode"] == "rewritten"

    faithful_tokens = {token["id"]: token for token in faithful["tokens"]}
    clean_tokens = {token["id"]: token for token in clean["tokens"]}
    assert set(faithful_tokens) == set(clean_tokens)

    contraction = next(
        token for token in faithful["tokens"] if token["text"] == "I'm" and token["ordinal"] < 40
    )
    assert contraction["clean_text"] == "I am"
    assert contraction["anchor"]["alignment_unit_id"]
    assert contraction["anchor"]["end_ms"] > contraction["anchor"]["start_ms"]
    assert clean_tokens[contraction["id"]]["clean_text"] == "I am"

    omitted = [token for token in clean["tokens"] if token["omitted"]]
    assert 10 <= len(omitted) <= 20
    assert clean["stats"]["visible_tokens"] < clean["stats"]["tokens"]

    comparison = client.get(f"/api/v1/reading/documents/{document_id}/comparison").json()
    target_sentence = next(item for item in comparison["sentences"] if item["ordinal"] == 8)
    sentence_tokens = {
        token["id"]: token
        for token in written["tokens"]
        if token["sentence_id"] == target_sentence["sentence_id"]
    }
    rewritten = next(
        token
        for token in sentence_tokens.values()
        if token["written_text"] == "an effective salesperson?"
    )
    assert rewritten["omitted"] is False
    assert sum(1 for token in sentence_tokens.values() if token["omitted"]) == 2
    assert target_sentence["written_text"] == "What makes an effective salesperson?"


def test_fold_groups_form_a_tree(client):
    document_id = _document_id(client)
    response = client.get(f"/api/v1/reading/documents/{document_id}/fold-groups")
    assert response.status_code == 200
    groups = response.json()
    assert len(groups) == 388
    kinds = {group["kind"] for group in groups}
    assert {"contraction", "filler", "linking", "self_repair", "syntax", "weak_form"} <= kinds
    ids = {group["id"] for group in groups}
    tree_groups = [group for group in groups if group["parent_group_id"]]
    assert tree_groups
    assert all(group["parent_group_id"] in ids for group in tree_groups)
    leader_ids = {group["leader_token_id"] for group in groups if group["leader_token_id"]}
    assert leader_ids
    contraction = next(group for group in groups if group["kind"] == "contraction")
    assert contraction["expanded_text"]
    assert contraction["member_token_ids"]


def test_comparison_and_paraphrase_adapter(client):
    document_id = _document_id(client)
    response = client.get(f"/api/v1/reading/documents/{document_id}/paraphrases")
    assert response.status_code == 200
    paraphrases = response.json()
    assert len(paraphrases) == 26
    assert {item["source"] for item in paraphrases} == {"gold"}
    assert {item["scope"] for item in paraphrases} == {"word", "chunk", "sentence"}
    assert all(item["rationale"] for item in paraphrases)

    comparison = client.get(f"/api/v1/reading/documents/{document_id}/comparison")
    assert comparison.status_code == 200
    body = comparison.json()
    assert len(body["sentences"]) == 66
    assert body["stats"]["sentences"] == 66
    assert body["stats"]["faithful_tokens"] == 701
    assert body["stats"]["written_tokens"] < body["stats"]["clean_tokens"] < 701
    first = body["sentences"][0]
    assert first["faithful_text"] == first["clean_text"] == first["written_text"]
    changed = next(item for item in body["sentences"] if item["ordinal"] == 8)
    assert changed["paraphrases"]
    assert changed["paraphrases"][0]["replacement_text"] == "an effective salesperson?"


def test_reading_events_are_idempotent_and_carry_required_annotations(client, engine):
    document_id = _document_id(client)
    groups = client.get(f"/api/v1/reading/documents/{document_id}/fold-groups").json()
    folder = next(group for group in groups if group["kind"] == "filler")
    comparison = client.get(f"/api/v1/reading/documents/{document_id}/comparison").json()
    sentence_id = comparison["sentences"][0]["sentence_id"]
    session_id = str(uuid.uuid4())
    anonymous_id = str(uuid.uuid4())
    event = {
        "client_event_id": f"reading-{uuid.uuid4()}",
        "event_type": "fold_toggle",
        "content_item_id": document_id,
        "annotation_id": f"fold:{folder['id']}",
        "layer": "clean",
        "fold_group_id": folder["id"],
        "sentence_id": sentence_id,
        "position_ms": 1200,
        "payload": {"expanded": True},
    }
    payload = {"session_id": session_id, "anonymous_id": anonymous_id, "events": [event]}
    try:
        response = client.post(
            f"/api/v1/reading/documents/{document_id}/events", json=payload
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["accepted"] == 1 and body["duplicates"] == 0

        duplicate = client.post(
            f"/api/v1/reading/documents/{document_id}/events", json=payload
        )
        assert duplicate.status_code == 201
        assert duplicate.json()["accepted"] == 0
        assert duplicate.json()["duplicates"] == 1

        with engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT module_id, content_item_id, annotation_id, layer, fold_group_id,
                           sentence_id, research_id
                    FROM reading.events
                    WHERE document_id = :did AND session_id = :sid
                    """
                ),
                {"did": document_id, "sid": session_id},
            ).mappings().one()
        assert row["module_id"] == "reading"
        assert row["content_item_id"] == document_id
        assert row["annotation_id"] == f"fold:{folder['id']}"
        assert row["layer"] == "clean"
        assert str(row["fold_group_id"]) == folder["id"]
        assert str(row["sentence_id"]) == sentence_id
        assert row["research_id"]

        unknown = dict(payload)
        unknown["events"] = [
            {
                **event,
                "client_event_id": f"reading-{uuid.uuid4()}",
                "fold_group_id": str(uuid.uuid4()),
            }
        ]
        invalid = client.post(
            f"/api/v1/reading/documents/{document_id}/events", json=unknown
        )
        assert invalid.status_code == 422
    finally:
        _delete_reading_events(engine, document_id, session_id)

    anonymous = client.post(
        f"/api/v1/reading/documents/{document_id}/events",
        json={"session_id": str(uuid.uuid4()), "events": [event]},
    )
    assert anonymous.status_code == 422


def test_corrections_require_editor_and_overlay_without_mutating_layers(
    client, engine, auth_login
):
    document_id = _document_id(client)
    faithful = _render(client, document_id, "faithful")
    token = faithful["tokens"][0]
    sentence = client.get(
        f"/api/v1/reading/documents/{document_id}/comparison"
    ).json()["sentences"][0]
    groups = client.get(f"/api/v1/reading/documents/{document_id}/fold-groups").json()
    contraction = next(group for group in groups if group["kind"] == "contraction")
    marker = f"pytest-{uuid.uuid4().hex[:8]}"

    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}
    token_body = {
        "layer": "clean",
        "target_type": "token",
        "target_id": token["id"],
        "field": "text",
        "new_value": "Welcome (corrected)",
        "note": marker,
    }

    from api.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as anonymous_client:
        unauthorized = anonymous_client.patch(
            f"/api/v1/reading/documents/{document_id}/corrections", json=token_body
        )
    assert unauthorized.status_code == 401

    forbidden = client.patch(
        f"/api/v1/reading/documents/{document_id}/corrections",
        json=token_body,
        headers=headers,
    )
    assert forbidden.status_code == 403

    try:
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE users SET role = 'editor' WHERE id = :uid"),
                {"uid": login["user_id"]},
            )

        corrected = client.patch(
            f"/api/v1/reading/documents/{document_id}/corrections",
            json=token_body,
            headers=headers,
        )
        assert corrected.status_code == 201, corrected.text
        assert corrected.json()["old_value"] == token["clean_text"]

        rendered = _render(client, document_id, "clean")
        updated = next(item for item in rendered["tokens"] if item["id"] == token["id"])
        assert updated["clean_text"] == "Welcome (corrected)"
        assert rendered["corrections_applied"] == 1

        with engine.connect() as connection:
            base = connection.execute(
                text(
                    "SELECT text FROM reading.tokens "
                    "WHERE document_id = :did AND layer = 'clean' AND ordinal = :ord"
                ),
                {"did": document_id, "ord": token["ordinal"]},
            ).scalar_one()
        assert base == "Welcome"

        sentence_body = {
            "layer": "written",
            "target_type": "sentence",
            "target_id": sentence["sentence_id"],
            "field": "text",
            "new_value": "A corrected written opening.",
            "note": marker,
        }
        sentence_response = client.patch(
            f"/api/v1/reading/documents/{document_id}/corrections",
            json=sentence_body,
            headers=headers,
        )
        assert sentence_response.status_code == 201
        comparison = client.get(
            f"/api/v1/reading/documents/{document_id}/comparison"
        ).json()
        assert comparison["sentences"][0]["written_text"] == "A corrected written opening."
        assert comparison["corrections_applied"] == 2

        folder_body = {
            "layer": "all",
            "target_type": "fold_group",
            "target_id": contraction["id"],
            "field": "label",
            "new_value": "缩略（校正）",
            "note": marker,
        }
        folder_response = client.patch(
            f"/api/v1/reading/documents/{document_id}/corrections",
            json=folder_body,
            headers=headers,
        )
        assert folder_response.status_code == 201
        rendered = _render(client, document_id, "faithful")
        updated_group = next(
            group for group in rendered["fold_groups"] if group["id"] == contraction["id"]
        )
        assert updated_group["label"] == "缩略（校正）"
        assert rendered["corrections_applied"] == 3
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM reading.corrections WHERE note = :note"), {"note": marker}
            )


def test_pipeline_is_idempotent_and_force_preserves_corrections(conn, seed_ids):
    from api.domains.reading.pipeline import generate

    segment_id = seed_ids["segment_id"]
    first = generate(conn, segment_id)
    second = generate(conn, segment_id)
    assert first["document_id"] == second["document_id"]
    assert second["created"] is False
    assert second["regenerated"] is False
    document_id = second["document_id"]

    token_id = conn.execute(
        text(
            "SELECT id FROM reading.tokens "
            "WHERE document_id = :did AND layer = 'faithful' ORDER BY ordinal LIMIT 1"
        ),
        {"did": document_id},
    ).scalar_one()
    conn.execute(
        text(
            """
            INSERT INTO reading.corrections
                (document_id, layer, target_type, target_id, field, old_value, new_value, note)
            VALUES
                (:did, 'faithful', 'token', :tid, 'text', 'Welcome', 'Welcome!', 'pipeline-test')
            """
        ),
        {"did": document_id, "tid": token_id},
    )
    forced = generate(conn, segment_id, force=True)
    assert forced["regenerated"] is True
    counts = conn.execute(
        text(
            """
            SELECT layer, count(*) FROM reading.tokens
            WHERE document_id = :did GROUP BY layer ORDER BY layer
            """
        ),
        {"did": document_id},
    ).all()
    assert {layer: count for layer, count in counts} == {
        "clean": 701,
        "faithful": 701,
        "written": 701,
    }
    assert conn.execute(
        text("SELECT count(*) FROM reading.corrections WHERE document_id = :did AND note = 'pipeline-test'"),
        {"did": document_id},
    ).scalar_one() == 1
    assert conn.execute(
        text("SELECT count(*) FROM reading.events WHERE document_id = :did"),
        {"did": document_id},
    ).scalar_one() >= 0


def test_repetition_and_group_order_helpers():
    from api.domains.reading.pipeline import FoldDraft, TokenDraft, _order_groups, detect_repetitions

    def token(ordinal: int, word: str) -> TokenDraft:
        return TokenDraft(
            ordinal=ordinal,
            sentence_ordinal=1,
            alignment_unit_id=uuid.uuid4(),
            word_occurrence_id=uuid.uuid4(),
            text=word,
            start_ms=ordinal * 100,
            end_ms=ordinal * 100 + 80,
        )

    tokens = [token(0, "very"), token(1, "very"), token(2, "good")]
    spans = detect_repetitions(tokens)
    assert spans == [(0, 1)]
    assert "repetition" in tokens[1].flags

    parent = FoldDraft("syntax:sentence:1", "syntax", "句子", "sentence", "annotate", [0, 1], 1)
    child = FoldDraft(
        "syntax:chunk:2",
        "syntax",
        "语块",
        "chunk",
        "annotate",
        [0],
        1,
        parent_key="syntax:sentence:1",
    )
    ordered = _order_groups([child, parent])
    assert [group.key for group in ordered] == ["syntax:sentence:1", "syntax:chunk:2"]
