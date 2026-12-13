#!/usr/bin/env python3
"""Build the Cut 0+1 outline for the 23:55 剪映 AI subtitle segment.

4 chapters -> 16 paragraphs -> 208 sentences -> chunks -> words, plus the two
independent L4 axes (morpheme occurrences and letter-cluster occurrences) from
the existing editorial dictionaries. Idempotent: the version id is stable and
its structure segments are deleted and re-inserted on every run.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid5

import psycopg
from psycopg.types.json import Jsonb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from seed_workbench import (  # noqa: E402
    LETTER_DEFS,
    LETTER_WORDS,
    MORPHEME_DEFS,
    MORPHEME_WORDS,
    clean_word,
    validate_structure,
    word_spans,
)

ROOT = Path(__file__).resolve().parents[1]
DSN = os.environ.get("DATABASE_URL", "postgresql:///langlab")
NAMESPACE = UUID("9a7c3d2e-5b1f-4a6c-8d0e-2f4b6a8c0d1e")
DEMO = False
REVISION = "v2-jianying-ai-srt-2026-12-12"

SECTIONS = [
    {
        "label": "好销售员的核心特质",
        "paragraphs": [
            ("开场与嘉宾介绍", 1, 8),
            ("承诺与勇气", 9, 17),
            ("痛苦、健身房类比与成长", 18, 22),
            ("性格、内向者与后天训练", 23, 38),
        ],
    },
    {
        "label": "跟进、价值报价与信任",
        "paragraphs": [
            ("跟进节奏与销售流程", 39, 55),
            ("客户变冷后如何重启对话", 56, 61),
            ("价值型报价与降低风险", 62, 70),
        ],
    },
    {
        "label": "销售变迁、购买心理与东西方文化",
        "paragraphs": [
            ("销售今昔：信息与买方注意力的变化", 71, 81),
            ("情感购买与逻辑证明", 82, 98),
            ("健身类比：把价值说到对方身上", 99, 116),
            ("东西方商业文化：关系先行 vs 价值先行", 117, 135),
            ("技术、噪声与未来五年的获客方式", 136, 152),
        ],
    },
    {
        "label": "销售员的通病与销售经理的转型",
        "paragraphs": [
            ("销售员的通病：推销而不是帮助", 153, 170),
            ("销售经理：从看报表到做教练", 171, 181),
            ("从明星到“造星者”", 182, 194),
            ("陪访示范：让销售成为主角", 195, 208),
        ],
    },
]

SPEAKER_META = {
    "host": {"id": "ksenia", "label": "主持人", "color": "teal", "name": "Ksenia"},
    "guest": {"id": "nick", "label": "嘉宾", "color": "amber", "name": "Nick White"},
}

SUMMARY = {
    "who": "Ksenia 访谈 Nick White：30 年 B2B 销售经验、服务 Fortune 500 企业的销售教练。",
    "topic": "完整版访谈：好销售员的特质、跟进与报价、购买心理与东西方商业文化，以及销售经理如何从监工变成教练。",
    "key_points": [
        "承诺与勇气是好销售的头两个特质，还要能扛住成长中的痛苦",
        "跟进要围绕价值：客户变冷后先找原因，不要只发 checking-in 邮件",
        "强报价 = 对买方有价值 + 降低更换供应商的风险",
        "购买是情感决策，再用事实和逻辑证明；先讲影响，再讲参数",
        "销售经理要从看报表的监工变成过程中的教练和造星者",
    ],
    "why": "真实长访谈语速与口语现象；销售、谈判、管理语境；从具体案例理解抽象概念。",
}

SUMMARY_TEXT = (
    "谁：Ksenia 访谈 Nick White——30 年 B2B 销售教练，服务 Fortune 500 企业。"
    "主题：好销售员的特质、跟进与报价、购买心理与东西方商业文化，以及销售经理从监工到教练的转型。"
    "关键点：承诺与勇气；价值型跟进；强报价降低风险；情感购买、逻辑证明；经理做教练、造星者。"
    "为什么值得学：真实长访谈语速与口语现象；销售与管理语境；用具体案例理解抽象概念。"
)

QUESTIONS = [
    ("Q1", "Nick 认为好销售员的第一、第二特质分别是什么？", "commitment（承诺）与 courage（勇气）", 12, 0.97),
    ("Q2", "健身房类比说明了什么？", "教练先让学员暂时不舒服，才能让他变强；销售成长也要穿过痛苦。", 21, 0.95),
    ("Q3", "order taker 和 rainmaker 的区别是什么？", "接单者等线索上门；rainmaker 主动找目标公司、找对买方、创造机会。", 32, 0.94),
    ("Q4", "一个“强报价”需要满足哪两个条件？", "对买方有价值/收益；同时降低买方更换供应商的风险。", 66, 0.93),
    ("Q5", "购买到底是情感还是逻辑决策？", "先是情感决策，之后用事实和逻辑把它证明给自已看。", 91, 0.92),
    ("Q6", "销售经理最重要的角色转变是什么？", "从看报表的监工变成过程中的教练，从自己当明星变成造星者。", 187, 0.9),
]


def uid(*parts: str) -> UUID:
    return uuid5(NAMESPACE, ":".join(parts))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def main() -> None:
    with psycopg.connect(DSN) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        cur = conn.cursor()
        cur.execute(
            """
            SELECT ci.id, s.id AS segment_id, s.title, s.summary
            FROM core.content_items ci
            JOIN public.segments s ON s.id::text = ci.source_id
            WHERE ci.module = 'listening' AND ci.kind = 'segment'
              AND (ci.metadata->>'is_default')::boolean IS TRUE
            ORDER BY s.idx DESC
            LIMIT 1
            """
        )
        material = cur.fetchone()
        if material is None:
            raise SystemExit("default segment not found; run db/seed_full_draft.py first")
        material_id, segment_id, material_title, _material_summary = material

        cur.execute(
            """
            SELECT u.id, u.idx, u.start_seconds, u.end_seconds, u.text,
                   sp.role, sp.display_name, sp.color
            FROM public.utterances u
            JOIN public.speakers sp ON sp.id = u.speaker_id
            WHERE u.segment_id = %s
            ORDER BY u.idx
            """,
            (segment_id,),
        )
        utterances = cur.fetchall()
        if len(utterances) != 208:
            raise SystemExit(f"expected 208 utterances, got {len(utterances)}")
        utterance_by_idx = {row[1]: row for row in utterances}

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
        if len(words) != 4455:
            raise SystemExit(f"expected 4455 word occurrences, got {len(words)}")
        words_by_utterance: dict[UUID, list[tuple]] = defaultdict(list)
        for word in words:
            words_by_utterance[word[1]].append(word)

        # -- knowledge versions for this material only ----------------------
        knowledge_item_id = uid("content-item", "workbench-knowledge-roots-full")
        cur.execute(
            """
            INSERT INTO core.content_items (id, module, kind, source_id, metadata)
            VALUES (%s, 'guidance', 'knowledge_entry', 'workbench-roots-full-v1', %s)
            ON CONFLICT (id) DO UPDATE SET metadata = EXCLUDED.metadata
            """,
            (
                knowledge_item_id,
                Jsonb({"draft": False, "demo": False, "label": "剪映 AI v2 L4 dictionary", "revision": REVISION}),
            ),
        )
        definitions: dict[str, tuple[str, str, str]] = {}
        definitions.update(MORPHEME_DEFS)
        definitions.update(LETTER_DEFS)
        definition_refs: dict[str, UUID] = {}
        for version_no, (key, (entry_type, gloss, definition)) in enumerate(
            definitions.items(), start=1
        ):
            version_id = uid("knowledge-version", "full", key)
            payload = {
                "key": key,
                "type": entry_type,
                "gloss": gloss,
                "definition": definition,
                "language": "en",
                "draft": False,
                "revision": REVISION,
                "demo": False,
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

        # -- one stable structure version ----------------------------------
        version_id = uid("structure-version", str(material_id), "cut-0-1-jianying-ai-v2")
        cur.execute("SELECT version_no FROM core.content_versions WHERE id = %s", (version_id,))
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
                Jsonb({"schema_version": "workbench-cut-0-1-v1", "demo_structure": DEMO}),
                sha256_text("workbench-cut-0-1-jianying-ai-v2"),
            ),
        )
        cur.execute(
            "UPDATE core.content_versions SET status = 'superseded' "
            "WHERE content_item_uuid = %s AND kind = 'structure' AND id <> %s AND status = 'published'",
            (material_id, version_id),
        )
        cur.execute(
            "DELETE FROM core.structure_segments WHERE content_version_id = %s", (version_id,)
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
            text=material_title or "完整版 · 剪映 AI 字幕 v2（自动识别 + 机翻）",
            label="完整版 · 剪映 AI 字幕 v2（自动识别 + 机翻）",
            metadata={"demo_material": False, "draft": False, "revision": REVISION},
        )

        sentence_nodes: dict[int, dict] = {}
        l4_words_done: set[str] = set()
        letter_words_done: set[str] = set()

        for section_index, section in enumerate(SECTIONS, start=1):
            first_sentence = utterance_by_idx[section["paragraphs"][0][1]]
            last_sentence = utterance_by_idx[section["paragraphs"][-1][2]]
            section_node = add_node(
                f"s{section_index}",
                "chapter",
                parent=root,
                ordinal=section_index,
                start_ms=int(first_sentence[2] * 1000),
                end_ms=int(last_sentence[3] * 1000),
                label=section["label"],
                metadata={"draft": False, "revision": REVISION},
            )
            for paragraph_index, (label, start_idx, end_idx) in enumerate(
                section["paragraphs"], start=1
            ):
                paragraph_utterances = [utterance_by_idx[i] for i in range(start_idx, end_idx + 1)]
                paragraph = add_node(
                    f"p{paragraph_index}",
                    "paragraph",
                    parent=section_node,
                    ordinal=paragraph_index - 1,
                    start_ms=int(paragraph_utterances[0][2] * 1000),
                    end_ms=int(paragraph_utterances[-1][3] * 1000),
                    label=label,
                    metadata={"draft": False, "revision": REVISION},
                )
                for sentence in paragraph_utterances:
                    (
                        sentence_id,
                        sentence_idx,
                        sentence_start,
                        sentence_end,
                        sentence_text,
                        role,
                        _name,
                        _color,
                    ) = sentence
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
                        metadata={"draft": False, "revision": REVISION, "utterance_idx": sentence_idx},
                    )
                    sentence_nodes[sentence_idx] = sentence_node

                    surfaces = [w[5] for w in sentence_words]
                    spans = word_spans(sentence_text, surfaces)
                    sentence_start_ms = int(sentence_start * 1000)
                    sentence_end_ms = int(sentence_end * 1000)
                    timed_words: list[tuple[int, int]] = []
                    previous_end = sentence_start_ms
                    for word in sentence_words:
                        start_ms = min(max(int(word[3] * 1000), previous_end), sentence_end_ms - 1)
                        end_ms = max(start_ms + 1, min(int(word[4] * 1000), sentence_end_ms))
                        timed_words.append((start_ms, end_ms))
                        previous_end = end_ms
                    index = 0
                    chunk_no = 0
                    while index < len(sentence_words):
                        take = 0
                        while index + take < len(sentence_words) and take < 4:
                            take += 1
                            surface = sentence_words[index + take - 1][5].strip()
                            if surface.endswith((",", ".", "?", "!", ";", ":")) and take >= 2:
                                break
                        chunk_words = sentence_words[index : index + take]
                        chunk_spans = spans[index : index + take]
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
                            start_ms=timed_words[index][0],
                            end_ms=timed_words[index + take - 1][1],
                            text=chunk_text,
                            char_start=chunk_char_start,
                            char_end=chunk_char_end,
                            token_start=chunk_words[0][2],
                            token_end=chunk_words[-1][2],
                            speaker=speaker,
                            metadata={"draft": False, "revision": REVISION},
                        )
                        for offset, word in enumerate(chunk_words):
                            word_span = chunk_spans[offset]
                            word_start = word_span[0] if word_span else None
                            word_end = word_span[1] if word_span else None
                            word_text = (
                                sentence_text[word_start:word_end] if word_span else word[5]
                            )
                            word_node = add_node(
                                f"w{offset}",
                                "word",
                                parent=chunk,
                                ordinal=offset,
                                start_ms=timed_words[index + offset][0],
                                end_ms=timed_words[index + offset][1],
                                text=word_text,
                                char_start=word_start,
                                char_end=word_end,
                                token_start=word[2],
                                token_end=word[2],
                                primary_token_id=word[0],
                                speaker=speaker,
                                metadata={"draft": False, "revision": REVISION, "surface": word[5]},
                            )
                            bare = clean_word(word[5])
                            if (
                                bare in MORPHEME_WORDS
                                and bare not in l4_words_done
                                and word_start is not None
                            ):
                                l4_words_done.add(bare)
                                for sub_index, (part_key, sub_start, sub_end) in enumerate(
                                    MORPHEME_WORDS[bare]
                                ):
                                    add_node(
                                        f"r{sub_index}",
                                        "morpheme",
                                        parent=word_node,
                                        ordinal=sub_index,
                                        start_ms=timed_words[index + offset][0],
                                        end_ms=timed_words[index + offset][1],
                                        text=bare[sub_start:sub_end],
                                        char_start=word_start + sub_start,
                                        char_end=word_start + sub_end,
                                        token_start=word[2],
                                        token_end=word[2],
                                        definition_ref=definition_refs[part_key],
                                        speaker=speaker,
                                        metadata={
                                            "draft": False,
                                            "revision": REVISION,
                                            "axis": "morpheme",
                                            "part": part_key,
                                            "definition_key": part_key,
                                        },
                                    )
                            if (
                                bare in {entry[0] for entry in LETTER_WORDS}
                                and bare not in letter_words_done
                                and word_start is not None
                            ):
                                entry = next(item for item in LETTER_WORDS if item[0] == bare)
                                _, cluster_key, sub_start, sub_end = entry
                                letter_words_done.add(bare)
                                add_node(
                                    "c0",
                                    "letter_cluster",
                                    parent=word_node,
                                    ordinal=0,
                                    start_ms=timed_words[index + offset][0],
                                    end_ms=timed_words[index + offset][1],
                                    text=bare[sub_start:sub_end],
                                    char_start=word_start + sub_start,
                                    char_end=word_start + sub_end,
                                    token_start=word[2],
                                    token_end=word[2],
                                    definition_ref=definition_refs[cluster_key],
                                    speaker=speaker,
                                    metadata={
                                        "draft": False,
                                        "revision": REVISION,
                                        "axis": "letter_cluster",
                                        "part": cluster_key,
                                        "definition_key": cluster_key,
                                    },
                                )
                        index += take
                        chunk_no += 1

        validate_structure(rows)

        counts = defaultdict(int)
        for node in rows:
            counts[node["level"]] += 1
        expected = {
            "material": 1,
            "chapter": 4,
            "paragraph": 16,
            "sentence": 208,
            "morpheme": 18,
            "letter_cluster": 10,
        }
        for level, target in expected.items():
            actual = counts[level]
            if actual != target:
                raise SystemExit(f"{level} count {actual} != {target}")
        if not (counts["chunk"] > 1000 and counts["word"] == 4455):
            raise SystemExit(f"unexpected chunk/word counts: {dict(counts)}")

        questions = [
            {
                "id": key,
                "question": question,
                "answer": answer,
                "answer_source_segment_uid": str(sentence_nodes[cue_id]["segment_uid"]),
                "anchor_uid": str(sentence_nodes[cue_id]["segment_uid"]),
                "confidence": confidence,
            }
            for key, question, answer, cue_id, confidence in QUESTIONS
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
            "schema_version": "workbench-cut-0-1-v1",
            "demo_structure": DEMO,
            "demo_material": DEMO,
            "draft": False,
            "draft_note": None,
            "revision": REVISION,
            "node_count": len(rows),
            "counts": dict(sorted(counts.items())),
            "summary": SUMMARY,
            "questions": questions,
            "speakers": speakers,
            "source": "jianying_ai_subtitles",
            "source_verification": "unverified",
            "l4": {
                "status": "sample_dictionary",
                "morpheme_words": sorted(MORPHEME_WORDS),
                "letter_cluster_words": sorted(entry[0] for entry in LETTER_WORDS),
                "note": "只有编辑词典中已有的词才生成 morpheme / letter_cluster 子节点；其他词不生成 L4 节点，也不虚构释义。",
            },
            "coverage": {
                "first_start_ms": int(utterances[0][2] * 1000),
                "last_end_ms": int(utterances[-1][3] * 1000),
                "duration_ms": total_ms,
            },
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
            "UPDATE public.segments SET summary = %s, metadata = metadata || %s WHERE id = %s",
            (
                SUMMARY_TEXT,
                Jsonb({"structure": "workbench-cut-0-1-jianying-ai-v2", "node_count": len(rows)}),
                segment_id,
            ),
        )
        cur.execute(
            "UPDATE core.content_items SET metadata = metadata || %s WHERE id = %s",
            (
                Jsonb(
                    {
                        "structure_counts": dict(sorted(counts.items())),
                        "node_count": len(rows),
                    }
                ),
                material_id,
            ),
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
                    review_status, flags, metadata,
                    speaker_id, speaker_label, speaker_color_token, overlap
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, 'en',
                    %s, %s, %s, 'import', %s, 'approved', %s, %s,
                    %s, %s, %s, %s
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
                    0.95,
                    Jsonb({"draft": False, "revision": REVISION}),
                    Jsonb(node["metadata"]),
                    node["speaker_id"],
                    node["speaker_label"],
                    node["speaker_color_token"],
                    node["overlap"],
                ),
            )

        conn.commit()
        print(f"seeded structure version {version_id} (v{version_no}) with {len(rows)} nodes")
        print("counts:", dict(sorted(counts.items())))
        print("material:", material_id, "segment:", segment_id)


if __name__ == "__main__":
    main()
