"""D2-04: Workbench structure surface stays verbatim."""

from __future__ import annotations

import re

import psycopg
import pytest
from tests.conftest import PLAIN_URL

VERSION_QUERY = """
    SELECT v.id
    FROM core.content_versions v
    JOIN core.content_items ci ON ci.id = v.content_item_uuid
    WHERE ci.module = 'listening' AND ci.kind = 'segment'
      AND v.kind = 'structure'
      AND v.payload->>'schema_version' = 'workbench-cut-2-v1'
    ORDER BY v.version_no
    LIMIT 1
"""


def _clean(value: str) -> str:
    return re.sub(r"[^A-Za-z']", "", value).lower()


@pytest.fixture(scope="module")
def seeded() -> dict:
    with psycopg.connect(PLAIN_URL) as conn:
        version = conn.execute(VERSION_QUERY).fetchone()
        assert version, "workbench seed version missing"
        version_id = str(version[0])
        rows = conn.execute(
            """
            SELECT segment_uid, parent_uid, level, text_surface, char_start, char_end,
                   metadata, timing_source
            FROM core.structure_segments
            WHERE content_version_id = %s
            """,
            (version_id,),
        ).fetchall()
        material = conn.execute(
            """
            SELECT ci.id, ci.source_id
            FROM core.content_items ci
            JOIN core.content_versions v ON v.content_item_uuid = ci.id
            WHERE v.id = %s
            """,
            (version_id,),
        ).fetchone()
        assert material, "material missing for seed version"
        utterances = conn.execute(
            """
            SELECT idx, text FROM public.utterances
            WHERE segment_id = %s
            ORDER BY idx
            """,
            (material[1],),
        ).fetchall()
        words = conn.execute(
            """
            SELECT utterance_id, idx, surface FROM public.word_occurrences
            WHERE segment_id = %s
            ORDER BY idx
            """,
            (material[1],),
        ).fetchall()
        payload = conn.execute(
            "SELECT payload FROM core.content_versions WHERE id = %s",
            (version_id,),
        ).fetchone()[0]
    nodes = {
        str(row[0]): {
            "uid": str(row[0]),
            "parent": str(row[1]) if row[1] else None,
            "level": row[2],
            "text": row[3] or "",
            "char_start": row[4],
            "char_end": row[5],
            "metadata": row[6] or {},
            "timing_source": row[7],
        }
        for row in rows
    }
    return {
        "version_id": version_id,
        "payload": payload or {},
        "nodes": nodes,
        "utterances": {int(row[0]): row[1] for row in utterances},
        "word_surfaces": [row[2] for row in words],
    }


def test_sentences_equal_source_utterances(seeded):
    sentences = [node for node in seeded["nodes"].values() if node["level"] == "sentence"]
    assert len(sentences) == len(seeded["utterances"]) == 66
    for node in sentences:
        idx = int(node["metadata"]["utterance_idx"])
        assert node["text"] == seeded["utterances"][idx]


def test_chunks_and_words_are_verbatim_slices(seeded):
    nodes = seeded["nodes"]
    for node in nodes.values():
        if node["level"] not in {"chunk", "word"}:
            continue
        sentence = node
        while sentence["level"] not in {"sentence", "material"} and sentence["parent"]:
            sentence = nodes[sentence["parent"]]
        assert sentence["level"] == "sentence", node["uid"]
        if node["char_start"] is not None and node["char_end"] is not None:
            assert node["text"] == sentence["text"][node["char_start"]:node["char_end"]]
        if node["level"] == "word":
            surface = node["metadata"].get("surface")
            if surface:
                assert _clean(node["text"]) == _clean(str(surface))


def test_contractions_and_colloquialisms_are_not_expanded(seeded):
    joined = " ".join(
        node["text"] for node in seeded["nodes"].values() if node["level"] == "sentence"
    )
    source = " ".join(seeded["utterances"].values())
    for sample in ("I'm", "don't", "gonna"):
        if sample in source:
            assert sample in joined, f"{sample!r} missing from the seeded surface"
    if "I am " not in source:
        assert "I am " not in joined
    if "do not " not in source:
        assert "do not " not in joined


def test_sentence_translations_are_real_official_text(seeded):
    translations = seeded["payload"].get("translations") or {}
    sentences = {
        node["uid"]: node
        for node in seeded["nodes"].values()
        if node["level"] == "sentence"
    }
    assert len(translations) == len(sentences) == 66
    for uid, text in translations.items():
        assert uid in sentences, f"translation for unknown sentence {uid}"
        assert text.strip()
        assert re.search(r"[\u3400-\u9fff]", text), f"non-Chinese translation for {uid}"
        assert text != sentences[uid]["text"]
