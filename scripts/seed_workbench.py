#!/usr/bin/env python3
"""Build the Cut 0+1 demo structure for Segment 01.

One material, two speakers, two topic sections, four paragraphs, 66 aligned
sentences, chunks/words from the existing word-occurrence anchors, and two
independent L4 axes (morpheme occurrences and letter-cluster occurrences).

The script is idempotent: it reuses a stable structure version id, deletes and
re-inserts that version's segments, marks it published, points
``core.published_pointers`` at it, and keeps older versions for stale notes.

All seed data carries ``demo`` flags; the UI labels it as a demo structure.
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

ROOT = Path(__file__).resolve().parent.parent
DSN = os.environ.get("DATABASE_URL", "postgresql:///langlab")
NAMESPACE = UUID("9a7c3d2e-5b1f-4a6c-8d0e-2f4b6a8c0d1e")
DEMO = True

SECTION_LABELS = {
    1: "开场与自我介绍",
    2: "销售职业与好销售员",
}
PARAGRAPH_LABELS = {
    0: "开场与嘉宾介绍",
    1: "好销售员：承诺与勇气",
    2: "销售：痛苦但让人成长",
    3: "快问快答与收尾",
}

SPEAKER_META = {
    "host": {"id": "ksenia", "label": "主持人", "color": "teal", "name": "Ksenia"},
    "guest": {"id": "nick", "label": "嘉宾", "color": "amber", "name": "Nick White"},
}

SUMMARY = {
    "who": "Ksenia 访谈 Nick White：拥有 30 年 B2B 销售经验、服务 Fortune 500 企业的销售教练。",
    "topic": "好销售员的核心特质，以及销售为什么是一份“痛苦但让人变强”的职业。",
    "key_points": [
        "commitment（承诺）是第一特质",
        "courage（勇气）是第二特质",
        "用新战术、差异化与独特价值脱颖而出",
        "在痛苦与不适中成长、变强",
    ],
    "why": "真实访谈语速与口语现象；销售/职场英语；抽象特质如何用具体例子表达。",
}

SUMMARY_TEXT = (
    "谁：Ksenia 访谈 Nick White——30 年 B2B 销售教练，服务 Fortune 500 企业。"
    "主题：好销售员的核心特质，以及销售为什么是“痛苦但让人变强”的职业。"
    "关键点：commitment（承诺）、courage（勇气）、新战术、差异化/独特价值、在痛苦中成长。"
    "为什么值得学：真实访谈语速与口语现象；销售/职场英语；抽象特质如何用具体例子表达。"
)

# key -> (type, gloss, definition)
MORPHEME_DEFS = {
    "com": ("prefix", "together, with", "com- 表示“共同、一起、加强”：如 commit、combine、community。"),
    "mit": ("root", "send, let go", "mit- 来自拉丁语 mittere（送出、放开）：如 commit、submit、permit。"),
    "ment": ("suffix", "result or state", "-ment 构成名词，表示结果或状态：如 commitment、agreement。"),
    "sales": ("root", "selling", "sales 与“销售”相关：salesperson、sales team。"),
    "person": ("root", "person", "person 表示“人”：salesperson、chairperson。"),
    "in": ("prefix", "into, in", "in- 表示“进入、在内”：如 information、include、involve。"),
    "form": ("root", "shape, form", "form 表示“形状、形成”：如 information、form、transform。"),
    "ation": ("suffix", "noun of action/result", "-ation 构成名词，表示动作或结果：如 information、education。"),
    "un": ("prefix", "not", "un- 表示否定：如 uncomfortable、unfair、unhappy。"),
    "comfort": ("root", "ease, consolation", "comfort 表示“舒适、安慰”：如 comfortable、uncomfortable。"),
    "able": ("suffix", "capable of", "-able 构成形容词，表示“能够……的”：如 comfortable、readable。"),
    "dif": ("prefix", "apart, not", "dif- 是 dis- 的变体，表示“分开、否定”：如 different、differ。"),
    "fer": ("root", "carry, bear", "fer 表示“携带、承受”：如 differ、transfer、refer。"),
    "ent": ("suffix", "adjective ending", "-ent 构成形容词：如 different、confident、patient。"),
    "quest": ("root", "seek, ask", "quest 表示“寻找、询问”：如 question、quest、request。"),
    "ion": ("suffix", "noun of action/result", "-ion 构成名词，表示动作或结果：如 question、action、decision。"),
    "strong": ("root", "strong", "strong 表示“强壮、有力”：如 strong、stronger、strength。"),
    "er": ("suffix", "comparative", "-er 构成比较级或表示“人/物”：如 stronger、teacher。"),
}

LETTER_DEFS = {
    "ph": ("digraph", "/f/", "ph 拼写组合发 /f/：如 phone、phrase、photo。"),
    "igh": ("trigraph", "/aɪ/", "igh 拼写组合发 /aɪ/：如 right、light、night。"),
    "ough_enough": ("tetragraph", "/ʌf/", "ough 在 enough 中发 /ʌf/，拼写与读音差异大。"),
    "ough_through": ("tetragraph", "/uː/", "ough 在 through 中发 /uː/。"),
    "tion": ("suffix cluster", "/ʃən/", "tion 拼写组合发 /ʃən/：如 question、information。"),
    "wh": ("digraph", "/w/", "wh 拼写组合发 /w/：如 white、what、when。"),
    "ch": ("digraph", "/tʃ/", "ch 拼写组合发 /tʃ/：如 coach、chair、teach。"),
    "ould": ("vowel cluster", "/ʊd/", "ould 在 could/would/should 中发 /ʊd/，l 不发音。"),
    "th": ("digraph", "/θ/", "th 拼写组合可发 /θ/：如 think、thing、method。"),
}

MORPHEME_WORDS: dict[str, list[tuple[str, int, int]]] = {
    "commitment": [("com", 0, 3), ("mit", 3, 6), ("ment", 6, 10)],
    "salesperson": [("sales", 0, 5), ("person", 5, 11)],
    "information": [("in", 0, 2), ("form", 2, 6), ("ation", 6, 11)],
    "uncomfortable": [("un", 0, 2), ("comfort", 2, 9), ("able", 9, 13)],
    "different": [("dif", 0, 3), ("fer", 3, 6), ("ent", 6, 9)],
    "question": [("quest", 0, 5), ("ion", 5, 8)],
    "stronger": [("strong", 0, 6), ("er", 6, 8)],
}

LETTER_WORDS: list[tuple[str, str, int, int]] = [
    ("phone", "ph", 0, 2),
    ("right", "igh", 1, 4),
    ("enough", "ough_enough", 2, 6),
    ("through", "ough_through", 3, 7),
    ("question", "tion", 4, 8),
    ("information", "tion", 7, 11),
    ("white", "wh", 0, 2),
    ("coach", "ch", 3, 5),
    ("could", "ould", 1, 5),
    ("what", "wh", 0, 2),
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


def validate_structure(nodes: list[dict]) -> None:
    """Canonical invariants I1/I2/I3 before the seed goes to the database."""
    by_uid = {node["segment_uid"]: node for node in nodes}
    children: dict[UUID, list[dict]] = defaultdict(list)
    allowed = {
        "material": None,
        "chapter": "material",
        "paragraph": "chapter",
        "sentence": "paragraph",
        "chunk": "sentence",
        "word": "chunk",
        "morpheme": "word",
        "letter_cluster": "word",
    }
    for node in nodes:
        expected_parent = allowed[node["level"]]
        if expected_parent is None:
            if node["parent_uid"] is not None:
                raise SystemExit(f"root node {node['stable_key']} cannot have a parent")
            continue
        if node["parent_uid"] is None:
            raise SystemExit(f"{node['level']} {node['stable_key']} must have a parent")
        if node["parent_uid"] not in by_uid:
            raise SystemExit(f"missing parent for {node['stable_key']}")
        parent = by_uid[node["parent_uid"]]
        if parent["level"] != expected_parent:
            raise SystemExit(
                f"illegal parent level for {node['stable_key']}: {node['level']} under {parent['level']}"
            )
        children[parent["segment_uid"]].append(node)

    seen: set[UUID] = set()

    def walk(node: dict) -> None:
        if node["segment_uid"] in seen:
            raise SystemExit(f"cycle at {node['stable_key']}")
        seen.add(node["segment_uid"])
        kids = sorted(children.get(node["segment_uid"], []), key=lambda item: item["ordinal"])
        prev_end: int | None = None
        for child in kids:
            if node["start_ms"] is not None and child["start_ms"] is not None:
                if child["start_ms"] < node["start_ms"] or (
                    node["end_ms"] is not None
                    and child["end_ms"] is not None
                    and child["end_ms"] > node["end_ms"]
                ):
                    raise SystemExit(
                        f"child {child['stable_key']} outside parent {node['stable_key']}"
                    )
            if (
                node["level"] != "word"
                and prev_end is not None
                and child["start_ms"] is not None
                and child["start_ms"] < prev_end
            ):
                raise SystemExit(
                    f"overlap at {node['stable_key']}: {child['stable_key']} starts before previous end"
                )
            if node["level"] == "word" and node["char_start"] is not None and child["char_start"] is not None:
                parent_char_end = node["char_end"] if node["char_end"] is not None else node["char_start"]
                if child["char_start"] < node["char_start"] or (
                    child["char_end"] is not None and child["char_end"] > parent_char_end
                ):
                    raise SystemExit(
                        f"occurrence {child['stable_key']} outside word {node['stable_key']}"
                    )
            if child["start_ms"] is not None and child["end_ms"] is not None:
                prev_end = child["end_ms"] if prev_end is None else max(prev_end, child["end_ms"])
            walk(child)

    roots = [node for node in nodes if node["parent_uid"] is None]
    if len(roots) != 1:
        raise SystemExit(f"expected exactly one root, got {len(roots)}")
    walk(roots[0])
    if seen != set(by_uid):
        raise SystemExit("unreachable nodes in structure")


def main() -> None:
    with psycopg.connect(DSN) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        cur = conn.cursor()
        cur.execute(
            "SELECT id, title, summary FROM public.segments ORDER BY idx LIMIT 1"
        )
        segment = cur.fetchone()
        if segment is None:
            raise SystemExit("Segment 01 not found; run db/seed_seg01.py first")
        segment_id, material_title, material_summary = segment
        cur.execute(
            """
            INSERT INTO core.content_items (id, module, kind, source_id, metadata)
            VALUES (%s, 'listening', 'segment', %s, %s)
            ON CONFLICT (module, kind, source_id) DO NOTHING
            """,
            (
                uid("content-item", f"workbench-demo-segment:{segment_id}"),
                str(segment_id),
                Jsonb({"demo": True, "title": material_title, "summary": material_summary}),
            ),
        )
        cur.execute(
            """
            SELECT ci.id, s.id AS segment_id, s.title, s.summary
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
        material_id, segment_id, material_title, _material_summary = material

        cur.execute(
            """
            SELECT u.id, u.idx, u.start_seconds, u.end_seconds, u.text, sp.role, sp.display_name
            FROM public.utterances u
            JOIN public.speakers sp ON sp.id = u.speaker_id
            WHERE u.segment_id = %s
            ORDER BY u.idx
            """,
            (segment_id,),
        )
        utterances = cur.fetchall()
        if len(utterances) != 66:
            raise SystemExit(f"expected 66 utterances, got {len(utterances)}")
        translations_by_idx = load_master_translations(utterances)
        if translations_by_idx:
            missing = sorted(
                set(range(1, len(utterances) + 1)) - set(translations_by_idx)
            )
            if missing:
                raise SystemExit(f"machine translations missing for sentences: {missing}")

        cur.execute(
            """
            SELECT id, utterance_id, idx, start_seconds, end_seconds, surface, is_uncertain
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

        # -- knowledge entry versions (one per affix/cluster key) ------------
        knowledge_item_id = uid("content-item", "workbench-knowledge-roots")
        cur.execute(
            """
            INSERT INTO core.content_items (id, module, kind, source_id, metadata)
            VALUES (%s, 'guidance', 'knowledge_entry', 'workbench-roots-v1', %s)
            ON CONFLICT (id) DO UPDATE SET metadata = EXCLUDED.metadata
            """,
            (knowledge_item_id, Jsonb({"demo": True, "label": "Workbench demo roots"})),
        )

        definitions: dict[str, tuple[str, str, str]] = {}
        definitions.update(MORPHEME_DEFS)
        definitions.update(LETTER_DEFS)
        definition_refs: dict[str, UUID] = {}
        for version_no, (key, (entry_type, gloss, definition)) in enumerate(definitions.items(), start=1):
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
                (
                    version_id,
                    knowledge_item_id,
                    version_no,
                    Jsonb(payload),
                    sha256_text(json.dumps(payload, sort_keys=True)),
                ),
            )
            definition_refs[key] = version_id

        # -- one stable Cut 0+1 structure version --------------------------
        version_id = uid("structure-version", str(material_id), "cut-2")
        cur.execute(
            "SELECT version_no FROM core.content_versions WHERE id = %s",
            (version_id,),
        )
        existing = cur.fetchone()
        if existing:
            version_no = existing[0]
        else:
            cur.execute(
                "SELECT coalesce(max(version_no), 0) + 1 FROM core.content_versions "
                "WHERE content_item_uuid = %s AND kind = 'structure'",
                (material_id,),
            )
            version_no = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO core.content_versions
                (id, content_item_uuid, kind, version_no, status, payload, content_hash, published_at)
            VALUES (%s, %s, 'structure', %s, 'published', %s, %s, now())
            ON CONFLICT (content_item_uuid, kind, version_no) DO UPDATE
            SET status = 'published', payload = EXCLUDED.payload,
                content_hash = EXCLUDED.content_hash, published_at = now()
            """,
            (
                version_id,
                material_id,
                version_no,
                Jsonb({"schema_version": "workbench-cut-2-v1", "demo_structure": DEMO}),
                sha256_text("workbench-cut-2-v1"),
            ),
        )
        cur.execute(
            "UPDATE core.content_versions SET status = 'superseded' "
            "WHERE content_item_uuid = %s AND kind = 'structure' AND id <> %s AND status = 'published'",
            (material_id, version_id),
        )
        cur.execute(
            "DELETE FROM core.structure_segments WHERE content_version_id = %s",
            (version_id,),
        )
        cur.execute(
            """
            INSERT INTO core.published_pointers (content_item_uuid, kind, language, content_version_id, published_at)
            VALUES (%s, 'structure', 'en', %s, now())
            ON CONFLICT (content_item_uuid, kind, language) DO UPDATE
            SET content_version_id = EXCLUDED.content_version_id, published_at = now()
            """,
            (material_id, version_id),
        )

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
            speaker: dict | None = None,
            overlap: bool = False,
            metadata: dict | None = None,
            timing_source: str | None = None,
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
                "speaker_id": speaker["id"] if speaker else None,
                "speaker_label": speaker["label"] if speaker else None,
                "speaker_color_token": speaker["color"] if speaker else None,
                "overlap": overlap,
                "timing_source": timing_source
                or (
                    "inherited"
                    if level in {"morpheme", "letter_cluster"}
                    else "own"
                    if start_ms is not None
                    else "unknown"
                ),
                "metadata": metadata or {},
            }
            rows.append(node)
            return node

        total_ms = int(max(u[3] for u in utterances) * 1000)
        root = add_node(
            "m0",
            "material",
            parent=None,
            ordinal=0,
            start_ms=0,
            end_ms=total_ms,
            text=material_title or "Segment 01",
            label="Segment 01 · 开场与“好销售员”的特质",
            metadata={"demo_material": True},
        )
        # The summary is a read-only derived payload node (contract §3.1); it is
        # not a structure segment, so it cannot violate sibling time order.

        # Two topic sections.  Section 1 ends with the last sentence before
        # Ksenia's follow-up at ~1:39.94.
        boundary_ms = int(utterances[33][3] * 1000)  # sentence 34 end
        section_ranges = [(0, boundary_ms), (boundary_ms, total_ms)]
        paragraph_groups: list[list[tuple]] = [
            utterances[0:8],    # 1-8   intro
            utterances[8:34],   # 9-34  traits
            utterances[34:63],  # 35-63 sales/pain/personality
            utterances[63:66],  # 64-66 outro
        ]

        sentence_nodes: dict[int, dict] = {}
        l4_words_done: set[str] = set()
        letter_words_done: set[str] = set()

        for section_index, (sec_start, sec_end) in enumerate(section_ranges, start=1):
            section = add_node(
                f"s{section_index}",
                "chapter",
                parent=root,
                ordinal=section_index,
                start_ms=sec_start,
                end_ms=sec_end,
                label=SECTION_LABELS[section_index],
                metadata={"turn": section_index, "demo": True},
            )
            group_index = section_index * 2 - 2
            for local_p in range(2):
                paragraph_utterances = paragraph_groups[group_index + local_p]
                p_start = int(paragraph_utterances[0][2] * 1000) if local_p == 0 else (
                    int(paragraph_utterances[0][2] * 1000)
                )
                p_end = int(paragraph_utterances[-1][3] * 1000)
                if local_p == 0:
                    p_start = sec_start
                if local_p == 1:
                    p_end = sec_end
                paragraph = add_node(
                    f"p{local_p + 1}",
                    "paragraph",
                    parent=section,
                    ordinal=local_p,
                    start_ms=p_start,
                    end_ms=p_end,
                    label=PARAGRAPH_LABELS[group_index + local_p],
                    metadata={"demo": True},
                )
                for sentence in paragraph_utterances:
                    sentence_id, sentence_idx, sentence_start, sentence_end, sentence_text, role, _name = sentence
                    speaker = SPEAKER_META.get(role, SPEAKER_META["guest"])
                    sentence_words = words_by_utterance[sentence_id]
                    first_word_ordinal = sentence_words[0][2] if sentence_words else None
                    last_word_ordinal = sentence_words[-1][2] if sentence_words else None
                    sentence_node = add_node(
                        f"s{sentence_idx}",
                        "sentence",
                        parent=paragraph,
                        ordinal=sentence_idx,
                        start_ms=int(sentence_start * 1000),
                        end_ms=int(sentence_end * 1000),
                        text=sentence_text,
                        label=f"句 {sentence_idx}",
                        token_start=first_word_ordinal,
                        token_end=last_word_ordinal,
                        speaker=speaker,
                        metadata={"demo": True, "utterance_idx": sentence_idx},
                    )
                    sentence_nodes[sentence_idx] = sentence_node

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
                        chunk_text = (
                            sentence_text[chunk_char_start:chunk_char_end]
                            if valid
                            else " ".join(w[5] for w in chunk_words)
                        )
                        chunk = add_node(
                            f"k{chunk_no}",
                            "chunk",
                            parent=sentence_node,
                            ordinal=chunk_no,
                            start_ms=int(chunk_words[0][3] * 1000),
                            end_ms=int(chunk_words[-1][4] * 1000),
                            text=chunk_text,
                            char_start=chunk_char_start,
                            char_end=chunk_char_end,
                            token_start=chunk_words[0][2],
                            token_end=chunk_words[-1][2],
                            speaker=speaker,
                            metadata={"demo": True},
                        )
                        for offset, word in enumerate(chunk_words):
                            word_span = chunk_spans[offset]
                            word_start = word_span[0] if word_span else None
                            word_end = word_span[1] if word_span else None
                            word_text = sentence_text[word_start:word_end] if word_span else word[5]
                            word_node = add_node(
                                f"w{offset}",
                                "word",
                                parent=chunk,
                                ordinal=offset,
                                start_ms=int(word[3] * 1000),
                                end_ms=int(word[4] * 1000),
                                text=word_text,
                                char_start=word_start,
                                char_end=word_end,
                                token_start=word[2],
                                token_end=word[2],
                                primary_token_id=word[0],
                                speaker=speaker,
                                metadata={"demo": True, "surface": word[5]},
                                timing_source="seed_interpolated" if word[6] else "own",
                            )
                            bare = clean_word(word[5])
                            if bare in MORPHEME_WORDS and bare not in l4_words_done and word_start is not None:
                                l4_words_done.add(bare)
                                for sub_index, (part_key, sub_start, sub_end) in enumerate(MORPHEME_WORDS[bare]):
                                    add_node(
                                        f"r{sub_index}",
                                        "morpheme",
                                        parent=word_node,
                                        ordinal=sub_index,
                                        start_ms=int(word[3] * 1000),
                                        end_ms=int(word[4] * 1000),
                                        text=bare[sub_start:sub_end],
                                        char_start=word_start + sub_start,
                                        char_end=word_start + sub_end,
                                        token_start=word[2],
                                        token_end=word[2],
                                        definition_ref=definition_refs[part_key],
                                        speaker=speaker,
                                        metadata={"demo": True, "axis": "morpheme", "part": part_key, "definition_key": part_key},
                                    )
                            if bare in {entry[0] for entry in LETTER_WORDS} and bare not in letter_words_done and word_start is not None:
                                entry = next(item for item in LETTER_WORDS if item[0] == bare)
                                _, cluster_key, sub_start, sub_end = entry
                                letter_words_done.add(bare)
                                add_node(
                                    "c0",
                                    "letter_cluster",
                                    parent=word_node,
                                    ordinal=0,
                                    start_ms=int(word[3] * 1000),
                                    end_ms=int(word[4] * 1000),
                                    text=bare[sub_start:sub_end],
                                    char_start=word_start + sub_start,
                                    char_end=word_start + sub_end,
                                    token_start=word[2],
                                    token_end=word[2],
                                    definition_ref=definition_refs[cluster_key],
                                    speaker=speaker,
                                    metadata={"demo": True, "axis": "letter_cluster", "part": cluster_key, "definition_key": cluster_key},
                                )
                        index += take
                        chunk_no += 1

        validate_structure(rows)
        validate_verbatim(rows, utterances)

        counts = defaultdict(int)
        for node in rows:
            counts[node["level"]] += 1

        expected = {
            "material": 1,
            "chapter": 2,
            "paragraph": 4,
            "sentence": 66,
            "chunk": 210,
            "word": 701,
            "morpheme": 18,
            "letter_cluster": 10,
        }
        for level, target in expected.items():
            actual = counts[level]
            if level in {"chunk", "word"}:
                if abs(actual - target) > target * 0.1:
                    raise SystemExit(f"{level} count {actual} outside ±10% of {target}")
            elif actual != target:
                raise SystemExit(f"{level} count {actual} != {target}")

        questions = [
            {
                "id": "Q1",
                "question": "Nick 认为好销售员的第一特质是什么？",
                "answer": "commitment（承诺）",
                "answer_source_segment_uid": str(sentence_nodes[9]["segment_uid"]),
                "anchor_uid": str(sentence_nodes[9]["segment_uid"]),
                "confidence": 0.97,
            },
            {
                "id": "Q2",
                "question": "第二特质是什么？",
                "answer": "courage（勇气）",
                "answer_source_segment_uid": str(sentence_nodes[14]["segment_uid"]),
                "anchor_uid": str(sentence_nodes[14]["segment_uid"]),
                "confidence": 0.95,
            },
            {
                "id": "Q3",
                "question": "为什么销售是痛苦职业却值得做？",
                "answer": "在难事中成长、变强；不是轻松职业，需要用勇气穿过痛苦。",
                "answer_source_segment_uid": str(sentence_nodes[20]["segment_uid"]),
                "anchor_uid": str(sentence_nodes[20]["segment_uid"]),
                "confidence": 0.9,
            },
            {
                "id": "Q4",
                "question": "Ksenia 在访谈中的角色？",
                "answer": "主持人/提问者，负责开场、追问与转场。",
                "answer_source_segment_uid": str(sentence_nodes[2]["segment_uid"]),
                "anchor_uid": str(sentence_nodes[2]["segment_uid"]),
                "confidence": 0.99,
            },
        ]

        speakers = [
            {
                "id": meta["id"],
                "label": meta["name"],
                "role": meta["label"],
                "color_token": meta["color"],
                "ordinal": index,
            }
            for index, meta in enumerate(SPEAKER_META.values(), start=1)
        ]

        payload = {
            "schema_version": "workbench-cut-2-v1",
            "demo_structure": DEMO,
            "demo_material": DEMO,
            "node_count": len(rows),
            "counts": dict(sorted(counts.items())),
            "media": {
                "captionsBurnedIn": True,
                "burnedInMask": {"topPct": 69, "heightPct": 28.5},
                "captionPlacementDefault": "overlay",
            },
            "translations": {
                str(sentence_nodes[idx]["segment_uid"]): text
                for idx, text in sorted(translations_by_idx.items())
                if idx in sentence_nodes
            },
            "translation_source": "jianying_ai_subtitles",
            "translation_verification": "unverified",
            "summaries": [
                {
                    "scope": "material",
                    "scopeUid": str(root["segment_uid"]),
                    "title": SUMMARY["topic"],
                    "body": "\n".join(
                        [
                            f"谁：{SUMMARY['who']}",
                            f"主题：{SUMMARY['topic']}",
                            *(f"· {point}" for point in SUMMARY["key_points"]),
                            f"为什么值得学：{SUMMARY['why']}",
                        ]
                    ),
                    "source": "seed",
                }
            ],
            "questions": questions,
            "speakers": speakers,
            "source": "seg01_verbatim",
        }
        cur.execute(
            "UPDATE core.content_versions SET payload = %s, content_hash = %s WHERE id = %s",
            (
                Jsonb(payload),
                sha256_text(json.dumps(payload, sort_keys=True)),
                version_id,
            ),
        )
        cur.execute(
            "UPDATE public.segments SET summary = %s WHERE id = %s",
            (SUMMARY_TEXT, segment_id),
        )

        uid_to_id: dict[UUID, UUID] = {}
        cur.execute(
            "SELECT id, segment_uid FROM core.structure_segments WHERE content_version_id = %s",
            (version_id,),
        )
        for row in cur.fetchall():
            uid_to_id[row[1]] = row[0]
        ordered = sorted(rows, key=lambda r: (r["level"] != "material", r["path"]))
        for node in ordered:
            node_id = uid_to_id.get(node["segment_uid"]) or uid(
                "segment-row", str(version_id), node["stable_key"]
            )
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
                    review_status, flags, metadata, timing_source,
                    speaker_id, speaker_label, speaker_color_token, overlap
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, 'en',
                    %s, %s, %s, 'import', %s, 'approved', %s, %s,
                    %s, %s, %s, %s, %s
                )
                ON CONFLICT (content_version_id, segment_uid) DO UPDATE SET
                    parent_id = EXCLUDED.parent_id, ordinal = EXCLUDED.ordinal,
                    text_surface = EXCLUDED.text_surface, char_start = EXCLUDED.char_start,
                    char_end = EXCLUDED.char_end, definition_ref = EXCLUDED.definition_ref,
                    speaker_id = EXCLUDED.speaker_id, speaker_label = EXCLUDED.speaker_label,
                    speaker_color_token = EXCLUDED.speaker_color_token, overlap = EXCLUDED.overlap
                """,
                (
                    node_id,
                    node["segment_uid"],
                    version_id,
                    material_id,
                    parent_id,
                    node["parent_uid"],
                    node["level"],
                    node["ordinal"],
                    node["stable_key"],
                    node["path"],
                    node["start_ms"],
                    node["end_ms"],
                    node["token_start"],
                    node["token_end"],
                    node["char_start"],
                    node["char_end"],
                    node["text_surface"],
                    node["text_surface"],
                    node["label"],
                    "aligned" if node["start_ms"] is not None else "derived",
                    node["primary_token_id"],
                    node["definition_ref"],
                    0.85 if DEMO else 0.95,
                    Jsonb({"demo": DEMO}),
                    Jsonb(node["metadata"]),
                    node["timing_source"],
                    node["speaker_id"],
                    node["speaker_label"],
                    node["speaker_color_token"],
                    node["overlap"],
                ),
            )

        conn.commit()
        print(f"seeded structure version {version_id} (v{version_no}) with {len(rows)} nodes")
        print("counts:", dict(sorted(counts.items())))
        print("material:", material_id)
        print("summary/questions/speakers: demo payload", len(questions), len(speakers))
        print("translations:", len(translations_by_idx), "sentences (jianying ai zh srt)")


CUE_TIME_RE = re.compile(
    r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)"
)
CJK_RE = re.compile(r"[\u3400-\u9fff]")


def join_zh(parts: list[str]) -> str:
    out = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if out and out[-1].isascii() and out[-1].isalnum() and part[0].isascii() and part[0].isalnum():
            out += " "
        out += part
    return out


def load_master_translations(utterances: list[tuple]) -> dict[int, str]:
    """Map the 剪映 AI Chinese cues onto the demo sentence windows.

    The demo is the first 3:44 of the full interview. Cues are assigned to the
    sentence with the largest time overlap; nothing is generated when the
    machine-translated source has no cue for a window.
    """
    path = ROOT / "data" / "seed" / "master_zh.srt"
    if not path.exists():
        return {}
    blocks = re.split(r"\r?\n\r?\n", path.read_text(encoding="utf-8-sig").strip())
    windows = [
        (int(row[1]), int(float(row[2]) * 1000), int(float(row[3]) * 1000))
        for row in utterances
    ]
    buckets: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for block in blocks:
        lines = block.splitlines()
        if len(lines) < 3:
            continue
        match = CUE_TIME_RE.fullmatch(lines[1].strip())
        if match is None:
            continue
        text = " ".join(line.strip() for line in lines[2:] if line.strip())
        if not CJK_RE.search(text):
            continue
        parts = [int(value) for value in match.groups()]
        start = parts[0] * 3_600_000 + parts[1] * 60_000 + parts[2] * 1000 + parts[3]
        end = parts[4] * 3_600_000 + parts[5] * 60_000 + parts[6] * 1000 + parts[7]
        best_idx = None
        best_overlap = 0
        for idx, window_start, window_end in windows:
            overlap = min(end, window_end) - max(start, window_start)
            if overlap > best_overlap:
                best_idx = idx
                best_overlap = overlap
        if best_idx is not None:
            buckets[best_idx].append((start, text))
    return {
        idx: join_zh([text for _, text in sorted(parts)])
        for idx, parts in buckets.items()
    }


def validate_verbatim(nodes: list[dict], utterances: list[tuple]) -> None:
    """Lock the Workbench surface to the verbatim utterance/word occurrences."""
    by_uid = {node["segment_uid"]: node for node in nodes}
    source = {int(row[1]): str(row[4]) for row in utterances}

    def sentence_of(node: dict) -> dict | None:
        cursor: dict | None = node
        while cursor is not None and cursor["level"] not in {"sentence", "material"}:
            cursor = by_uid.get(cursor["parent_uid"]) if cursor["parent_uid"] else None
        return cursor if cursor and cursor["level"] == "sentence" else None

    for node in nodes:
        if node["level"] == "sentence":
            idx = int(node["metadata"].get("utterance_idx", -1))
            expected = source.get(idx)
            if expected is None:
                raise SystemExit(f"sentence {node['stable_key']} has no source utterance")
            if node["text_surface"] != expected:
                raise SystemExit(
                    f"verbatim drift at {node['stable_key']}: {node['text_surface']!r} != {expected!r}"
                )
            continue
        if node["level"] not in {"chunk", "word"}:
            continue
        sentence = sentence_of(node)
        if sentence is None:
            raise SystemExit(f"{node['level']} {node['stable_key']} has no sentence ancestor")
        if node["char_start"] is not None and node["char_end"] is not None:
            sliced = sentence["text_surface"][node["char_start"]:node["char_end"]]
            if node["text_surface"] != sliced:
                raise SystemExit(
                    f"{node['level']} {node['stable_key']} is not a verbatim slice: "
                    f"{node['text_surface']!r} != {sliced!r}"
                )
        if node["level"] == "word":
            surface = node["metadata"].get("surface")
            if surface and clean_word(node["text_surface"]) != clean_word(str(surface)):
                raise SystemExit(
                    f"word {node['stable_key']} lost its surface: {node['text_surface']!r} vs {surface!r}"
                )

    sentences = [node["text_surface"] for node in nodes if node["level"] == "sentence"]
    joined = "\n".join(sentences)
    for sample in ("I'm", "don't", "gonna"):
        if sample in " ".join(source.values()) and sample not in joined:
            raise SystemExit(f"verbatim sample {sample!r} missing from seeded sentences")
    if "I am " in joined and "I am " not in " ".join(source.values()):
        raise SystemExit("expanded 'I am' leaked into the seeded sentences")
    if "do not " in joined and "do not " not in " ".join(source.values()):
        raise SystemExit("expanded 'do not' leaked into the seeded sentences")

if __name__ == "__main__":
    main()
