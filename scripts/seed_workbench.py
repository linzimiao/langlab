#!/usr/bin/env python3
"""Seed the Preview workbench slice from the existing Segment 01 corpus.

The structure is deliberately rule-seeded and labelled as demo structure:
sentences come from the human-reviewed utterances, words from
``word_occurrences``, and chapters/paragraphs/chunks are deterministic time and
token groupings. A handful of root/letter-cluster occurrences carry a pinned
``definition_ref`` to a seeded KnowledgeEntryVersion.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid5

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path("/data/shared/langlab")
DSN = os.environ.get("DATABASE_URL", "postgresql:///langlab")
NAMESPACE = UUID("9a7c3d2e-5b1f-4a6c-8d0e-2f4b6a8c0d1e")
DEMO_STRUCTURE = True

ROOT_DEFINITIONS = [
    ("com", "prefix", "together, with", "com- 表示“共同、一起”：如 commit、combine、community。"),
    ("mit", "root", "send, let go", "mit- 来自拉丁语 mittere（送出、放开）：如 commit、submit、permit。"),
    ("ment", "suffix", "result or state", "-ment 构成名词，表示结果或状态：如 commitment、agreement。"),
    ("sales", "root", "selling", "sales 与“销售”相关：salesperson、sales team。"),
    ("person", "root", "person", "person 表示“人”：salesperson、chairperson。"),
]


def uid(*parts: str) -> UUID:
    return uuid5(NAMESPACE, ":".join(parts))


def clean_word(surface: str) -> str:
    return re.sub(r"[^A-Za-z']", "", surface).lower()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def word_spans(text: str, surfaces: list[str]) -> list[tuple[int, int] | None]:
    """Locate each surface in order; tolerate punctuation and repeated words."""
    spans: list[tuple[int, int] | None] = []
    cursor = 0
    for surface in surfaces:
        needle = surface.strip()
        if not needle:
            spans.append(None)
            continue
        index = text.find(needle, cursor)
        if index < 0:
            bare = clean_word(surface)
            match = re.search(rf"\b{re.escape(bare)}\b", text[cursor:], flags=re.IGNORECASE) if bare else None
            if match:
                index = cursor + match.start()
                end = cursor + match.end()
            else:
                spans.append(None)
                continue
        else:
            end = index + len(needle)
        spans.append((index, end))
        cursor = end
    return spans


def main() -> None:
    with psycopg.connect(DSN) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        cur = conn.cursor()
        cur.execute(
            """
            SELECT ci.id, s.id AS segment_id, s.summary
            FROM core.content_items ci
            JOIN public.segments s ON s.id::text = ci.source_id
            WHERE ci.module = 'listening' AND ci.kind = 'segment'
            ORDER BY ci.created_at
            LIMIT 1
            """
        )
        material = cur.fetchone()
        if material is None:
            raise SystemExit("Segment 01 content item not found; run db/seed_seg01.py first")
        material_id, segment_id, material_summary = material

        cur.execute(
            """
            SELECT id, idx, start_seconds, end_seconds, text
            FROM public.utterances
            WHERE segment_id = %s
            ORDER BY idx
            """,
            (segment_id,),
        )
        utterances = cur.fetchall()
        if len(utterances) != 66:
            raise SystemExit(f"expected 66 utterances, got {len(utterances)}")

        cur.execute(
            """
            SELECT id, utterance_id, idx, start_seconds, end_seconds, surface
            FROM public.word_occurrences
            WHERE segment_id = %s
            ORDER BY idx
            """,
            (segment_id,),
        )
        words = cur.fetchall()
        words_by_utterance: dict[UUID, list[tuple]] = defaultdict(list)
        for word in words:
            words_by_utterance[word[1]].append(word)

        knowledge_item_id = uid("content-item", "workbench-knowledge-roots")
        cur.execute(
            """
            INSERT INTO core.content_items (id, module, kind, source_id, metadata)
            VALUES (%s, 'guidance', 'knowledge_entry', 'workbench-roots-v1', %s)
            ON CONFLICT (id) DO UPDATE SET metadata = EXCLUDED.metadata
            """,
            (knowledge_item_id, Jsonb({"demo": True, "label": "Workbench demo roots"})),
        )

        definition_refs: dict[str, UUID] = {}
        for version_no, (key, entry_type, gloss, definition) in enumerate(ROOT_DEFINITIONS, start=1):
            version_id = uid("knowledge-version", key)
            payload = {
                "key": key,
                "type": entry_type,
                "gloss": gloss,
                "definition": definition,
                "language": "en",
                "demo": True,
            }
            cur.execute(
                """
                INSERT INTO core.content_versions
                    (id, content_item_uuid, kind, version_no, status, payload, content_hash, published_at)
                VALUES (%s, %s, 'knowledge_entry', %s, 'published', %s, %s, now())
                ON CONFLICT (content_item_uuid, kind, version_no) DO UPDATE
                SET status = 'published', payload = EXCLUDED.payload,
                    content_hash = EXCLUDED.content_hash, published_at = now()
                """,
                (version_id, knowledge_item_id, version_no, Jsonb(payload), sha256_text(json.dumps(payload, sort_keys=True))),
            )
            definition_refs[key] = version_id

        version_id = uid("structure-version", str(material_id), "1")
        cur.execute(
            "SELECT count(*) FROM core.structure_segments WHERE content_version_id = %s",
            (version_id,),
        )
        if cur.fetchone()[0]:
            conn.commit()
            print(f"structure version {version_id} already seeded; skipped")
            print("material:", material_id)
            return
        cur.execute(
            """
            INSERT INTO core.content_versions
                (id, content_item_uuid, kind, version_no, status, payload, content_hash, published_at)
            VALUES (%s, %s, 'structure', 1, 'published', %s, %s, now())
            ON CONFLICT (content_item_uuid, kind, version_no) DO UPDATE
            SET status = 'published', payload = EXCLUDED.payload,
                content_hash = EXCLUDED.content_hash, published_at = now()
            """,
            (
                version_id,
                material_id,
                Jsonb({"schema_version": "workbench-slice-v1", "demo_structure": True, "source": "seg01_verbatim"}),
                sha256_text("workbench-slice-v1"),
            ),
        )
        cur.execute("DELETE FROM core.structure_segments WHERE content_version_id = %s", (version_id,))

        rows: list[dict] = []

        def add_node(
            key: str,
            level: str,
            *,
            parent: dict | None,
            ordinal: int,
            start_ms: int | None = None,
            end_ms: int | None = None,
            text: str | None = None,
            label: str | None = None,
            char_start: int | None = None,
            char_end: int | None = None,
            token_start: int | None = None,
            token_end: int | None = None,
            definition_ref: UUID | None = None,
            primary_token_id: UUID | None = None,
        ) -> dict:
            if parent is None:
                stable_key = key
                path = key
                parent_uid = None
            else:
                stable_key = f"{parent['stable_key']}/{key}"
                path = f"{parent['path']}/{key}"
                parent_uid = parent["segment_uid"]
            node = {
                "segment_uid": uid("segment", str(version_id), stable_key),
                "parent_uid": parent_uid,
                "level": level,
                "ordinal": ordinal,
                "stable_key": stable_key,
                "path": path,
                "start_ms": start_ms,
                "end_ms": end_ms,
                "text_surface": text,
                "label": label,
                "char_start": char_start,
                "char_end": char_end,
                "token_start": token_start,
                "token_end": token_end,
                "definition_ref": definition_ref,
                "primary_token_id": primary_token_id,
            }
            rows.append(node)
            return node

        total_ms = int(max(u[3] for u in utterances) * 1000)
        root = add_node(
            "m0", "material", parent=None, ordinal=0, start_ms=0, end_ms=total_ms,
            text="Segment 01", label="Segment 01 · 开场与“好销售员”的特质",
        )
        add_node(
            "sum", "summary", parent=root, ordinal=0, start_ms=0, end_ms=total_ms,
            text=material_summary or "Ksenia 与 Nick White 讨论好销售员的核心特质。",
            label="素材摘要", char_start=None, char_end=None,
        )

        chapter_ranges = [(0, 17), (17, 34), (34, 51), (51, len(utterances))]
        for chapter_index, (start_i, end_i) in enumerate(chapter_ranges):
            chapter_utterances = utterances[start_i:end_i]
            chapter_start = int(chapter_utterances[0][2] * 1000)
            chapter_end = int(chapter_utterances[-1][3] * 1000)
            chapter = add_node(
                f"c{chapter_index}", "chapter", parent=root, ordinal=chapter_index + 1,
                start_ms=chapter_start, end_ms=chapter_end,
                label=f"第 {chapter_index + 1} 章 · {chapter_start // 60000}:{chapter_start // 1000 % 60:02d}–{chapter_end // 60000}:{chapter_end // 1000 % 60:02d}",
                text=None,
            )
            paragraph_size = max(1, round(len(chapter_utterances) / 3))
            for paragraph_index, p_start in enumerate(range(0, len(chapter_utterances), paragraph_size)):
                paragraph_utterances = chapter_utterances[p_start:p_start + paragraph_size]
                if not paragraph_utterances:
                    continue
                p_start_ms = int(paragraph_utterances[0][2] * 1000)
                p_end_ms = int(paragraph_utterances[-1][3] * 1000)
                paragraph = add_node(
                    f"p{paragraph_index}", "paragraph", parent=chapter, ordinal=paragraph_index,
                    start_ms=p_start_ms, end_ms=p_end_ms,
                    label=f"第 {paragraph_index + 1} 段 · {p_start_ms // 1000}s–{p_end_ms // 1000}s",
                )
                for sentence in paragraph_utterances:
                    sentence_id, sentence_idx, sentence_start, sentence_end, sentence_text = sentence
                    sentence_node = add_node(
                        f"s{sentence_idx}", "sentence", parent=paragraph, ordinal=sentence_idx,
                        start_ms=int(sentence_start * 1000), end_ms=int(sentence_end * 1000),
                        text=sentence_text, label=f"句 {sentence_idx}",
                        token_start=sentence_idx * 10, token_end=sentence_idx * 10 + 9,
                    )
                    sentence_words = words_by_utterance[sentence_id]
                    surfaces = [w[5] for w in sentence_words]
                    spans = word_spans(sentence_text, surfaces)
                    index = 0
                    chunk_no = 0
                    while index < len(sentence_words):
                        take = 0
                        while index + take < len(sentence_words) and take < 4:
                            take += 1
                            surface = sentence_words[index + take - 1][5].strip()
                            if surface.endswith((",", ".", "?", "!", ";", ":")) and take >= 2:
                                break
                        chunk_words = sentence_words[index:index + take]
                        chunk_spans = spans[index:index + take]
                        valid = [span for span in chunk_spans if span]
                        chunk_char_start = valid[0][0] if valid else None
                        chunk_char_end = valid[-1][1] if valid else None
                        chunk_text = sentence_text[chunk_char_start:chunk_char_end] if valid else " ".join(w[5] for w in chunk_words)
                        chunk = add_node(
                            f"k{chunk_no}", "chunk", parent=sentence_node, ordinal=chunk_no,
                            start_ms=int(chunk_words[0][3] * 1000), end_ms=int(chunk_words[-1][4] * 1000),
                            text=chunk_text, char_start=chunk_char_start, char_end=chunk_char_end,
                            token_start=index, token_end=index + take - 1,
                        )
                        for offset, word in enumerate(chunk_words):
                            word_span = chunk_spans[offset]
                            word_start = word_span[0] if word_span else None
                            word_end = word_span[1] if word_span else None
                            word_text = sentence_text[word_start:word_end] if word_span else word[5]
                            word_node = add_node(
                                f"w{offset}", "word", parent=chunk, ordinal=offset,
                                start_ms=int(word[3] * 1000), end_ms=int(word[4] * 1000),
                                text=word_text, char_start=word_start, char_end=word_end,
                                token_start=index, token_end=index, primary_token_id=word[0],
                            )
                            bare = clean_word(word[5])
                            spans_for_root = {
                                "commitment": [("com", 0, 3, "com"), ("mit", 3, 6, "mit"), ("ment", 6, 10, "ment")],
                                "salesperson": [("sales", 0, 5, "sales"), ("person", 5, 11, "person")],
                            }.get(bare)
                            if spans_for_root and word_start is not None:
                                for sub_index, (_sub_key, sub_start, sub_end, root_key) in enumerate(spans_for_root):
                                    add_node(
                                        f"m{sub_index}", "letter_cluster", parent=word_node, ordinal=sub_index,
                                        start_ms=int(word[3] * 1000), end_ms=int(word[4] * 1000),
                                        text=bare[sub_start:sub_end],
                                        char_start=word_start + sub_start, char_end=word_start + sub_end,
                                        token_start=index, token_end=index,
                                        definition_ref=definition_refs[root_key],
                                    )
                        index += take
                        chunk_no += 1
                    # chunk_no resets per sentence via stable keys under sentence

        # Resolve parent ids after all uids exist.
        uid_to_id: dict[UUID, UUID] = {}
        cur.execute(
            "SELECT id, segment_uid FROM core.structure_segments WHERE content_version_id = %s",
            (version_id,),
        )
        for row in cur.fetchall():
            uid_to_id[row[1]] = row[0]
        ordered = sorted(rows, key=lambda r: (r["level"] != "material", r["path"]))
        for node in ordered:
            node_id = uid_to_id.get(node["segment_uid"]) or uid("segment-row", str(version_id), node["stable_key"])
            uid_to_id[node["segment_uid"]] = node_id
            parent_id = uid_to_id.get(node["parent_uid"]) if node["parent_uid"] else None
            cur.execute(
                """
                INSERT INTO core.structure_segments (
                    id, segment_uid, content_version_id, material_content_item_uuid,
                    parent_id, parent_uid, level, ordinal, stable_key, path,
                    start_ms, end_ms, start_token_ordinal, end_token_ordinal,
                    char_start, char_end, text_surface, text_normalized, label, language,
                    anchor_status, primary_token_id, definition_ref, source, confidence,
                    review_status, flags, metadata
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, 'en',
                    %s, %s, %s, 'import', %s, 'approved', %s, %s
                )
                ON CONFLICT (content_version_id, segment_uid) DO UPDATE SET
                    parent_id = EXCLUDED.parent_id, ordinal = EXCLUDED.ordinal,
                    text_surface = EXCLUDED.text_surface, char_start = EXCLUDED.char_start,
                    char_end = EXCLUDED.char_end, definition_ref = EXCLUDED.definition_ref
                """,
                (
                    node_id, node["segment_uid"], version_id, material_id,
                    parent_id, node["parent_uid"], node["level"], node["ordinal"],
                    node["stable_key"], node["path"], node["start_ms"], node["end_ms"],
                    node["token_start"], node["token_end"], node["char_start"], node["char_end"],
                    node["text_surface"], node["text_surface"], node["label"],
                    "aligned" if node["start_ms"] is not None else "derived",
                    node["primary_token_id"], node["definition_ref"],
                    0.85 if DEMO_STRUCTURE else 0.95,
                    Jsonb({"demo_structure": DEMO_STRUCTURE}),
                    Jsonb({"seeded": True}),
                ),
            )

        counts = defaultdict(int)
        for node in rows:
            counts[node["level"]] += 1
        cur.execute(
            "UPDATE core.content_versions SET payload = %s, content_hash = %s WHERE id = %s",
            (
                Jsonb(
                    {
                        "schema_version": "workbench-slice-v1",
                        "demo_structure": True,
                        "node_count": len(rows),
                        "counts": dict(counts),
                        "source": "seg01_verbatim",
                    }
                ),
                sha256_text(json.dumps(dict(counts), sort_keys=True)),
                version_id,
            ),
        )
        conn.commit()
        print(f"seeded structure version {version_id} with {len(rows)} nodes")
        print("counts:", dict(sorted(counts.items())))
        print("material:", material_id)


if __name__ == "__main__":
    main()
