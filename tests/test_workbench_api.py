"""Preview workbench slice API tests (P-01–P-08 backend contracts)."""

from __future__ import annotations

import json
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from tests.conftest import PLAIN_URL

MATERIAL_QUERY = """
    SELECT ci.id
    FROM core.content_items ci
    JOIN public.segments s ON s.id::text = ci.source_id
    WHERE ci.module = 'listening' AND ci.kind = 'segment'
    ORDER BY ci.created_at
    LIMIT 1
"""


def _material_id() -> str:
    with psycopg.connect(PLAIN_URL) as conn:
        row = conn.execute(MATERIAL_QUERY).fetchone()
    assert row, "workbench demo material missing"
    return str(row[0])


@pytest.fixture(autouse=True)
def clean_workbench() -> None:
    material_id = _material_id()
    with psycopg.connect(PLAIN_URL) as conn:
        conn.execute("DELETE FROM core.annotations WHERE material_content_item_uuid = %s", (material_id,))
        conn.execute("DELETE FROM core.personal_overlays WHERE material_content_item_uuid = %s", (material_id,))
        conn.execute(
            """
            DELETE FROM core.structure_segments
            WHERE content_version_id IN (
                SELECT id FROM core.content_versions
                WHERE content_item_uuid = %s AND kind = 'structure' AND version_no > 1
            )
            """,
            (material_id,),
        )
        conn.execute(
            """
            DELETE FROM core.content_versions
            WHERE content_item_uuid = %s AND kind = 'structure' AND version_no > 1
            """,
            (material_id,),
        )
        conn.execute(
            """
            UPDATE core.content_versions SET status = 'published'
            WHERE content_item_uuid = %s AND kind = 'structure' AND version_no = 1
            """,
            (material_id,),
        )
        conn.execute("DELETE FROM core.viewer_states WHERE material_content_item_uuid = %s", (material_id,))
        conn.commit()
    yield


@pytest.fixture()
def material(client) -> dict:
    response = client.get("/api/workbench/materials")
    assert response.status_code == 200
    materials = response.json()
    assert materials, "no demo material returned"
    return materials[0]


def _tree(client, material: dict, viewer: str, version_id: str | None = None) -> dict:
    query = f"?viewerId={viewer}"
    if version_id:
        query += f"&versionId={version_id}"
    response = client.get(f"/api/workbench/materials/{material['id']}/tree{query}")
    assert response.status_code == 200, response.text
    return response.json()


def _node(nodes: list[dict], uid: str) -> dict:
    match = next((node for node in nodes if node["uid"] == uid), None)
    assert match is not None
    return match


def test_p01_tree_is_branching_and_versioned(client, material):
    viewer = str(uuid4())
    tree = _tree(client, material, viewer)
    nodes = tree["nodes"]
    levels = {node["level"] for node in nodes}

    assert tree["version"]["versionNo"] == 1
    assert tree["isHistorical"] is False
    assert tree["version"]["demoStructure"] is True
    assert len(nodes) >= 1000
    assert {"material", "summary", "chapter", "paragraph", "sentence", "chunk", "word", "letter_cluster"} <= levels
    assert sum(node["level"] == "chapter" for node in nodes) == 4
    assert sum(node["level"] == "sentence" for node in nodes) == 66
    assert all(node["startMs"] is not None and node["endMs"] is not None for node in nodes)

    roots = [node for node in nodes if node["parentUid"] is None]
    assert len(roots) == 1 and roots[0]["level"] == "material"
    uids = {node["uid"] for node in nodes}
    assert all(node["parentUid"] in uids for node in nodes if node["parentUid"])

    letters = [node for node in nodes if node["level"] == "letter_cluster"]
    assert len(letters) == 15
    assert all(node["definitionRef"] and node["definition"] for node in letters)
    pin = letters[0]["definition"]
    assert pin["versionId"] == letters[0]["definitionRef"]
    assert pin["definition"]


def test_p03_p04_notes_and_masks_anchor_any_level(client, material):
    viewer = str(uuid4())
    tree = _tree(client, material, viewer)
    chunk = next(node for node in tree["nodes"] if node["level"] == "chunk")
    letter = next(node for node in tree["nodes"] if node["level"] == "letter_cluster")

    for node, body in ((chunk, "语块锚点"), (letter, "字母组合锚点")):
        response = client.post(
            "/api/workbench/annotations",
            json={
                "materialId": material["id"],
                "viewerId": viewer,
                "kind": "note",
                "body": body,
                "payload": {},
                "target": {
                    "segmentUid": node["uid"],
                    "level": node["level"],
                    "startMs": node["startMs"],
                    "endMs": node["endMs"],
                    "charStart": node["charStart"],
                    "charEnd": node["charEnd"],
                    "surface": node["text"],
                },
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["contentVersionId"] == tree["version"]["id"]

    assert client.post(
        "/api/workbench/annotations",
        json={
            "materialId": material["id"],
            "viewerId": viewer,
            "kind": "mask",
            "body": None,
            "payload": {},
            "target": {
                "segmentUid": chunk["uid"],
                "level": chunk["level"],
                "startMs": chunk["startMs"],
                "endMs": chunk["endMs"],
                "charStart": chunk["charStart"],
                "charEnd": chunk["charEnd"],
                "surface": chunk["text"],
            },
        },
    ).status_code == 201

    refreshed = _tree(client, material, viewer)
    assert _node(refreshed["nodes"], chunk["uid"])["noteCount"] == 1
    assert _node(refreshed["nodes"], chunk["uid"])["masked"] is True
    assert _node(refreshed["nodes"], letter["uid"])["noteCount"] == 1
    kinds = {annotation["kind"] for annotation in refreshed["annotations"]}
    assert {"note", "mask"} <= kinds
    assert all(not annotation["basedOnOldVersion"] for annotation in refreshed["annotations"])
    versions = {target["contentVersionId"] for annotation in refreshed["annotations"] for target in annotation["targets"]}
    assert versions == {tree["version"]["id"]}

    mask = next(annotation for annotation in refreshed["annotations"] if annotation["kind"] == "mask")
    response = client.delete(f"/api/workbench/annotations/{mask['id']}?viewerId={viewer}")
    assert response.status_code == 204
    assert _node(_tree(client, material, viewer)["nodes"], chunk["uid"])["masked"] is False


def test_p05_p06_viewer_state_roundtrip(client, material):
    viewer = str(uuid4())
    preview_viewport = {"cx": 1200.5, "cy": 800.25, "zoom": 1.6}
    learn_viewport = {"cx": 300, "cy": 400, "zoom": 0.8}
    payload = {
        "materialId": material["id"],
        "viewerId": viewer,
        "activeLens": "preview",
        "viewportByLens": {"preview": preview_viewport, "learn": learn_viewport},
        "selection": {
            "uid": _tree(client, material, viewer)["nodes"][1]["uid"],
            "level": "summary",
        },
        "playheadMs": 12345,
        "tracks": {"video": False, "audio": True, "text": True},
        "collapsedUids": ["collapsed-demo"],
    }
    response = client.put("/api/workbench/state", json=payload)
    assert response.status_code == 200 and response.json()["saved"] is True

    state = client.get(f"/api/workbench/state?materialId={material['id']}&viewerId={viewer}").json()
    assert state["saved"] is True
    assert state["activeLens"] == "preview"
    assert state["viewportByLens"] == payload["viewportByLens"]
    assert state["selection"] == payload["selection"]
    assert state["playheadMs"] == 12345
    assert state["tracks"] == payload["tracks"]
    assert state["collapsedUids"] == payload["collapsedUids"]

    default = client.get(f"/api/workbench/state?materialId={material['id']}&viewerId={uuid4()}").json()
    assert default["saved"] is False
    assert default["activeLens"] == "preview"
    assert default["tracks"] == {"video": True, "audio": True, "text": True}


@pytest.fixture()
def split_target(client, material):
    tree = _tree(client, material, str(uuid4()))
    sentence = next(node for node in tree["nodes"] if node["level"] == "sentence" and node["startMs"] > 60)
    children = sorted(
        (node for node in tree["nodes"] if node["parentUid"] == sentence["uid"] and node["level"] == "chunk"),
        key=lambda node: node["ordinal"],
    )
    assert len(children) >= 2
    return tree, sentence, children


def test_p07_personal_split_merge_export_delete(client, material, split_target, conn):
    tree, sentence, children = split_target
    viewer = str(uuid4())
    before = conn.execute(
        text("SELECT count(*) FROM core.structure_segments WHERE content_version_id = :vid"),
        {"vid": tree["version"]["id"]},
    ).scalar_one()
    canonical = conn.execute(
        text(
            "SELECT segment_uid, parent_uid, text_surface FROM core.structure_segments "
            "WHERE content_version_id = :vid AND segment_uid = :uid"
        ),
        {"vid": tree["version"]["id"], "uid": sentence["uid"]},
    ).fetchone()

    response = client.post(
        "/api/workbench/overlays/split",
        json={
            "materialId": material["id"],
            "viewerId": viewer,
            "parentUid": sentence["uid"],
            "boundaryMs": children[0]["endMs"],
        },
    )
    assert response.status_code == 201, response.text
    overlay = response.json()
    assert overlay["origin"] == "personal"
    assert overlay["status"] == "draft"
    assert overlay["baseVersionId"] == tree["version"]["id"]
    assert "text" not in json.dumps(overlay["proposedChange"]).lower()

    split_tree = _tree(client, material, viewer)
    virtual = [node for node in split_tree["nodes"] if node["virtual"]]
    assert len(virtual) == 2
    assert all(node["overlayId"] == overlay["id"] for node in virtual)
    assert len(split_tree["nodes"]) == before + 2
    assert _node(split_tree["nodes"], sentence["uid"])["text"] == sentence["text"]

    after = conn.execute(
        text(
            "SELECT segment_uid, parent_uid, text_surface FROM core.structure_segments "
            "WHERE content_version_id = :vid AND segment_uid = :uid"
        ),
        {"vid": tree["version"]["id"], "uid": sentence["uid"]},
    ).fetchone()
    assert after == canonical
    assert conn.execute(
        text("SELECT count(*) FROM core.structure_segments WHERE content_version_id = :vid"),
        {"vid": tree["version"]["id"]},
    ).scalar_one() == before

    exported = client.get(
        f"/api/workbench/overlays/export?materialId={material['id']}&viewerId={viewer}"
    ).json()
    assert exported["schema"] == "langlab.workbench.personal-overlay.v1"
    assert [item["id"] for item in exported["overlays"]] == [overlay["id"]]
    assert "text_surface" not in json.dumps(exported).lower()

    deleted = client.delete(f"/api/workbench/overlays/{overlay['id']}?viewerId={viewer}")
    assert deleted.status_code == 204
    restored = _tree(client, material, viewer)
    assert not [node for node in restored["nodes"] if node["virtual"]]
    assert len(restored["nodes"]) == before
    assert not restored["overlays"]

    siblings = sorted(
        (node for node in restored["nodes"] if node["parentUid"] == sentence["uid"] and node["level"] == "chunk"),
        key=lambda node: node["ordinal"],
    )
    merged = client.post(
        "/api/workbench/overlays/merge",
        json={
            "materialId": material["id"],
            "viewerId": viewer,
            "memberUids": [siblings[0]["uid"], siblings[1]["uid"]],
        },
    )
    assert merged.status_code == 201, merged.text
    merge_tree = _tree(client, material, viewer)
    merged_virtual = [node for node in merge_tree["nodes"] if node["virtual"]]
    assert len(merged_virtual) == 1
    assert merged_virtual[0]["label"] == "个人合并"
    assert conn.execute(
        text("SELECT count(*) FROM core.structure_segments WHERE content_version_id = :vid"),
        {"vid": tree["version"]["id"]},
    ).scalar_one() == before
    assert client.delete(
        f"/api/workbench/overlays/{merged.json()['id']}?viewerId={viewer}"
    ).status_code == 204
    assert not [node for node in _tree(client, material, viewer)["nodes"] if node["virtual"]]


def test_p08_canonical_upgrade_keeps_old_references(client, material, split_target):
    tree, sentence, children = split_target
    viewer = str(uuid4())
    chunk = children[0]
    assert client.post(
        "/api/workbench/annotations",
        json={
            "materialId": material["id"],
            "viewerId": viewer,
            "kind": "note",
            "body": "v1 旧笔记",
            "payload": {},
            "target": {
                "segmentUid": chunk["uid"],
                "level": chunk["level"],
                "startMs": chunk["startMs"],
                "endMs": chunk["endMs"],
                "charStart": chunk["charStart"],
                "charEnd": chunk["charEnd"],
                "surface": chunk["text"],
            },
        },
    ).status_code == 201
    split = client.post(
        "/api/workbench/overlays/split",
        json={
            "materialId": material["id"],
            "viewerId": viewer,
            "parentUid": sentence["uid"],
            "boundaryMs": children[0]["endMs"],
        },
    )
    assert split.status_code == 201

    upgraded = client.post(f"/api/workbench/materials/{material['id']}/simulate-version")
    assert upgraded.status_code == 200
    v2_id = upgraded.json()["versionId"]
    assert upgraded.json()["versionNo"] == 2

    v2 = _tree(client, material, viewer)
    assert v2["version"]["id"] == v2_id
    assert v2["currentVersionNo"] == 2 and v2["isHistorical"] is False
    assert not [node for node in v2["nodes"] if node["virtual"]]
    note = next(annotation for annotation in v2["annotations"] if annotation["kind"] == "note")
    assert note["basedOnOldVersion"] is True
    assert note["targets"][0]["contentVersionId"] == tree["version"]["id"]
    overlay = next(item for item in v2["overlays"] if item["kind"] == "structure_edit")
    assert overlay["basedOnOldVersion"] is True
    assert overlay["active"] is False
    assert overlay["baseVersionId"] == tree["version"]["id"]
    assert "text" not in json.dumps(overlay["proposedChange"]).lower()

    v1 = _tree(client, material, viewer, tree["version"]["id"])
    assert v1["isHistorical"] is True
    assert len([node for node in v1["nodes"] if node["virtual"]]) == 2
    v1_note = next(annotation for annotation in v1["annotations"] if annotation["kind"] == "note")
    assert v1_note["basedOnOldVersion"] is False
    v1_overlay = next(item for item in v1["overlays"] if item["kind"] == "structure_edit")
    assert v1_overlay["active"] is True and v1_overlay["basedOnOldVersion"] is False

    assert client.delete(f"/api/workbench/overlays/{split.json()['id']}?viewerId={viewer}").status_code == 204
    v2_after = _tree(client, material, viewer)
    assert not v2_after["overlays"]


def test_events_dual_write(client, material):
    viewer = str(uuid4())
    client_event_id = f"test-{uuid4().hex}"
    response = client.post(
        "/api/workbench/events",
        json={
            "materialId": material["id"],
            "viewerId": viewer,
            "versionId": material["versionId"],
            "lens": "preview",
            "eventType": "workbench_open",
            "payload": {"source": "pytest"},
            "clientEventId": client_event_id,
        },
    )
    assert response.status_code == 202, response.text
    with psycopg.connect(PLAIN_URL) as conn:
        row = conn.execute(
            """
            SELECT module_id, content_item_id, content_item_uuid, content_version_id, lens, payload
            FROM core.activity_events WHERE client_event_id = %s
            """,
            (client_event_id,),
        ).fetchone()
    assert row is not None
    assert row[0] == "workbench"
    assert str(row[2]) == material["id"]
    assert row[3] is not None
    assert row[4] == "preview"
    assert row[5] == {"source": "pytest"}


def test_lazy_tree_depth_and_on_demand_endpoints(client, material):
    viewer = str(uuid4())
    base = f"/api/workbench/materials/{material['id']}"
    response = client.get(f"{base}/tree?depth=4&viewerId={viewer}")
    assert response.status_code == 200, response.text
    tree = response.json()
    levels = {node["level"] for node in tree["nodes"]}
    assert tree["depth"] == 4
    assert tree["loadedCount"] == len(tree["nodes"])
    assert tree["loadedCount"] < tree["totalCount"]
    assert levels <= {"material", "summary", "chapter", "paragraph", "sentence", "chunk"}
    assert "word" not in levels and "letter_cluster" not in levels
    assert tree["levelCounts"]["word"] > 0
    assert all(node["childCount"] >= 0 for node in tree["nodes"])

    sentence = next(node for node in tree["nodes"] if node["level"] == "sentence")
    children = client.get(
        f"{base}/children?parentUid={sentence['uid']}&viewerId={viewer}"
    )
    assert children.status_code == 200, children.text
    chunk_nodes = children.json()["nodes"]
    assert chunk_nodes and all(node["level"] == "chunk" for node in chunk_nodes)
    assert all(node["parentUid"] == sentence["uid"] for node in chunk_nodes)
    assert all(node["childCount"] > 0 and node["hasChildren"] for node in chunk_nodes)

    words = client.get(f"{base}/nodes?level=word&parentUid={sentence['uid']}&viewerId={viewer}")
    assert words.status_code == 200, words.text
    word_nodes = words.json()["nodes"]
    assert word_nodes and all(node["level"] == "word" for node in word_nodes)
    assert client.get(f"{base}/nodes?level=nope&viewerId={viewer}").status_code == 400

    word = word_nodes[0]
    node = client.get(f"{base}/node?uid={word['uid']}&viewerId={viewer}")
    assert node.status_code == 200, node.text
    payload = node.json()
    assert payload["node"]["uid"] == word["uid"]
    assert [item["level"] for item in payload["path"]] == [
        "material",
        "chapter",
        "paragraph",
        "sentence",
        "chunk",
    ]
    assert client.get(f"{base}/node?uid={uuid4()}&viewerId={viewer}").status_code == 404


def test_transcript_tokens_cover_words_with_sentence_anchor(client, material):
    viewer = str(uuid4())
    response = client.get(
        f"/api/workbench/materials/{material['id']}/transcript?viewerId={viewer}"
    )
    assert response.status_code == 200, response.text
    tokens = response.json()["tokens"]
    assert tokens
    assert all(
        token["uid"] and token["sentenceUid"] and token["text"] and token["startMs"] <= token["endMs"]
        for token in tokens
    )
    assert len({token["uid"] for token in tokens}) == len(tokens)
    assert all(token["charStart"] <= token["charEnd"] for token in tokens)


def test_learn_state_roundtrip_and_limits(client, material):
    viewer = str(uuid4())
    tree = _tree(client, material, viewer)
    sentence = next(node for node in tree["nodes"] if node["level"] == "sentence")
    word = next(node for node in tree["nodes"] if node["level"] == "word")
    body = {
        "materialId": material["id"],
        "viewerId": viewer,
        "activeLens": "learn",
        "viewportByLens": {"learn": {"x": 10, "y": 20, "zoom": 1.2}},
        "selection": {"uid": sentence["uid"], "level": "sentence"},
        "playheadMs": sentence["startMs"],
        "tracks": {"video": False, "audio": True, "text": True},
        "collapsedUids": [],
        "startIntent": {
            "uid": sentence["uid"],
            "level": "sentence",
            "startMs": sentence["startMs"],
            "label": sentence["text"],
        },
        "learningState": {
            "goal": {"listenTarget": 3, "markTarget": 5},
            "listen": 2,
            "markedWordUids": [word["uid"]],
            "completed": False,
        },
        "rate": 0.75,
    }
    assert client.put("/api/workbench/state", json=body).status_code == 200
    state = client.get(
        f"/api/workbench/state?materialId={material['id']}&viewerId={viewer}"
    ).json()
    assert state["activeLens"] == "learn"
    assert state["startIntent"]["uid"] == sentence["uid"]
    assert state["learningState"]["listen"] == 2
    assert state["learningState"]["markedWordUids"] == [word["uid"]]
    assert state["rate"] == pytest.approx(0.75)

    too_fast = {**body, "rate": 2.5}
    assert client.put("/api/workbench/state", json=too_fast).status_code == 422


def test_learn_events_are_accepted_and_audited(client, material):
    viewer = str(uuid4())
    for event_type, payload in (
        ("start_intent_set", {"uid": material["id"], "startMs": 1200}),
        ("feedback_light", {"uid": material["id"], "value": "too_hard"}),
        ("ai_question", {"uid": material["id"], "charCount": 12}),
        ("learning_goal_updated", {"listenTarget": 3, "markTarget": 5}),
        ("learning_progress", {"listen": 1, "marked": 1}),
        ("learning_completed", {"listen": 3, "marked": 5}),
    ):
        client_event_id = f"test-{event_type}-{uuid4().hex[:10]}"
        response = client.post(
            "/api/workbench/events",
            json={
                "materialId": material["id"],
                "viewerId": viewer,
                "versionId": material["versionId"],
                "lens": "learn",
                "eventType": event_type,
                "payload": payload,
                "clientEventId": client_event_id,
            },
        )
        assert response.status_code == 202, response.text
        with psycopg.connect(PLAIN_URL) as conn:
            row = conn.execute(
                "SELECT lens, payload FROM core.activity_events WHERE client_event_id = %s",
                (client_event_id,),
            ).fetchone()
        assert row is not None and row[0] == "learn"
        stored = json.loads(row[1]) if isinstance(row[1], str) else row[1]
        assert stored == payload

    invalid = client.post(
        "/api/workbench/events",
        json={
            "materialId": material["id"],
            "viewerId": viewer,
            "lens": "learn",
            "eventType": "made_up_event",
            "payload": {},
        },
    )
    assert invalid.status_code == 400
