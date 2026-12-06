#!/usr/bin/env python3
"""Seed the 28-entry guidance knowledge base for demo Segment 01.

The JSON file is the source of truth. Rows use deterministic UUIDs derived from
(term, type, language) so reruns and test databases agree. Evidence links point
at the matching reading sentence, listening cue and alignment unit.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.settings import settings  # noqa: E402

SEED_PATH = ROOT / "data" / "guidance" / "knowledge_seed.json"
NAMESPACE = NAMESPACE_URL


def entry_id(term_key: str, entry_type: str, language: str) -> str:
    return str(uuid5(NAMESPACE, f"https://langlab.local/guidance/knowledge/{language}/{entry_type}/{term_key}"))


def main() -> None:
    payload = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    engine = create_engine(settings.database_url, future=True)
    entries = payload["entries"]
    with engine.begin() as conn:
        sentences = {
            int(row["ordinal"]): dict(row)
            for row in conn.execute(
                text(
                    """
                    SELECT id, ordinal, utterance_id, alignment_unit_id
                    FROM reading.sentences
                    ORDER BY ordinal
                    """
                )
            ).mappings()
        }
        inserted = 0
        links = 0
        for entry in entries:
            term_key = entry["term"].lower()
            language = payload.get("language", "en")
            knowledge_id = entry_id(term_key, entry["type"], language)
            conn.execute(
                text(
                    """
                    INSERT INTO guidance.knowledge_entries
                        (id, term, term_key, type, language, pronunciation, definitions, morphology,
                         word_family, etymology, synonyms, antonyms, register_culture,
                         usage_examples, sources, confidence, notes)
                    VALUES
                        (:id, :term, :term_key, :type, :language, :pronunciation,
                         CAST(:definitions AS jsonb), CAST(:morphology AS jsonb),
                         CAST(:word_family AS jsonb), CAST(:etymology AS jsonb),
                         CAST(:synonyms AS jsonb), CAST(:antonyms AS jsonb),
                         CAST(:register_culture AS jsonb), CAST(:usage_examples AS jsonb),
                         CAST(:sources AS jsonb), :confidence, :notes)
                    ON CONFLICT (term_key, type, language) DO UPDATE SET
                        term = EXCLUDED.term,
                        pronunciation = EXCLUDED.pronunciation,
                        definitions = EXCLUDED.definitions,
                        morphology = EXCLUDED.morphology,
                        word_family = EXCLUDED.word_family,
                        etymology = EXCLUDED.etymology,
                        synonyms = EXCLUDED.synonyms,
                        antonyms = EXCLUDED.antonyms,
                        register_culture = EXCLUDED.register_culture,
                        usage_examples = EXCLUDED.usage_examples,
                        sources = EXCLUDED.sources,
                        confidence = EXCLUDED.confidence,
                        notes = EXCLUDED.notes,
                        updated_at = now()
                    """
                ),
                {
                    "id": knowledge_id,
                    "term": entry["term"],
                    "term_key": term_key,
                    "type": entry["type"],
                    "language": language,
                    "pronunciation": entry.get("pronunciation") or None,
                    "definitions": json.dumps(entry.get("definitions", []), ensure_ascii=False),
                    "morphology": json.dumps(entry.get("morphology", {}), ensure_ascii=False),
                    "word_family": json.dumps(entry.get("word_family", []), ensure_ascii=False),
                    "etymology": json.dumps(entry.get("etymology", {}), ensure_ascii=False),
                    "synonyms": json.dumps(entry.get("synonyms", []), ensure_ascii=False),
                    "antonyms": json.dumps(entry.get("antonyms", []), ensure_ascii=False),
                    "register_culture": json.dumps(entry.get("register_culture", {}), ensure_ascii=False),
                    "usage_examples": json.dumps(entry.get("usage_examples", []), ensure_ascii=False),
                    "sources": json.dumps(entry.get("sources", []), ensure_ascii=False),
                    "confidence": entry["confidence"],
                    "notes": entry.get("notes"),
                },
            )
            inserted += 1
            stored_id = conn.execute(
                text(
                    "SELECT id FROM guidance.knowledge_entries "
                    "WHERE term_key = :term_key AND type = :type AND language = :language"
                ),
                {"term_key": term_key, "type": entry["type"], "language": language},
            ).scalar_one()
            for ordinal in entry.get("evidence", []):
                sentence = sentences.get(int(ordinal))
                if sentence is None:
                    continue
                sources = [
                    ("reading_sentence", sentence["id"], "example"),
                    ("listening_cue", sentence["utterance_id"], "example"),
                    ("alignment_unit", sentence["alignment_unit_id"], "example"),
                ]
                for source_type, source_id, relation in sources:
                    if source_id is None:
                        continue
                    result = conn.execute(
                        text(
                            """
                            INSERT INTO guidance.evidence_links
                                (knowledge_entry_id, source_type, source_id, relation, anchor)
                            VALUES
                                (:entry_id, :source_type, :source_id, :relation,
                                 CAST(:anchor AS jsonb))
                            ON CONFLICT (knowledge_entry_id, source_type, source_id) DO NOTHING
                            """
                        ),
                        {
                            "entry_id": stored_id,
                            "source_type": source_type,
                            "source_id": source_id,
                            "relation": relation,
                            "anchor": json.dumps({"ordinal": int(ordinal)}, ensure_ascii=False),
                        },
                    )
                    links += result.rowcount
        total = conn.execute(text("SELECT count(*) FROM guidance.knowledge_entries")).scalar_one()
    print(
        json.dumps(
            {
                "version": payload["version"],
                "entries_processed": inserted,
                "entries_total": total,
                "evidence_links_added": links,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
