#!/usr/bin/env python3
"""Seed the listening MVP: comprehension preview + multi-level alignment anchors.

This script builds *approximate* word/chunk/sentence/phenomenon anchors from the
already-aligned Segment 01 corpus. It never deletes learner events or human
verified units. Rule-generated units are deterministic UUIDv5 rows so repeated
runs update in place instead of duplicating data.

Usage:
    python3 db/seed_listening.py [--segment-id UUID]

The generation pipeline is intentionally split into pure functions so the same
builder can later be replaced by forced alignment + LLM analysis without
changing the database contract.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import psycopg

ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = uuid.UUID("5d8a2e52-5e7b-4a1c-9a06-6f4f2d3f0f01")
SEED_VERSION = "rule-v1"

DEFAULT_DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql:///langlab").replace(
    "postgresql+psycopg://", "postgresql://", 1
)


def _plain_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def uid(*parts: object) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, ":".join(str(part) for part in parts))


def ms(seconds: float) -> int:
    return max(1, round(float(seconds) * 1000))


def clean_word(surface: str) -> str:
    return surface.strip().strip(".,!?;:\"“”")


def join_words(words: Iterable[dict], *, spoken: bool = False) -> str:
    text = ""
    for word in words:
        surface = word["surface"] if spoken else word["surface"]
        if not text:
            text = surface
        elif surface[0] in ",.!?;:":
            text += surface
        else:
            text += " " + surface
    return re.sub(r"\s+", " ", text).strip()


EXPANSIONS = {
    "i'm": "I am",
    "it's": "it is",
    "let's": "let us",
    "they've": "they have",
    "you're": "you are",
    "that's": "that is",
    "we'll": "we will",
    "i'll": "I will",
    "don't": "do not",
    "doesn't": "does not",
    "didn't": "did not",
    "can't": "cannot",
    "won't": "will not",
    "isn't": "is not",
    "aren't": "are not",
    "couldn't": "could not",
    "wouldn't": "would not",
    "should've": "should have",
    "we've": "we have",
    "you've": "you have",
    "they're": "they are",
    "there's": "there is",
    "what's": "what is",
    "he's": "he is",
    "she's": "she is",
    "who's": "who is",
    "somebody's": "somebody is",
    "someone's": "someone is",
    "gonna": "going to",
    "wanna": "want to",
    "gotta": "got to",
    "kinda": "kind of",
    "sorta": "sort of",
    "outta": "out of",
    "'cause": "because",
    "y'know": "you know",
}

CONTRACTION_EXPANSIONS = {
    key: value for key, value in EXPANSIONS.items() if "'" in key and key not in {"'cause", "y'know"}
}

WEAK_FORMS = {
    "to": "tə",
    "for": "fə",
    "and": "ən",
    "of": "əv",
    "a": "ə",
    "the": "ðə",
    "can": "kən",
    "have": "həv",
    "was": "wəz",
    "were": "wə",
    "at": "ət",
    "than": "ðən",
    "that": "ðət",
}


@dataclass(frozen=True)
class PhenRule:
    kind: str
    canonical: str
    spoken: str
    note: str
    max_hits: int = 3


MULTIWORD_RULES: list[tuple[tuple[str, ...], PhenRule]] = [
    (("going", "to"), PhenRule("contraction", "going to", "gonna", "口语缩略：going to → gonna", 4)),
    (("want", "to"), PhenRule("contraction", "want to", "wanna", "口语缩略：want to → wanna", 3)),
    (("got", "to"), PhenRule("contraction", "got to", "gotta", "口语缩略：got to → gotta", 3)),
    (("kind", "of"), PhenRule("contraction", "kind of", "kinda", "口语缩略：kind of → kinda", 2)),
    (("sort", "of"), PhenRule("contraction", "sort of", "sorta", "口语缩略：sort of → sorta", 2)),
    (("out", "of"), PhenRule("flapping", "out of", "outta", "闪音/缩略：out of → outta", 2)),
    (("you", "know"), PhenRule("filler", "you know", "y'know", "语气词/话语标记：you know", 2)),
    (("do", "you"), PhenRule("assimilation", "do you", "d'you", "同化：/d/ + /j/ → /dʒ/", 2)),
    (("that", "you"), PhenRule("assimilation", "that you", "that'cha", "同化：/t/ + /j/ → /tʃ/", 1)),
    (("don't", "have"), PhenRule("elision", "don't have", "don'‿have", "省音：/t/ 在 /h/ 前常脱落", 1)),
    (("first", "thing"), PhenRule("elision", "first thing", "firs' thing", "省音：/t/ 在 /θ/ 前常脱落", 1)),
    (("what", "makes"), PhenRule("elision", "what makes", "wha' makes", "省音：/t/ 在 /m/ 前常脱落", 1)),
    (("just", "handling"), PhenRule("elision", "just handling", "jus' handling", "省音：/t/ 在 /h/ 前脱落", 1)),
    (("went", "into"), PhenRule("elision", "went into", "wen' into", "省音：/t/ 在 /ɪ/ 前脱落", 1)),
    (("that", "type"), PhenRule("elision", "that type", "tha' type", "省音：/t/ 在 /t/ 前只做一次爆破", 1)),
    (("better", "shape"), PhenRule("flapping", "better shape", "bedder shape", "闪音：美音 /t/ → /d/", 1)),
    (("a", "lot", "of"), PhenRule("flapping", "a lot of", "a lodda", "闪音 + 弱读：lot of → lodda", 1)),
    (("get", "it"), PhenRule("flapping", "get it", "geddit", "闪音 + 连读：get it → geddit", 1)),
    (("would", "be"), PhenRule("linking", "would be", "would‿be", "连读：辅音 + 辅音，/d/ 与 /b/ 过渡", 2)),
    (("be", "a"), PhenRule("linking", "be a", "be‿a", "连读：元音 + 元音之间加入 /j/ 滑音", 3)),
    (("try", "a"), PhenRule("linking", "try a", "try‿a", "连读：元音 + 元音加入 /j/ 滑音", 2)),
    (("career", "in"), PhenRule("linking", "career in", "career‿in", "连读：/r/ 与元音连接", 1)),
    (("that's", "a"), PhenRule("linking", "that's a", "that's‿a", "连读：/s/ + /ə/", 2)),
    (("work", "through"), PhenRule("linking", "work through", "work‿through", "连读：/k/ + /θ/ 过渡", 1)),
    (("talk", "to"), PhenRule("linking", "talk to", "talk‿to", "连读：/k/ + /t/ 过渡", 1)),
    (("with", "over"), PhenRule("linking", "with over", "with‿over", "连读：/ð/ + 元音", 1)),
    (("at", "their"), PhenRule("linking", "at their", "at‿their", "连读：/t/ + /ð/ 过渡", 1)),
    (("in", "a"), PhenRule("linking", "in a", "in‿a", "连读：/n/ + /ə/", 2)),
    (("of", "a"), PhenRule("linking", "of a", "of‿a", "连读：/v/ + /ə/", 2)),
    (("on", "a"), PhenRule("linking", "on a", "on‿a", "连读：/n/ + /ə/", 1)),
    (("for", "a"), PhenRule("linking", "for a", "for‿a", "连读：/r/ + /ə/", 1)),
]


def expand_text(text: str) -> str:
    """Expand common contractions so learners see a full standard form."""

    def replacer(match: re.Match[str]) -> str:
        token = match.group(0)
        replacement = EXPANSIONS.get(token.lower())
        if replacement is None:
            return token
        if token[:1].isupper():
            return replacement[:1].upper() + replacement[1:]
        return replacement

    # "he's been" is a perfect tense (he has been), not "he is been".
    text = re.sub(r"\b(he|she|it)'s been\b", r"\1 has been", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(he|she|it)'s got\b", r"\1 has got", text, flags=re.IGNORECASE)
    pattern = re.compile(r"\b(" + "|".join(re.escape(key) for key in sorted(EXPANSIONS, key=len, reverse=True)) + r")\b", re.IGNORECASE)
    return pattern.sub(replacer, text)


def normalize_word(surface: str) -> str:
    return clean_word(surface).lower()


def find_sequence(words: list[dict], pattern: tuple[str, ...], start: int = 0) -> int | None:
    for index in range(start, len(words) - len(pattern) + 1):
        if all(normalize_word(words[index + offset]["surface"]) == pattern[offset] for offset in range(len(pattern))):
            return index
    return None


def chunk_utterance(words: list[dict], max_words: int = 4) -> list[list[dict]]:
    chunks: list[list[dict]] = []
    current: list[dict] = []
    for index, word in enumerate(words):
        current.append(word)
        surface = word["surface"]
        next_gap = 0.0
        if index + 1 < len(words):
            next_gap = float(words[index + 1]["start_seconds"]) - float(word["end_seconds"])
        boundary = (
            surface.endswith((",", ".", "?", "!", ":", ";"))
            or next_gap >= 0.32
            or len(current) >= max_words
        )
        if boundary:
            chunks.append(current)
            current = []
    if current:
        if chunks and len(current) == 1 and len(chunks[-1]) < max_words:
            chunks[-1].extend(current)
        else:
            chunks.append(current)
    return chunks


def _phenomenon_row(
    *,
    segment_id: str,
    utterance: dict,
    sentence_uid: uuid.UUID,
    ordinal: int,
    words: list[dict],
    start_index: int,
    end_index: int,
    kind: str,
    canonical: str,
    spoken: str,
    note: str,
) -> dict[str, Any]:
    span = words[start_index : end_index + 1]
    start_ms = ms(span[0]["start_seconds"])
    end_ms = ms(span[-1]["end_seconds"])
    return {
        "id": str(uid(segment_id, "phenomenon", ordinal, kind, start_ms)),
        "segment_id": segment_id,
        "utterance_id": utterance["id"],
        "parent_id": str(sentence_uid),
        "level": "phenomenon",
        "ordinal": ordinal,
        "start_ms": start_ms,
        "end_ms": max(start_ms + 1, end_ms),
        "text": canonical,
        "spoken_text": spoken,
        "phenomenon_kind": kind,
        "source": "rule",
        "confidence": 0.60 if kind in {"linking", "weak_form"} else 0.72,
        "is_verified": False,
        "metadata": json.dumps(
            {
                "note": note,
                "seed_version": SEED_VERSION,
                "word_indexes": [span[0]["idx"], span[-1]["idx"]],
            },
            ensure_ascii=False,
        ),
        "word_ids": [word["id"] for word in span],
    }


def build_phenomena(segment_id: str, utterances: list[dict], sentence_uids: dict[str, uuid.UUID]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    used_spans: set[tuple[str, int, int]] = set()
    hit_counts: dict[str, int] = defaultdict(int)

    for utterance in utterances:
        words = utterance["words"]
        if not words:
            continue
        uid_sentence = sentence_uids[utterance["id"]]

        # Multi-word rules first: more informative than a raw contraction.
        for pattern, rule in MULTIWORD_RULES:
            if hit_counts[rule.kind + "|" + rule.spoken] >= rule.max_hits:
                continue
            start = 0
            while True:
                found = find_sequence(words, pattern, start)
                if found is None:
                    break
                span_key = (utterance["id"], found, found + len(pattern) - 1)
                if span_key not in used_spans:
                    used_spans.add(span_key)
                    rows.append(
                        {
                            "utterance": utterance,
                            "sentence_uid": uid_sentence,
                            "start_index": found,
                            "end_index": found + len(pattern) - 1,
                            "rule": rule,
                        }
                    )
                    hit_counts[rule.kind + "|" + rule.spoken] += 1
                start = found + len(pattern)

        # Single-word contractions.
        for index, word in enumerate(words):
            normalized = normalize_word(word["surface"])
            expansion = CONTRACTION_EXPANSIONS.get(normalized)
            if expansion is None:
                continue
            span_key = (utterance["id"], index, index)
            if span_key in used_spans:
                continue
            used_spans.add(span_key)
            rows.append(
                {
                    "utterance": utterance,
                    "sentence_uid": uid_sentence,
                    "start_index": index,
                    "end_index": index,
                    "rule": PhenRule("contraction", expansion, word["surface"], "缩略形式：书面完整形式 vs 口语形式", 99),
                }
            )

        # Fillers / discourse markers.
        filler_targets = {
            "well": ("well", "well", "语气词/开场缓冲"),
            "actually": ("actually", "actually", "语气词：补充/修正"),
            "uh": ("uh", "əː", "犹豫填充词"),
        }
        for index, word in enumerate(words):
            normalized = normalize_word(word["surface"])
            if normalized in filler_targets and hit_counts["filler|" + normalized] < 2:
                span_key = (utterance["id"], index, index)
                if span_key in used_spans:
                    continue
                used_spans.add(span_key)
                canonical, spoken, note = filler_targets[normalized]
                rows.append(
                    {
                        "utterance": utterance,
                        "sentence_uid": uid_sentence,
                        "start_index": index,
                        "end_index": index,
                        "rule": PhenRule("filler", canonical, spoken, note, 2),
                    }
                )
                hit_counts["filler|" + normalized] += 1

        # Weak forms: a small, curated sample instead of annotating all 300+.
        for index, word in enumerate(words):
            normalized = normalize_word(word["surface"])
            weak = WEAK_FORMS.get(normalized)
            if weak is None or hit_counts["weak_form|" + normalized] >= 2:
                continue
            span_key = (utterance["id"], index, index)
            if span_key in used_spans:
                continue
            used_spans.add(span_key)
            rows.append(
                {
                    "utterance": utterance,
                    "sentence_uid": uid_sentence,
                    "start_index": index,
                    "end_index": index,
                    "rule": PhenRule("weak_form", word["surface"], weak, "弱读：功能词在非重读位置常弱化", 2),
                }
            )
            hit_counts["weak_form|" + normalized] += 1

    # One explicit self-repair example: cues 55/56 restate the same idea.
    for utterance in utterances:
        if utterance["idx"] == 56 and utterance["words"]:
            rows.append(
                {
                    "utterance": utterance,
                    "sentence_uid": sentence_uids[utterance["id"]],
                    "start_index": 0,
                    "end_index": len(utterance["words"]) - 1,
                    "rule": PhenRule(
                        "self_repair",
                        utterance["text"],
                        utterance["text"],
                        "自我修正/重述：前一句用 person，下一句改成 personality",
                        1,
                    ),
                }
            )

    rows.sort(key=lambda item: (ms(item["utterance"]["words"][item["start_index"]]["start_seconds"]), item["start_index"]))
    result: list[dict[str, Any]] = []
    for ordinal, item in enumerate(rows):
        result.append(
            _phenomenon_row(
                segment_id=segment_id,
                utterance=item["utterance"],
                sentence_uid=item["sentence_uid"],
                ordinal=ordinal,
                words=item["utterance"]["words"],
                start_index=item["start_index"],
                end_index=item["end_index"],
                kind=item["rule"].kind,
                canonical=item["rule"].canonical,
                spoken=item["rule"].spoken,
                note=item["rule"].note,
            )
        )
    return result


def build_preview(segment: dict) -> dict[str, Any]:
    return {
        "id": str(uid(segment["id"], "preview", "v1")),
        "segment_id": segment["id"],
        "version": "v1",
        "title": "先看懂，再听懂：销售教练谈「好销售的特质」",
        "summary": (
            "Nick White 是有 30 年经验的 B2B 销售教练。这段 3 分 45 秒的访谈围绕三个问题："
            "好销售的第一特质是什么？性格内向能不能做销售？中国市场的「订单承接者」"
            "与真正的「rainmaker」有什么区别？先看结构，再进入精听，你会更容易抓住论证链。"
        ),
        "structure": [
            {"label": "01 · 开场与提问", "start": 0.0, "end": 26.2, "gist": "Ksenia 介绍嘉宾，抛出 What makes a good salesman?"},
            {"label": "02 · 承诺与勇气", "start": 26.2, "end": 44.0, "gist": "commitment 第一，courage 第二；没有承诺可预测失败。"},
            {"label": "03 · 痛苦与成长", "start": 44.0, "end": 106.6, "gist": "用健身房类比：教练先让你不舒服，才能让你更强。"},
            {"label": "04 · 性格与内向者", "start": 106.6, "end": 143.0, "gist": "性格有影响，但不是命运；内向者也能被训练。"},
            {"label": "05 · 重新定义销售", "start": 143.0, "end": 190.0, "gist": "order taker vs rainmaker：主动找客户、创造机会的人。"},
            {"label": "06 · 训练与收束", "start": 190.0, "end": 224.6, "gist": "脚本、电话、邮件、买方心理都可以训练。"},
        ],
        "key_points": [
            {
                "text": "承诺（commitment）是第一特质：愿意为做到最好而投入。",
                "standard": "If somebody is going to be good at sales, they have got to commit to the task to be the best.",
                "spoken": "If somebody's going to be good at sales, they've got to commit to the task to be the best.",
                "start": 28.82,
                "end": 33.8,
            },
            {
                "text": "勇气（courage）是第二特质：敢试新策略、新战术。",
                "standard": "They have to be brave enough to try new strategies and new tactics.",
                "spoken": "They have to be brave enough to try new strategies and new tactics.",
                "start": 44.74,
                "end": 49.42,
            },
            {
                "text": "销售像健身：暂时的痛苦（pain）是变强的过程。",
                "standard": "I am going to make you uncomfortable temporarily to make you stronger.",
                "spoken": "I'm going to make you uncomfortable temporarily to make you stronger.",
                "start": 86.88,
                "end": 90.96,
            },
            {
                "text": "性格有影响，但不是决定因素。",
                "standard": "It definitely is easier for some people, harder for other people.",
                "spoken": "And it definitely is easier for some people, harder for other people.",
                "start": 135.4,
                "end": 139.08,
            },
            {
                "text": "真正的销售不是接单，而是主动创造机会。",
                "standard": "But when it comes to true salespeople, these are rainmakers.",
                "spoken": "But when it comes to true salespeople, these are rainmakers.",
                "start": 166.84,
                "end": 170.94,
            },
            {
                "text": "内向者可以通过脚本、电话、邮件和买方心理训练成为顶尖销售。",
                "standard": "And once they got that, these introverts turned into top salespeople.",
                "spoken": "And once they got that, these introverts turned into top salespeople.",
                "start": 207.76,
                "end": 212.12,
            },
        ],
        "quiz": [
            {
                "id": "q1",
                "question": "Nick 认为好销售的第一特质是什么？",
                "options": ["Courage", "Commitment", "Personality", "Experience"],
                "answer_index": 1,
                "explanation": "他说 commitment is number one，courage is number two。",
                "start": 26.18,
                "end": 42.86,
            },
            {
                "id": "q2",
                "question": "Nick 为什么用健身房做类比？",
                "options": [
                    "销售需要体力",
                    "教练要先让学员不舒服，才能让其更强",
                    "销售像健身一样需要买装备",
                    "他想转行做健身教练",
                ],
                "answer_index": 1,
                "explanation": "I'm gonna put you through pain... to make you stronger.",
                "start": 83.22,
                "end": 90.96,
            },
            {
                "id": "q3",
                "question": "Nick 对内向者做销售的结论是什么？",
                "options": [
                    "内向者不适合销售",
                    "内向者只能做后台",
                    "内向者经过训练可以成为顶尖销售",
                    "只有外向者能成为 rainmaker",
                ],
                "answer_index": 2,
                "explanation": "these introverts turned into top salespeople；销售能力可以被训练。",
                "start": 200.3,
                "end": 215.98,
            },
        ],
        "mind_map": {
            "root": "A good salesperson",
            "branches": [
                {"label": "Commitment", "note": "第一特质", "children": [{"label": "task", "start": 28.82}, {"label": "be the best", "start": 30.0}, {"label": "predict failure", "start": 38.84}]},
                {"label": "Courage", "note": "第二特质", "children": [{"label": "new strategies", "start": 44.74}, {"label": "new tactics", "start": 46.5}]},
                {"label": "Pain tolerance", "note": "健身房类比", "children": [{"label": "uncomfortable", "start": 86.88}, {"label": "stronger", "start": 89.0}, {"label": "results", "start": 93.41}]},
                {"label": "Personality", "note": "有影响，非命运", "children": [{"label": "introvert", "start": 116.58}, {"label": "easier/harder", "start": 135.4}]},
                {"label": "True sales", "note": "定义销售", "children": [{"label": "order taker", "start": 149.0}, {"label": "rainmaker", "start": 166.84}, {"label": "create opportunity", "start": 176.0}]},
                {"label": "Training", "note": "可训练", "children": [{"label": "scripts", "start": 193.6}, {"label": "buyer psychology", "start": 200.3}, {"label": "top salespeople", "start": 207.76}]},
            ],
        },
        "glossary": [
            {"term": "commitment", "zh": "承诺、投入", "note": "愿意为长期目标持续付出。"},
            {"term": "courage", "zh": "勇气", "note": "敢试新策略、新战术。"},
            {"term": "rainmaker", "zh": "带来业绩的人", "note": "主动开发客户、创造机会的销售。"},
            {"term": "order taker", "zh": "接单者", "note": "等待线索上门、处理已有订单的人。"},
            {"term": "prospective customer", "zh": "潜在客户", "note": "尚未成交但可能购买的人。"},
            {"term": "introvert", "zh": "内向者", "note": "从独处/小范围社交中恢复能量的人。"},
            {"term": "voicemail script", "zh": "语音留言话术", "note": "打电话未接通时留下的标准化留言。"},
            {"term": "buyer psychology", "zh": "买方心理", "note": "理解客户为什么说、为什么做。"},
        ],
        "estimated_seconds": 240,
        "status": "published",
        "source": "human",
    }


def fetch_segment(conn: psycopg.Connection, segment_id: str | None) -> dict:
    if segment_id is None:
        row = conn.execute(
            "SELECT id FROM segments WHERE deleted_at IS NULL ORDER BY idx LIMIT 1"
        ).fetchone()
        if row is None:
            raise SystemExit("no segment found; run db/seed_seg01.py first")
        segment_id = str(row[0])
    segment = conn.execute(
        """
        SELECT s.id, s.idx, s.title, s.summary, s.start_seconds, s.end_seconds,
               v.title AS source_title
        FROM segments s JOIN video_sources v ON v.id = s.video_source_id
        WHERE s.id = %s AND s.deleted_at IS NULL
        """,
        (segment_id,),
    ).fetchone()
    if segment is None:
        raise SystemExit(f"segment {segment_id} not found")
    return {
        "id": str(segment[0]),
        "idx": segment[1],
        "title": segment[2],
        "summary": segment[3],
        "start_seconds": float(segment[4]),
        "end_seconds": float(segment[5]),
        "source_title": segment[6],
    }


def fetch_utterances(conn: psycopg.Connection, segment_id: str) -> list[dict]:
    utterances = conn.execute(
        """
        SELECT u.id, u.idx, u.start_seconds, u.end_seconds, u.text,
               sp.display_name, sp.color
        FROM utterances u JOIN speakers sp ON sp.id = u.speaker_id
        WHERE u.segment_id = %s ORDER BY u.idx
        """,
        (segment_id,),
    ).fetchall()
    words = conn.execute(
        """
        SELECT wo.id, wo.utterance_id, wo.idx, wo.start_seconds, wo.end_seconds,
               wo.surface, wo.confidence, wo.is_uncertain, w.id AS word_id,
               w.lemma, w.display_form
        FROM word_occurrences wo
        JOIN words w ON w.id = wo.word_id
        JOIN utterances u ON u.id = wo.utterance_id
        WHERE u.segment_id = %s
        ORDER BY wo.idx
        """,
        (segment_id,),
    ).fetchall()
    by_utterance: dict[str, list[dict]] = defaultdict(list)
    for row in words:
        by_utterance[str(row[1])].append(
            {
                "id": str(row[0]),
                "utterance_id": str(row[1]),
                "idx": row[2],
                "start_seconds": float(row[3]),
                "end_seconds": float(row[4]),
                "surface": row[5],
                "confidence": float(row[6]) if row[6] is not None else None,
                "is_uncertain": bool(row[7]),
                "word_id": str(row[8]),
                "lemma": row[9],
                "display_form": row[10],
            }
        )
    result = []
    for row in utterances:
        result.append(
            {
                "id": str(row[0]),
                "idx": row[1],
                "start_seconds": float(row[2]),
                "end_seconds": float(row[3]),
                "text": row[4],
                "speaker": row[5],
                "speaker_color": row[6],
                "words": by_utterance.get(str(row[0]), []),
            }
        )
    return result


def build_units(segment: dict, utterances: list[dict]) -> tuple[list[dict], list[tuple[str, str, int]]]:
    segment_id = segment["id"]
    units: list[dict] = []
    links: list[tuple[str, str, int]] = []
    sentence_uids: dict[str, uuid.UUID] = {}

    for utterance in utterances:
        sentence_uid = uid(segment_id, "sentence", utterance["idx"])
        sentence_uids[utterance["id"]] = sentence_uid
        units.append(
            {
                "id": str(sentence_uid),
                "segment_id": segment_id,
                "utterance_id": utterance["id"],
                "parent_id": None,
                "level": "sentence",
                "ordinal": utterance["idx"],
                "start_ms": ms(utterance["start_seconds"]),
                "end_ms": ms(utterance["end_seconds"]),
                "text": expand_text(utterance["text"]),
                "spoken_text": utterance["text"],
                "phenomenon_kind": None,
                "source": "asr",
                "confidence": 0.95,
                "is_verified": False,
                "metadata": json.dumps(
                    {"speaker": utterance["speaker"], "seed_version": SEED_VERSION},
                    ensure_ascii=False,
                ),
                "word_ids": [word["id"] for word in utterance["words"]],
            }
        )

    chunk_ordinal = 0
    word_ordinal = 0
    for utterance in utterances:
        sentence_uid = sentence_uids[utterance["id"]]
        chunks = chunk_utterance(utterance["words"])
        for chunk in chunks:
            chunk_uid = uid(segment_id, "chunk", chunk_ordinal)
            units.append(
                {
                    "id": str(chunk_uid),
                    "segment_id": segment_id,
                    "utterance_id": utterance["id"],
                    "parent_id": str(sentence_uid),
                    "level": "chunk",
                    "ordinal": chunk_ordinal,
                    "start_ms": ms(chunk[0]["start_seconds"]),
                    "end_ms": ms(chunk[-1]["end_seconds"]),
                    "text": expand_text(join_words(chunk)),
                    "spoken_text": join_words(chunk, spoken=True),
                    "phenomenon_kind": None,
                    "source": "rule",
                    "confidence": 0.80,
                    "is_verified": False,
                    "metadata": json.dumps({"seed_version": SEED_VERSION}, ensure_ascii=False),
                    "word_ids": [word["id"] for word in chunk],
                }
            )
            for word in chunk:
                word_uid = uid(segment_id, "word", word_ordinal)
                units.append(
                    {
                        "id": str(word_uid),
                        "segment_id": segment_id,
                        "utterance_id": utterance["id"],
                        "parent_id": str(chunk_uid),
                        "level": "word",
                        "ordinal": word_ordinal,
                        "start_ms": ms(word["start_seconds"]),
                        "end_ms": max(ms(word["start_seconds"]) + 1, ms(word["end_seconds"])),
                        "text": clean_word(word["surface"]) or word["surface"],
                        "spoken_text": word["surface"].lower(),
                        "phenomenon_kind": None,
                        "source": "forced_alignment",
                        "confidence": round(word["confidence"], 3) if word["confidence"] is not None else None,
                        "is_verified": False,
                        "metadata": json.dumps(
                            {
                                "surface": word["surface"],
                                "word_id": word["word_id"],
                                "lemma": word["lemma"],
                                "is_uncertain": word["is_uncertain"],
                                "seed_version": SEED_VERSION,
                            },
                            ensure_ascii=False,
                        ),
                        "word_ids": [word["id"]],
                    }
                )
                word_ordinal += 1
            chunk_ordinal += 1

    phenomena = build_phenomena(segment_id, utterances, sentence_uids)
    units.extend(phenomena)

    for unit in units:
        for link_ordinal, word_id in enumerate(unit.pop("word_ids")):
            links.append((unit["id"], word_id, link_ordinal))
    return units, links


def seed(conn: psycopg.Connection, segment_id: str | None = None) -> dict[str, int]:
    segment = fetch_segment(conn, segment_id)
    utterances = fetch_utterances(conn, segment["id"])
    if not utterances:
        raise SystemExit(f"segment {segment['id']} has no utterances")
    preview = build_preview(segment)
    units, links = build_units(segment, utterances)

    with conn.transaction():
        conn.execute(
            """
            INSERT INTO listening.previews
                (id, segment_id, version, title, summary, structure, key_points,
                 quiz, mind_map, glossary, estimated_seconds, status, source)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (segment_id, version) DO UPDATE SET
                title = EXCLUDED.title,
                summary = EXCLUDED.summary,
                structure = EXCLUDED.structure,
                key_points = EXCLUDED.key_points,
                quiz = EXCLUDED.quiz,
                mind_map = EXCLUDED.mind_map,
                glossary = EXCLUDED.glossary,
                estimated_seconds = EXCLUDED.estimated_seconds,
                status = EXCLUDED.status,
                source = EXCLUDED.source,
                updated_at = now()
            """,
            (
                preview["id"],
                preview["segment_id"],
                preview["version"],
                preview["title"],
                preview["summary"],
                json.dumps(preview["structure"], ensure_ascii=False),
                json.dumps(preview["key_points"], ensure_ascii=False),
                json.dumps(preview["quiz"], ensure_ascii=False),
                json.dumps(preview["mind_map"], ensure_ascii=False),
                json.dumps(preview["glossary"], ensure_ascii=False),
                preview["estimated_seconds"],
                preview["status"],
                preview["source"],
            ),
        )

        current_ids = [unit["id"] for unit in units]
        conn.execute(
            """
            DELETE FROM core.alignment_units
            WHERE segment_id = %s AND source = 'rule' AND is_verified = false
              AND NOT (id = ANY(%s::uuid[]))
            """,
            (segment["id"], current_ids),
        )
        conn.execute(
            """
            DELETE FROM core.alignment_unit_words
            WHERE unit_id IN (
                SELECT id FROM core.alignment_units
                WHERE segment_id = %s AND source = 'rule' AND is_verified = false
            )
            """,
            (segment["id"],),
        )

        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO core.alignment_units
                    (id, segment_id, utterance_id, parent_id, level, ordinal,
                     start_ms, end_ms, text, spoken_text, phenomenon_kind,
                     source, confidence, is_verified, metadata)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    utterance_id = EXCLUDED.utterance_id,
                    parent_id = EXCLUDED.parent_id,
                    start_ms = EXCLUDED.start_ms,
                    end_ms = EXCLUDED.end_ms,
                    text = EXCLUDED.text,
                    spoken_text = EXCLUDED.spoken_text,
                    phenomenon_kind = EXCLUDED.phenomenon_kind,
                    source = EXCLUDED.source,
                    confidence = EXCLUDED.confidence,
                    metadata = EXCLUDED.metadata,
                    updated_at = now()
                """,
                [
                    (
                        unit["id"],
                        unit["segment_id"],
                        unit["utterance_id"],
                        unit["parent_id"],
                        unit["level"],
                        unit["ordinal"],
                        unit["start_ms"],
                        unit["end_ms"],
                        unit["text"],
                        unit["spoken_text"],
                        unit["phenomenon_kind"],
                        unit["source"],
                        unit["confidence"],
                        unit["is_verified"],
                        unit["metadata"],
                    )
                    for unit in units
                ],
            )
            cur.executemany(
                """
                INSERT INTO core.alignment_unit_words (unit_id, word_occurrence_id, ordinal)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                links,
            )

    counts = conn.execute(
        """
        SELECT level, count(*) FROM core.alignment_units
        WHERE segment_id = %s GROUP BY level ORDER BY level
        """,
        (segment["id"],),
    ).fetchall()
    return {
        "segment_id": segment["id"],
        "preview": 1,
        "units": dict(counts),
        "links": len(links),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--segment-id", default=None)
    parser.add_argument("--database-url", default=DEFAULT_DATABASE_URL)
    args = parser.parse_args()
    with psycopg.connect(_plain_url(args.database_url)) as conn:
        result = seed(conn, args.segment_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
