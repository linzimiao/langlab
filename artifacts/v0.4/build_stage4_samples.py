"""Build the v0.4 stage 4 three-layer sample bundle from the live API + DB.

Run with the API on :8000 after `make seed`:

    python3 artifacts/v0.4/build_stage4_samples.py

The bundle condenses one real Bilibili demo segment into reviewable samples:
document/layer stats, representative sentences across all three layers, fold
groups per kind, rewrite paraphrases and token-link relation counts.
"""

from __future__ import annotations

import json
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import psycopg

API = "http://127.0.0.1:8000"
OUT = Path(__file__).resolve().parent
DATABASE_URL = "postgresql:///langlab"


def get(path: str):
    with urllib.request.urlopen(f"{API}{path}") as response:
        return json.load(response)


def pick_sentences(comparison: dict) -> list[dict]:
    sentences = comparison["sentences"]
    picks: dict[int, dict] = {}

    def add(item: dict) -> None:
        picks.setdefault(item["ordinal"], item)

    add(next(item for item in sentences if item["ordinal"] == 1))
    for needle in (
        "i'm",
        "i’m",
        "you know",
        "actually",
        "different type",
    ):
        hit = next((item for item in sentences if needle in item["faithful_text"].lower()), None)
        if hit:
            add(hit)
    add(max(sentences, key=lambda item: len(item["faithful_text"])))
    return [picks[ordinal] for ordinal in sorted(picks)]


def sentence_token_samples(
    sentence: dict,
    tokens_by_layer: dict[str, list[dict]],
    groups: dict[str, dict],
) -> list[dict]:
    rows = []
    token_lookup = {
        layer: {token["id"]: token for token in tokens} for layer, tokens in tokens_by_layer.items()
    }
    for faithful in tokens_by_layer["faithful"]:
        if faithful["sentence_id"] != sentence["sentence_id"]:
            continue
        clean = token_lookup["clean"].get(faithful["id"], {})
        written = token_lookup["written"].get(faithful["id"], {})
        group = groups.get(faithful["fold_group_id"] or "")
        rows.append(
            {
                "text": faithful["text"],
                "clean_text": clean.get("clean_text"),
                "written_text": written.get("written_text"),
                "start_ms": faithful["start_ms"],
                "end_ms": faithful["end_ms"],
                "fold_group": group["kind"] if group else None,
                "omitted_clean": clean.get("omitted"),
                "omitted_written": written.get("omitted"),
            }
        )
    return rows


def fold_examples(groups: list[dict], token_text: dict[str, str]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for group in groups:
        kind = group["kind"]
        if len(grouped[kind]) >= 2:
            continue
        grouped[kind].append(
            {
                "id": group["id"],
                "kind": kind,
                "label": group["label"],
                "level": group["level"],
                "parent_group_id": group["parent_group_id"],
                "sentence_ordinal": group["sentence_ordinal"],
                "start_ms": group["start_ms"],
                "end_ms": group["end_ms"],
                "default_collapsed": group["default_collapsed"],
                "expand_mode": group["expand_mode"],
                "expanded_text": group["expanded_text"],
                "members": [
                    token_text.get(token_id, "?")
                    for token_id in group["member_token_ids"][:8]
                ],
            }
        )
    return dict(sorted(grouped.items()))


def link_counts(document_id: str) -> dict[str, int]:
    with psycopg.connect(DATABASE_URL) as conn:
        rows = conn.execute(
            """
            SELECT source_layer || '->' || target_layer || ':' || relation AS key, count(*)
            FROM reading.token_links
            WHERE document_id = %s
            GROUP BY 1
            ORDER BY 1
            """,
            (document_id,),
        ).fetchall()
    return {key: count for key, count in rows}


def main() -> None:
    documents = get("/api/v1/reading/documents")
    assert documents, "no reading documents; run `make seed` first"
    document = documents[0]
    document_id = document["id"]
    detail = get(f"/api/v1/reading/documents/{document_id}")
    renders = {
        layer: get(f"/api/v1/reading/documents/{document_id}/render?layer={layer}")
        for layer in ("faithful", "clean", "written")
    }
    groups = get(f"/api/v1/reading/documents/{document_id}/fold-groups")
    comparison = get(f"/api/v1/reading/documents/{document_id}/comparison")
    paraphrases = get(f"/api/v1/reading/documents/{document_id}/paraphrases")

    group_index = {group["id"]: group for group in groups}
    token_text = {token["id"]: token["text"] for token in renders["faithful"]["tokens"]}
    samples = pick_sentences(comparison)

    kinds = Counter(group["kind"] for group in groups)
    relations = Counter((p["scope"]) for p in paraphrases)
    bundle = {
        "generated_from": "Bilibili demo segment 01 · non-commercial study corpus",
        "document": {
            "id": document_id,
            "segment_id": document["segment_id"],
            "title": document["title"],
            "level": document["level"],
            "source_kind": document["source_kind"],
            "source_url": detail["source_url"],
            "license_status": detail["license_status"],
            "license_note": detail["license_note"],
            "generation_version": detail["generation_version"],
            "sentence_count": document["sentence_count"],
            "token_count": document["token_count"],
            "fold_group_count": document["fold_group_count"],
            "paraphrase_count": document["paraphrase_count"],
            "media": detail["media"],
        },
        "layer_stats": {
            layer: render["stats"] for layer, render in renders.items()
        },
        "fold_group_kinds": dict(sorted(kinds.items())),
        "paraphrase_scopes": dict(sorted(relations.items())),
        "token_link_relations": link_counts(document_id),
        "sentences": [
            {
                "ordinal": sentence["ordinal"],
                "sentence_id": sentence["sentence_id"],
                "speaker": sentence["speaker"],
                "start_ms": sentence["start_ms"],
                "end_ms": sentence["end_ms"],
                "faithful_text": sentence["faithful_text"],
                "clean_text": sentence["clean_text"],
                "written_text": sentence["written_text"],
                "tokens": sentence_token_samples(
                    sentence,
                    {layer: render["tokens"] for layer, render in renders.items()},
                    group_index,
                ),
            }
            for sentence in samples
        ],
        "fold_group_examples": fold_examples(groups, token_text),
        "paraphrases": paraphrases,
    }
    path = OUT / "stage4-three-layers.json"
    path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path} ({path.stat().st_size} bytes)")
    print("samples:", [sentence["ordinal"] for sentence in samples])
    print("fold kinds:", dict(sorted(kinds.items())))
    print("paraphrase scopes:", dict(sorted(relations.items())))
    print("link relations:", bundle["token_link_relations"])


if __name__ == "__main__":
    main()
