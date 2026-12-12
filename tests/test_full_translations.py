"""Official Chinese translation coverage for the full 208-sentence material."""

from __future__ import annotations

import json
from pathlib import Path

from db.seed_full_translations import SENTENCE_COUNT, translations

ROOT = Path(__file__).resolve().parents[1]


def test_translations_cover_all_sentences() -> None:
    mapping = translations()
    assert len(mapping) == SENTENCE_COUNT == 208
    assert sorted(mapping) == list(range(1, SENTENCE_COUNT + 1))
    assert all(row["translation_zh"].strip() for row in mapping.values())


def test_official_cues_sum_to_657() -> None:
    mapping = translations()
    assert sum(row["official_cues"] for row in mapping.values()) == 657


def test_source_rows_match_mapping() -> None:
    payload = json.loads((ROOT / "data" / "seed" / "full_official_words.json").read_text(encoding="utf-8"))
    rows = payload["sentences"]
    mapping = translations()
    assert len(rows) == len(mapping) == 208
    for row in rows:
        expected = mapping[int(row["idx"])]
        assert expected["translation_zh"] == row["translation_zh"].strip()
        assert expected["official_cues"] == int(row["official_cues"])
