"""Workbench API tests: Cut 0+1 invariants plus Cut 2 structure/flow data."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from uuid import uuid4

import api.workbench as workbench_api
import psycopg
import pytest
from api.workbench_versions import resolve_version
from tests.conftest import PLAIN_URL

MATERIAL_QUERY = """
    SELECT ci.id
    FROM core.content_items ci
    JOIN public.segments s ON s.id::text = ci.source_id
    WHERE ci.module = 'listening' AND ci.kind = 'segment'
    ORDER BY ci.created_at
    LIMIT 1
"""

SEED_VERSION_QUERY = """
    SELECT id, version_no FROM core.content_versions
    WHERE content_item_uuid = %s AND kind = 'structure'
      AND payload->>'schema_version' = 'workbench-cut-2-v1'
    ORDER BY version_no
    LIMIT 1
"""


def _material_id() -> str:
    with psycopg.connect(PLAIN_URL) as conn:
        row = conn.execute(MATERIAL_QUERY).fetchone()
    assert row, "workbench demo material missing"
    return str(row[0])


def _seed_version(material_id: str) -> tuple[str, int]:
    with psycopg.connect(PLAIN_URL) as conn:
        row = conn.execute(SEED_VERSION_QUERY, (material_id,)).fetchone()
    assert row, "seed structure version missing"
    return str(row[0]), int(row[1])


@pytest.fixture(autouse=True)
def clean_workbench() -> None:
    material_id = _material_id()
    seed_id, seed_no = _seed_version(material_id)
    with psycopg.connect(PLAIN_URL) as conn:
        conn.execute("DELETE FROM core.annotations WHERE material_content_item_uuid = %s", (material_id,))
        conn.execute("DELETE FROM core.personal_overlays WHERE material_content_item_uuid = %s", (material_id,))
        conn.execute(
            """
            INSERT INTO core.published_pointers
                (content_item_uuid, kind, language, content_version_id, published_at)
            VALUES (%s, 'structure', 'en', %s, now())
            ON CONFLICT (content_item_uuid, kind, language) DO UPDATE SET
                content_version_id = EXCLUDED.content_version_id,
                published_at = EXCLUDED.published_at
            """,
            (material_id, seed_id),
        )
        conn.execute(
            """
            DELETE FROM core.structure_segments
            WHERE content_version_id IN (
                SELECT id FROM core.content_versions
                WHERE content_item_uuid = %s AND kind = 'structure' AND version_no > %s
            )
            """,
            (material_id, seed_no),
        )
        conn.execute(
            """
            DELETE FROM core.content_versions
            WHERE content_item_uuid = %s AND kind = 'structure' AND version_no > %s
            """,
            (material_id, seed_no),
        )
        conn.execute(
            """
            UPDATE core.content_versions SET status = 'published'
            WHERE id = %s
            """,
            (seed_id,),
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


def _tree(client, material: dict, viewer: str, version_id: str | None = None, **extra) -> dict:
    params = {"viewerId": viewer, **extra}
    if version_id:
        params["versionId"] = version_id
    response = client.get(f"/api/workbench/materials/{material['id']}/tree", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _node(nodes: list[dict], uid: str) -> dict:
    match = next((node for node in nodes if node["uid"] == uid), None)
    assert match is not None
    return match


def test_d01_canonical_structure_invariants(client, material):
    viewer = str(uuid4())
    tree = _tree(client, material, viewer)
    nodes = tree["nodes"]
    counts = Counter(node["level"] for node in nodes)

    assert tree["demo"] is True
    assert tree["version"]["demoStructure"] is True
    assert tree["stale"] is False
    assert tree["isHistorical"] is False
    assert counts["chapter"] == 2
    assert counts["paragraph"] == 4
    assert counts["sentence"] == 66
    assert counts["chunk"] == 210
    assert counts["word"] == 701
    assert counts["morpheme"] == 18
    assert counts["letter_cluster"] == 10
    assert counts["material"] == 1
    assert counts["summary"] == 0  # summary is version payload, derived read-only

    roots = [node for node in nodes if node["parentUid"] is None]
    assert len(roots) == 1 and roots[0]["level"] == "material"

    allowed = {
        "material": {"chapter"},
        "chapter": {"paragraph"},
        "paragraph": {"sentence"},
        "sentence": {"chunk"},
        "chunk": {"word"},
        "word": {"morpheme", "letter_cluster"},
    }
    by_uid = {node["uid"]: node for node in nodes}
    for node in nodes:
        if node["parentUid"] is None:
            continue
        parent = by_uid[node["parentUid"]]
        assert node["level"] in allowed[parent["level"]], (parent["level"], node["level"])
        assert parent["startMs"] <= node["startMs"] <= node["endMs"] <= parent["endMs"]

    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for node in nodes:
        groups[(node["parentUid"] or "", node["level"])].append(node)
    for (_, level), siblings in groups.items():
        ordered = sorted(siblings, key=lambda item: item["ordinal"])
        assert [item["ordinal"] for item in ordered] == list(range(ordered[0]["ordinal"], ordered[0]["ordinal"] + len(ordered)))
        if level in {"morpheme", "letter_cluster"}:
            continue
        for left, right in zip(ordered, ordered[1:], strict=False):
            assert left["endMs"] <= right["startMs"], (level, left["ordinal"], right["ordinal"])

    l4 = [node for node in nodes if node["level"] in {"morpheme", "letter_cluster"}]
    assert all(node["definitionRef"] and node["definition"] for node in l4)
    assert all(node["definition"]["versionId"] == node["definitionRef"] for node in l4)
    assert all(node["definition"]["published"] is True for node in l4)
    axes = {node["metadata"].get("axis") for node in l4}
    assert axes == {"morpheme", "letter_cluster"}
    assert {node["level"] for node in l4 if node["metadata"].get("axis") == "morpheme"} == {"morpheme"}
    assert {node["level"] for node in l4 if node["metadata"].get("axis") == "letter_cluster"} == {"letter_cluster"}


def test_l4_endpoint_returns_two_axes_without_word_list(client, material):
    base = f"/api/workbench/materials/{material['id']}"
    response = client.get(f"{base}/l4", params={"content_version": material["versionId"]})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["content_version"] == material["versionId"]
    assert payload["stale"] is False
    assert len(payload["occurrences"]) == 28
    assert {item["axis"] for item in payload["occurrences"]} == {"morpheme", "letter_cluster"}
    assert all(item["definitionRef"] == item["knowledgeEntryVersionId"] for item in payload["occurrences"])
    assert all(item["pinned"] is True and item["definition"] for item in payload["occurrences"])

    morpheme_word = next(item["wordUid"] for item in payload["occurrences"] if item["axis"] == "morpheme")
    filtered = client.get(f"{base}/l4", params={"word_uid": morpheme_word, "axis": "morpheme"}).json()
    assert filtered["occurrences"]
    assert all(item["wordUid"] == morpheme_word and item["axis"] == "morpheme" for item in filtered["occurrences"])
    assert client.get(f"{base}/l4", params={"axis": "nope"}).status_code == 400


def test_transcript_window_speakers_and_version_echo(client, material):
    viewer = str(uuid4())
    base = f"/api/workbench/materials/{material['id']}/transcript"
    response = client.get(
        base,
        params={
            "viewerId": viewer,
            "content_version": material["versionId"],
            "selection_token": 42,
            "from_ms": 0,
            "to_ms": 30000,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["content_version"] == material["versionId"]
    assert payload["selection_token"] == 42
    assert payload["stale"] is False
    assert payload["tokens"] and payload["sentences"]
    assert all(token["startMs"] <= token["endMs"] for token in payload["tokens"])
    assert all(payload["from_ms"] <= token["startMs"] <= payload["to_ms"] for token in payload["tokens"])
    assert all(sentence["tokens"] for sentence in payload["sentences"])
    assert {sentence["speaker_id"] for sentence in payload["sentences"]} <= {"ksenia", "nick"}
    assert {speaker["id"] for speaker in payload["speakers"]} == {"ksenia", "nick"}
    assert all(sentence["startMs"] <= sentence["endMs"] for sentence in payload["sentences"])

    narrow = client.get(base, params={"from_ms": 30000, "to_ms": 31000}).json()
    assert narrow["tokens"]
    assert all(token["endMs"] >= 30000 and token["startMs"] <= 31000 for token in narrow["tokens"])


def test_d02_d03_personal_split_merge_ranges_warnings_and_no_text_copy(client, material):
    viewer = str(uuid4())
    tree = _tree(client, material, viewer)
    paragraph = next(node for node in tree["nodes"] if node["level"] == "paragraph")
    sentences = sorted(
        (node for node in tree["nodes"] if node["parentUid"] == paragraph["uid"]),
        key=lambda node: node["ordinal"],
    )
    assert len(sentences) >= 2
    boundary = sentences[0]["endMs"]

    split = client.post(
        "/api/workbench/overlays/split",
        json={
            "materialId": material["id"],
            "viewerId": viewer,
            "parentUid": paragraph["uid"],
            "boundaryMs": boundary,
        },
    )
    assert split.status_code == 201, split.text
    overlay = split.json()
    assert "text" not in json.dumps(overlay["proposedChange"]).lower()

    split_tree = _tree(client, material, viewer)
    virtual = sorted(
        (node for node in split_tree["nodes"] if node["virtual"] and node["level"] == "paragraph"),
        key=lambda node: node["ordinal"],
    )
    assert len(virtual) == 2
    assert virtual[0]["startMs"] == paragraph["startMs"] and virtual[0]["endMs"] == boundary
    assert virtual[1]["startMs"] == boundary and virtual[1]["endMs"] == paragraph["endMs"]
    assert all(node["text"] is None and node["memberUids"] for node in virtual)
    assert all(node["overlayId"] == overlay["id"] for node in virtual)
    assert split_tree["warnings"], "personal split should surface gap/overlap warnings"
    warning = split_tree["warnings"][0]
    assert warning["code"] in {"gap", "overlap"}
    assert warning["overlayId"] == overlay["id"]
    assert warning["fromMs"] < warning["toMs"]

    merge_targets = sorted(
        (node for node in split_tree["nodes"] if node["parentUid"] == virtual[0]["uid"]),
        key=lambda node: node["ordinal"],
    )
    if len(merge_targets) >= 2:
        assert merge_targets[0]["ordinal"] + 1 == merge_targets[1]["ordinal"]
        merged = client.post(
            "/api/workbench/overlays/merge",
            json={
                "materialId": material["id"],
                "viewerId": viewer,
                "memberUids": [merge_targets[0]["uid"], merge_targets[1]["uid"]],
            },
        )
        assert merged.status_code == 201, merged.text
        merged_tree = _tree(client, material, viewer)
        merged_virtual = next(
            node
            for node in merged_tree["nodes"]
            if node["virtual"] and node["overlayId"] == merged.json()["id"]
        )
        assert merged_virtual["text"] is None
        assert merged_virtual["startMs"] == min(item["startMs"] for item in merge_targets[:2])
        assert merged_virtual["endMs"] == max(item["endMs"] for item in merge_targets[:2])
        assert merged_virtual["memberUids"] == [item["uid"] for item in merge_targets[:2]]

    exported = client.get(
        f"/api/workbench/overlays/export?materialId={material['id']}&viewerId={viewer}"
    ).json()
    assert "text" not in json.dumps(exported).lower()
    with psycopg.connect(PLAIN_URL) as conn:
        count = conn.execute(
            "SELECT count(*) FROM core.structure_segments WHERE content_version_id = %s",
            (tree["version"]["id"],),
        ).fetchone()[0]
    assert count == 1012


def test_d04_version_resolver_and_stale_reads(client, material):
    current = resolve_version("v2", expected_version_id="v1", available_version_ids={"v1", "v2"})
    assert current.content_version_id == "v1"
    assert current.stale is True and current.missing is False
    assert current.reason == "version_moved"

    missing = resolve_version("v2", expected_version_id="v0", available_version_ids={"v1", "v2"})
    assert missing.content_version_id == "v2"
    assert missing.stale is True and missing.missing is True

    requested_missing = resolve_version("v2", requested_version_id="v0")
    assert requested_missing.content_version_id is None and requested_missing.missing is True
    assert resolve_version("v2").stale is False

    viewer = str(uuid4())
    tree = _tree(client, material, viewer)
    chunk = next(node for node in tree["nodes"] if node["level"] == "chunk")
    annotation = client.post(
        "/api/workbench/annotations",
        json={
            "materialId": material["id"],
            "viewerId": viewer,
            "kind": "note",
            "body": "v1 note",
            "contentVersionId": tree["version"]["id"],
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
    )
    assert annotation.status_code == 201, annotation.text

    upgraded = client.post(f"/api/workbench/materials/{material['id']}/simulate-version")
    assert upgraded.status_code == 200, upgraded.text
    new_version_id = upgraded.json()["versionId"]
    assert upgraded.json()["versionNo"] > tree["version"]["versionNo"]

    current_tree = _tree(client, material, viewer)
    assert current_tree["version"]["id"] == new_version_id
    note = next(item for item in current_tree["annotations"] if item["kind"] == "note")
    assert note["basedOnOldVersion"] is True
    assert note["contentVersionId"] == tree["version"]["id"]

    stale = _tree(client, material, viewer, **{"content_version": tree["version"]["id"]})
    assert stale["version"]["id"] == tree["version"]["id"]
    assert stale["stale"] is True
    assert stale["isHistorical"] is True

    unknown = _tree(client, material, viewer, **{"content_version": str(uuid4())})
    assert unknown["stale"] is True
    assert unknown["version"]["id"] == new_version_id


def test_annotations_require_content_version(client, material):
    viewer = str(uuid4())
    tree = _tree(client, material, viewer)
    chunk = next(node for node in tree["nodes"] if node["level"] == "chunk")
    target = {
        "segmentUid": chunk["uid"],
        "level": chunk["level"],
        "startMs": chunk["startMs"],
        "endMs": chunk["endMs"],
        "charStart": chunk["charStart"],
        "charEnd": chunk["charEnd"],
        "surface": chunk["text"],
    }
    base = {"materialId": material["id"], "viewerId": viewer, "kind": "note", "body": "x", "target": target}
    missing = client.post("/api/workbench/annotations", json=base)
    assert missing.status_code == 422
    assert missing.json()["error"]["message"]["error"]["code"] == "missing_content_version"

    conflict = client.post(
        "/api/workbench/annotations",
        json={**base, "contentVersionId": str(uuid4())},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["message"]["error"]["code"] == "content_version_conflict"

    gone = client.post(
        "/api/workbench/annotations",
        json={
            **base,
            "contentVersionId": tree["version"]["id"],
            "target": {**target, "segmentUid": str(uuid4())},
        },
    )
    assert gone.status_code == 410

    ok = client.post(
        "/api/workbench/annotations",
        json={**base, "contentVersionId": tree["version"]["id"]},
    )
    assert ok.status_code == 201
    assert ok.json()["content_version"] == tree["version"]["id"]
    listed = client.get(
        f"/api/workbench/materials/{material['id']}/annotations", params={"viewerId": viewer}
    ).json()
    assert listed["content_version"] == tree["version"]["id"]
    assert [item["kind"] for item in listed["annotations"]] == ["note"]


def test_viewer_state_separates_zoom_focus_and_viewport_by_lens(client, material):
    viewer = str(uuid4())
    base = f"/api/workbench/materials/{material['id']}/viewer-state"
    tree = _tree(client, material, viewer)
    focus = next(node for node in tree["nodes"] if node["level"] == "sentence")

    empty = client.get(base, params={"viewerId": viewer})
    assert empty.status_code == 200
    assert empty.json()["saved"] is False
    assert empty.json()["state"]["overlayMode"] == "hidden"

    preview_viewport = {"cx": 10, "cy": 20, "zoom": 1.5}
    put = client.put(
        base,
        json={
            "viewerId": viewer,
            "lens": "preview",
            "overlayMode": "pinned",
            "zoomLevel": "L3",
            "expandedNodeIds": [focus["uid"]],
            "focusNodeId": focus["uid"],
            "selection": {"targetIds": [focus["uid"]], "contentVersionId": tree["version"]["id"]},
            "playheadMs": 4321,
            "follow": False,
            "panel": {"inspectorOpen": True, "activeTab": "l4"},
            "viewport": preview_viewport,
        },
    )
    assert put.status_code == 200, put.text

    state = client.get(base, params={"viewerId": viewer}).json()
    assert state["state"]["overlayMode"] == "pinned"
    assert state["state"]["zoomLevel"] == "L3"
    assert state["state"]["expandedNodeIds"] == [focus["uid"]]
    assert state["state"]["focusNodeId"] == focus["uid"]
    assert state["state"]["playheadMs"] == 4321
    assert state["state"]["follow"] is False
    assert state["state"]["panel"]["activeTab"] == "l4"
    assert state["state"]["viewport"] == preview_viewport
    assert state["state"]["layout"] == {"splitPct": 45}
    assert state["state"]["subtitleMode"] == "flow"
    assert state["state"]["showTranslation"] is False
    assert state["state"]["captionPlacement"] == "overlay"
    assert state["state"]["timingCalibration"] == {"offsetMs": 0, "scale": 1}
    assert state["state"]["mediaSource"] == "video"
    assert state["content_version"] == tree["version"]["id"]

    learn_viewport = {"cx": 500, "cy": 600, "zoom": 0.7}
    assert client.put(
        base,
        json={
            "viewerId": viewer,
            "lens": "learn",
            "overlayMode": "peek",
            "zoomLevel": "L1",
            "expandedNodeIds": [],
            "focusNodeId": None,
            "selection": None,
            "playheadMs": 99,
            "follow": True,
            "panel": {"inspectorOpen": False, "activeTab": "object"},
            "viewport": learn_viewport,
        },
    ).status_code == 200

    preview = client.get(base, params={"viewerId": viewer, "lens": "preview"}).json()
    learn = client.get(base, params={"viewerId": viewer, "lens": "learn"}).json()
    assert preview["state"]["zoomLevel"] == "L3" and preview["state"]["viewport"] == preview_viewport
    assert learn["state"]["zoomLevel"] == "L1" and learn["state"]["viewport"] == learn_viewport
    assert preview["state"]["overlayMode"] == "pinned"
    assert learn["state"]["overlayMode"] == "peek"


def test_cut2_tree_has_eight_levels_summary_attachments_and_inherited_l4(client, material):
    viewer = str(uuid4())
    tree = _tree(client, material, viewer, depth=6)
    nodes = tree["nodes"]
    levels = {node["level"] for node in nodes}
    assert levels == {
        "material",
        "chapter",
        "paragraph",
        "sentence",
        "chunk",
        "word",
        "morpheme",
        "letter_cluster",
    }
    assert "summary" not in levels

    timing_sources = {
        "own",
        "asr",
        "forced_alignment",
        "seed_interpolated",
        "inherited",
        "unknown",
    }
    assert all(node["timingSource"] in timing_sources for node in nodes)
    by_uid = {node["uid"]: node for node in nodes}
    l4 = [node for node in nodes if node["level"] in {"morpheme", "letter_cluster"}]
    assert {node["level"] for node in l4} == {"morpheme", "letter_cluster"}
    for node in l4:
        parent = by_uid[node["parentUid"]]
        assert parent["level"] == "word"
        assert node["timingSource"] == "inherited"
        assert node["startMs"] == parent["startMs"]
        assert node["endMs"] == parent["endMs"]

    summaries = tree["summaries"]
    assert summaries
    material_node = next(node for node in nodes if node["level"] == "material")
    material_summary = next(item for item in summaries if item["scope"] == "material")
    assert material_summary["scopeUid"] == material_node["uid"]
    assert material_summary["contentVersionId"] == tree["version"]["id"]
    assert material_summary["derived"] is True
    assert material_summary["source"] in {"seed", "human", "ai"}
    assert material_summary["body"].strip()
    assert "startMs" not in material_summary and "endMs" not in material_summary
    for item in summaries:
        scope_node = by_uid[item["scopeUid"]]
        assert scope_node["level"] == item["scope"]
    assert len({item["scopeUid"] for item in summaries}) == len(summaries)

    invalid = client.get(
        f"/api/workbench/materials/{material['id']}/nodes",
        params={"level": "summary", "viewerId": viewer},
    )
    assert invalid.status_code == 400
    assert invalid.json()["error"]["message"] == "unknown level"


def test_cut2_l4_endpoint_marks_both_axes_inherited(client, material):
    response = client.get(
        f"/api/workbench/materials/{material['id']}/l4",
        params={"content_version": material["versionId"]},
    )
    assert response.status_code == 200, response.text
    records = response.json()["occurrences"]
    assert {item["axis"] for item in records} == {"morpheme", "letter_cluster"}
    assert all(item["timingSource"] == "inherited" for item in records)
    assert all(item["wordUid"] and item["wordText"] for item in records)


def test_cut2_transcript_timing_sources_and_summaries_do_not_leak_into_sentences(client, material):
    transcript = client.get(
        f"/api/workbench/materials/{material['id']}/transcript",
        params={"content_version": material["versionId"]},
    )
    assert transcript.status_code == 200, transcript.text
    payload = transcript.json()
    tokens = payload["tokens"]
    assert tokens
    allowed = {
        "own",
        "asr",
        "forced_alignment",
        "seed_interpolated",
        "inherited",
        "unknown",
    }
    assert all(token["timingSource"] in allowed for token in tokens)
    assert all(isinstance(token["interpolated"], bool) for token in tokens)
    interpolated = [token for token in tokens if token["interpolated"]]
    with psycopg.connect(PLAIN_URL) as conn:
        expected = conn.execute(
            """
            SELECT count(*)
            FROM public.word_occurrences wo
            JOIN public.utterances u ON u.id = wo.utterance_id
            JOIN public.segments s ON s.id = u.segment_id
            JOIN core.content_items ci ON ci.source_id = s.id::text
            WHERE ci.id = %s::uuid AND wo.is_uncertain
            """,
            (material["id"],),
        ).fetchone()[0]
    assert len(interpolated) == expected
    assert all(token["timingSource"] == "seed_interpolated" for token in interpolated)
    assert all(token["startMs"] is not None and token["endMs"] is not None for token in interpolated)
    with psycopg.connect(PLAIN_URL) as conn:
        version_payload = conn.execute(
            "SELECT payload FROM core.content_versions WHERE id = %s",
            (material["versionId"],),
        ).fetchone()[0]
    translations = (version_payload or {}).get("translations") or {}
    for sentence in payload["sentences"]:
        assert sentence["translationZh"] == translations.get(sentence["uid"])
        assert all(token["sentenceUid"] == sentence["uid"] for token in sentence["tokens"])


def test_cut2_display_cues_are_sentence_level_and_real(client, material):
    response = client.get(
        f"/api/workbench/materials/{material['id']}/display-cues",
        params={"content_version": material["versionId"]},
    )
    assert response.status_code == 200, response.text
    cues = response.json()["cues"]
    assert len(cues) == 66
    seen: set[str] = set()
    for cue in cues:
        assert cue["sentenceUid"] not in seen
        seen.add(cue["sentenceUid"])
        assert cue["startMs"] < cue["endMs"]
        assert 1 <= len(cue["lines"]) <= 2
        assert len(cue["charRanges"]) == len(cue["lines"])
        assert all(line.strip() for line in cue["lines"])
        assert all(0 <= item["start"] < item["end"] for item in cue["charRanges"])


def test_cut2_viewer_state_round_trip_and_validation(client, material):
    viewer = str(uuid4())
    base = f"/api/workbench/materials/{material['id']}/viewer-state"
    tree = _tree(client, material, viewer)
    burned_in = tree["material"]["media"]["captionsBurnedIn"]

    put = client.put(
        base,
        json={
            "viewerId": viewer,
            "lens": "learn",
            "layout": {"splitPct": 58},
            "subtitleMode": "app",
            "showTranslation": True,
            "captionPlacement": "below",
            "timingCalibration": {"offsetMs": 120, "scale": 1.01},
            "mediaSource": "audio",
        },
    )
    assert put.status_code == 200, put.text
    state = client.get(base, params={"viewerId": viewer, "lens": "learn"}).json()["state"]
    assert state["layout"] == {"splitPct": 58}
    assert state["subtitleMode"] == "flow"
    assert state["showTranslation"] is True
    assert state["captionPlacement"] == "below"
    assert state["timingCalibration"] == {"offsetMs": 120, "scale": 1.01}
    assert state["mediaSource"] == "audio"

    assert client.put(base, json={"viewerId": viewer, "layout": {"splitPct": 90}}).status_code == 422
    assert (
        client.put(
            base, json={"viewerId": viewer, "timingCalibration": {"offsetMs": 700, "scale": 1}}
        ).status_code
        == 422
    )
    assert (
        client.put(
            base, json={"viewerId": viewer, "timingCalibration": {"offsetMs": 0, "scale": 1.2}}
        ).status_code
        == 422
    )
    if not burned_in:
        original = client.put(base, json={"viewerId": viewer, "subtitleMode": "original"})
        assert original.status_code == 422
        assert original.json()["error"]["message"] == "original_subtitles_unavailable"


def test_legacy_burned_in_mask_is_read_as_current_calibration():
    from api.workbench import _normalized_mask

    legacy = _normalized_mask({"burnedInMask": {"topPct": 78, "heightPct": 22}})
    assert legacy == {"topPct": 69.0, "heightPct": 28.5}
    custom = _normalized_mask({"burnedInMask": {"topPct": 70, "heightPct": 20}})
    assert custom == {"topPct": 70.0, "heightPct": 20.0}


def test_cut2_burned_in_defaults_mask_and_original_availability(
    client, material, monkeypatch
):
    viewer = str(uuid4())
    base = f"/api/workbench/materials/{material['id']}/viewer-state"
    tree = _tree(client, material, viewer)
    media = tree["material"]["media"]
    assert media["captionsBurnedIn"] is True
    mask = media["burnedInMask"]
    assert mask == {"topPct": 69.0, "heightPct": 28.5}
    assert 0 <= mask["topPct"] <= 100
    assert 0 < mask["heightPct"] <= 100
    assert mask["topPct"] + mask["heightPct"] <= 100

    state = client.get(base, params={"viewerId": viewer, "lens": "learn"}).json()["state"]
    assert state["subtitleMode"] == "flow"

    caption = client.put(
        base,
        json={"viewerId": viewer, "lens": "learn", "subtitleMode": "caption"},
    )
    assert caption.status_code == 200, caption.text
    state = client.get(base, params={"viewerId": viewer, "lens": "learn"}).json()["state"]
    assert state["subtitleMode"] == "caption"

    legacy = client.put(
        base,
        json={"viewerId": viewer, "lens": "learn", "subtitleMode": "app"},
    )
    assert legacy.status_code == 200, legacy.text
    state = client.get(base, params={"viewerId": viewer, "lens": "learn"}).json()["state"]
    assert state["subtitleMode"] == "flow"

    original = client.put(
        base,
        json={"viewerId": viewer, "lens": "learn", "subtitleMode": "original"},
    )
    assert original.status_code == 200, original.text
    state = client.get(base, params={"viewerId": viewer, "lens": "learn"}).json()["state"]
    assert state["subtitleMode"] == "original"

    actual_material_media = workbench_api._material_media

    def without_burned_in(metadata, version_payload=None):
        result = actual_material_media(metadata, version_payload)
        result["captionsBurnedIn"] = False
        return result

    monkeypatch.setattr(workbench_api, "_material_media", without_burned_in)
    rejected = client.put(
        base,
        json={"viewerId": viewer, "lens": "learn", "subtitleMode": "original"},
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["message"] == "original_subtitles_unavailable"


def test_outline_children_and_stale_selection_token(client, material):
    viewer = str(uuid4())
    base = f"/api/workbench/materials/{material['id']}"
    outline = client.get(
        f"{base}/outline",
        params={"viewerId": viewer, "depth": 2, "selection_token": 7},
    )
    assert outline.status_code == 200, outline.text
    payload = outline.json()
    assert payload["selection_token"] == 7
    assert payload["stale"] is False
    assert {node["level"] for node in payload["nodes"]} == {"material", "chapter", "paragraph"}

    chapter = next(node for node in payload["nodes"] if node["level"] == "chapter")
    children = client.get(
        f"{base}/children",
        params={"parentUid": chapter["uid"], "content_version": material["versionId"], "viewerId": viewer},
    )
    assert children.status_code == 200, children.text
    assert children.json()["nodes"]
    assert all(node["parentUid"] == chapter["uid"] for node in children.json()["nodes"])
    assert children.json()["content_version"] == material["versionId"]

    unknown = client.get(f"{base}/outline", params={"viewerId": viewer, "content_version": str(uuid4())})
    assert unknown.status_code == 200
    assert unknown.json()["stale"] is True


def test_new_workbench_events_are_accepted(client, material):
    viewer = str(uuid4())
    for event_type in (
        "overlay_change",
        "panel_change",
        "follow_change",
        "stale_dropped",
        "loop_change",
        "rate_change",
        "subtitle_mode_change",
        "translation_toggle",
        "zoom_change",
        "timing_calibration_change",
        "media_source_change",
    ):
        response = client.post(
            "/api/workbench/events",
            json={
                "materialId": material["id"],
                "viewerId": viewer,
                "versionId": material["versionId"],
                "lens": "preview",
                "eventType": event_type,
                "payload": {},
            },
        )
        assert response.status_code == 202, response.text
