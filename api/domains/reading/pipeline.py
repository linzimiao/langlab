"""Deterministic reading document pipeline.

The pipeline turns the listening transcript/alignment into three persisted
layers:

* ``faithful`` keeps the spoken surface: fillers, repairs, repetitions,
  contractions and connected-speech phenomena.
* ``clean`` expands contractions and hides fillers/repairs/repetitions without
  changing word order. Every clean token keeps a link to its faithful token.
* ``written`` applies a small gold/rule adapter to word, chunk and sentence
  spans. The adapter interface is intentionally pluggable so an LLM adapter can
  be added later without touching persistence.

All ids are deterministic UUIDv5 values and every run is idempotent for a given
``(segment_id, generation_version)`` pair.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

NAMESPACE = uuid.UUID("7f1c2d64-4a1e-5b9a-9f4e-2f7b3c1d8e01")
DEFAULT_VERSION = "reading-rules-v1"
LAYERS = ("faithful", "clean", "written")


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def normalize(text: str) -> str:
    """Lowercase and strip punctuation while keeping apostrophes."""

    return re.sub(r"[^a-z0-9']", "", text.lower())


def _strip_punctuation(text: str) -> tuple[str, str]:
    match = re.search(r"([,.;:!?]+)$", text)
    if not match:
        return text, ""
    return text[: match.start()], match.group(1)


def _match_case(source: str, replacement: str) -> str:
    if source[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


CONTRACTIONS = {
    "i'm": "I am",
    "i've": "I have",
    "i'll": "I will",
    "i'd": "I would",
    "it's": "it is",
    "he's": "he is",
    "she's": "she is",
    "they're": "they are",
    "we're": "we are",
    "you're": "you are",
    "that's": "that is",
    "there's": "there is",
    "what's": "what is",
    "who's": "who is",
    "let's": "let us",
    "somebody's": "somebody is",
    "nobody's": "nobody is",
    "don't": "do not",
    "doesn't": "does not",
    "didn't": "did not",
    "can't": "cannot",
    "won't": "will not",
    "isn't": "is not",
    "aren't": "are not",
    "wasn't": "was not",
    "weren't": "were not",
    "haven't": "have not",
    "hasn't": "has not",
    "hadn't": "had not",
    "wouldn't": "would not",
    "couldn't": "could not",
    "shouldn't": "should not",
    "mustn't": "must not",
    "you've": "you have",
    "we've": "we have",
    "they've": "they have",
    "you'll": "you will",
    "we'll": "we will",
    "they'll": "they will",
    "he'll": "he will",
    "she'll": "she will",
    "it'll": "it will",
    "you'd": "you would",
    "we'd": "we would",
    "they'd": "they would",
    "he'd": "he would",
    "she'd": "she would",
    "it'd": "it would",
    "could've": "could have",
    "would've": "would have",
    "should've": "should have",
    "might've": "might have",
    "must've": "must have",
    "gonna": "going to",
    "wanna": "want to",
    "gotta": "got to",
}

AUX_HAS_PRONOUNS = {
    "he's": "he",
    "she's": "she",
    "it's": "it",
    "that's": "that",
    "there's": "there",
    "what's": "what",
    "who's": "who",
}
AUX_HAS_FOLLOWERS = {"been", "got", "had"}


def _expand_contraction(text: str) -> str:
    core, punctuation = _strip_punctuation(text)
    replacement = CONTRACTIONS.get(normalize(core))
    if not replacement:
        return text
    return _match_case(core, replacement) + punctuation


def _join_texts(texts: Iterable[str]) -> str:
    joined = " ".join(text for text in texts if text)
    joined = re.sub(r"\s+([,.;:!?])", r"\1", joined)
    joined = re.sub(r"\s+'", "'", joined)
    joined = re.sub(r"\(\s+", "(", joined)
    joined = re.sub(r"\s+\)", ")", joined)
    return joined.strip()


def _capitalize_visible(tokens: list[TokenDraft], attribute: str) -> None:
    for token in tokens:
        text = getattr(token, attribute)
        if not text:
            continue
        if text[:1].islower():
            setattr(token, attribute, text[:1].upper() + text[1:])
        return


FILLER_LABEL = "填充词"
REPAIR_LABEL = "自我修正"
REPETITION_LABEL = "重复"
CONTRACTION_LABEL = "缩略"
LINKING_LABEL = "连读弱读"
WEAK_LABEL = "弱读"
SYNTAX_SENTENCE_LABEL = "句子"
SYNTAX_CHUNK_LABEL = "语块"

PHENOMENON_GROUPS = {
    "filler": ("filler", FILLER_LABEL, "hide"),
    "self_repair": ("self_repair", REPAIR_LABEL, "hide"),
    "contraction": ("contraction", CONTRACTION_LABEL, "replace"),
    "linking": ("linking", LINKING_LABEL, "annotate"),
    "elision": ("linking", LINKING_LABEL, "annotate"),
    "assimilation": ("linking", LINKING_LABEL, "annotate"),
    "flapping": ("linking", LINKING_LABEL, "annotate"),
    "weak_form": ("weak_form", WEAK_LABEL, "annotate"),
}

FOLD_PRIORITY = {
    "repetition": 6,
    "self_repair": 5,
    "filler": 4,
    "contraction": 3,
    "linking": 2,
    "weak_form": 2,
}

HIDE_FLAGS = {"filler", "repair", "repetition"}


@dataclass
class ParaphraseRule:
    pattern: tuple[str, ...]
    replacement: str
    scope: Literal["word", "chunk", "sentence"]
    rationale: str
    source: str = "gold"


# Gold/rule adapter for the Segment 01 demo. Patterns are matched against the
# clean token sequence; longer patterns win and overlapping matches are skipped.
REWRITE_RULES: tuple[ParaphraseRule, ...] = (
    ParaphraseRule(("a", "good", "salesman"), "an effective salesperson", "chunk", "避免 salesman 的性别预设，保留“好销售”的含义"),
    ParaphraseRule(("good", "salesman"), "effective salesperson", "chunk", "用更中性的 salesperson 替代 salesman"),
    ParaphraseRule(("a", "very", "good", "one"), "an excellent point", "chunk", "口语评价改为书面评价"),
    ParaphraseRule(("personality", "traits"), "personality characteristics", "chunk", "更正式的搭配"),
    ParaphraseRule(("order", "takers"), "order processors", "chunk", "保留“接单者”含义，换成书面表达"),
    ParaphraseRule(("make", "you", "uncomfortable"), "make you uneasy", "chunk", "保留“暂时不适”的含义"),
    ParaphraseRule(("see", "the", "results"), "see the outcomes", "chunk", "书面同义替换"),
    ParaphraseRule(("get", "stronger"), "become stronger", "chunk", "书面动词替换"),
    ParaphraseRule(("right", "now"), "at this moment", "chunk", "时间状语书面化"),
    ParaphraseRule(("in", "fact"), "indeed", "chunk", "话语标记书面化"),
    ParaphraseRule(("very", "interesting"), "quite intriguing", "chunk", "评价形容词书面化"),
    ParaphraseRule(("commitment",), "dedication", "word", "保留“投入/承诺”的核心含义"),
    ParaphraseRule(("courage",), "boldness", "word", "保留“勇气”的核心含义"),
    ParaphraseRule(("tough",), "demanding", "word", "保留“艰难”的核心含义"),
    ParaphraseRule(("painful",), "difficult", "word", "保留“痛苦/艰难”的核心含义"),
    ParaphraseRule(("rainmakers",), "deal-makers", "word", "保留“能带来业务的人”的含义"),
    ParaphraseRule(("actually",), "", "word", "书面层删除口语话语标记"),
    ParaphraseRule(("well",), "", "word", "书面层删除句首口语标记"),
    ParaphraseRule(("you", "know"), "", "chunk", "书面层删除口语话语标记"),
)

SENTENCE_ALTERNATIVES: dict[str, str] = {
    normalize(text): value
    for text, value in (
        ("let us start with a good question", "Let us begin with an important question."),
        ("first thing would be commitment", "The first quality is dedication."),
        ("courage is number two", "Boldness comes second."),
        ("i do not believe salespeople are born", "I do not think salespeople are born."),
        ("i believe they are trained", "I believe they acquire these skills through training."),
    )
}


@dataclass
class SentenceDraft:
    ordinal: int
    utterance_id: uuid.UUID | None
    alignment_unit_id: uuid.UUID
    speaker: str
    start_ms: int
    end_ms: int
    standard_text: str
    spoken_text: str | None
    tokens: list[TokenDraft] = field(default_factory=list)
    faithful_text: str = ""
    clean_text: str = ""
    written_text: str = ""
    paraphrases: list[ParaphraseDraft] = field(default_factory=list)


@dataclass
class TokenDraft:
    ordinal: int
    sentence_ordinal: int
    alignment_unit_id: uuid.UUID
    word_occurrence_id: uuid.UUID | None
    text: str
    start_ms: int
    end_ms: int
    flags: set[str] = field(default_factory=set)
    tone: str = "neutral"
    stress: str = "none"
    linking: str = "none"
    syntax_depth: int = 1
    pause_after_ms: int = 0
    contraction_text: str | None = None
    clean_text: str = ""
    clean_omitted: bool = False
    written_text: str = ""
    written_omitted: bool = False
    clean_relation: str = "same"
    written_relation: str = "same"
    written_rule: str | None = None
    fold_groups: set[str] = field(default_factory=set)
    primary_group: str | None = None
    is_fold_leader: bool = False


@dataclass
class FoldDraft:
    key: str
    kind: str
    label: str
    level: str
    expand_mode: str
    members: list[int]
    sentence_ordinal: int
    parent_key: str | None = None
    expanded_text: str | None = None


@dataclass
class ParaphraseDraft:
    key: str
    scope: Literal["word", "chunk", "sentence"]
    sentence_ordinal: int
    start_ordinal: int
    end_ordinal: int
    source_text: str
    replacement_text: str
    rationale: str
    source: str
    applied: bool


def _rule_matches(tokens: list[TokenDraft], start: int, pattern: tuple[str, ...]) -> bool:
    if start + len(pattern) > len(tokens):
        return False
    for offset, word in enumerate(pattern):
        token = tokens[start + offset]
        if token.clean_omitted:
            return False
        if normalize(token.clean_text) != word:
            return False
    return True


def apply_rewrite_rules(sentence: SentenceDraft) -> None:
    """Apply word/chunk rules to one sentence, preserving token order."""

    tokens = sentence.tokens
    consumed: set[int] = set()
    rules = sorted(REWRITE_RULES, key=lambda rule: len(rule.pattern), reverse=True)
    for rule in rules:
        for start in range(len(tokens)):
            span = range(start, start + len(rule.pattern))
            if any(index in consumed for index in span):
                continue
            if not _rule_matches(tokens, start, rule.pattern):
                continue
            first = tokens[start]
            last = tokens[start + len(rule.pattern) - 1]
            _, trailing = _strip_punctuation(last.clean_text)
            replacement = rule.replacement
            if replacement and trailing and not replacement.endswith(trailing):
                replacement += trailing
            source_text = _join_texts(token.clean_text for token in tokens[start : start + len(rule.pattern)])
            first.written_text = replacement
            first.written_omitted = replacement == ""
            first.written_relation = "rewrite" if replacement else "omit"
            first.written_rule = rule.pattern[0]
            for index in range(start + 1, start + len(rule.pattern)):
                tokens[index].written_text = ""
                tokens[index].written_omitted = True
                tokens[index].written_relation = "paraphrase"
                tokens[index].written_rule = rule.pattern[0]
            consumed.update(span)
            sentence.paraphrases.append(
                ParaphraseDraft(
                    key=f"rule:{sentence.ordinal}:{start}:{len(rule.pattern)}",
                    scope=rule.scope,
                    sentence_ordinal=sentence.ordinal,
                    start_ordinal=first.ordinal,
                    end_ordinal=last.ordinal,
                    source_text=source_text,
                    replacement_text=replacement,
                    rationale=rule.rationale,
                    source=rule.source,
                    applied=True,
                )
            )

    for index, token in enumerate(tokens):
        if index in consumed:
            continue
        token.written_text = "" if token.clean_omitted else token.clean_text
        token.written_omitted = token.clean_omitted
        token.written_relation = "omit" if token.clean_omitted else token.clean_relation


def _sentence_alternative(sentence: SentenceDraft) -> None:
    key = normalize(sentence.clean_text)
    replacement = SENTENCE_ALTERNATIVES.get(key)
    if not replacement or not sentence.tokens:
        return
    sentence.paraphrases.append(
        ParaphraseDraft(
            key=f"gold:{sentence.ordinal}",
            scope="sentence",
            sentence_ordinal=sentence.ordinal,
            start_ordinal=sentence.tokens[0].ordinal,
            end_ordinal=sentence.tokens[-1].ordinal,
            source_text=sentence.clean_text,
            replacement_text=replacement,
            rationale="金标句级替代表达，保留核心含义",
            source="gold",
            applied=False,
        )
    )


def detect_repetitions(tokens: list[TokenDraft]) -> list[tuple[int, int]]:
    """Return start/end token indices for redundant repetitions.

    Only the redundant copy is marked (the first occurrence stays visible).
    """

    spans: list[tuple[int, int]] = []
    for index in range(1, len(tokens)):
        if tokens[index].clean_omitted or tokens[index - 1].clean_omitted:
            continue
        current = normalize(tokens[index].text)
        previous = normalize(tokens[index - 1].text)
        if len(current) >= 2 and current == previous:
            spans.append((index - 1, index))
            tokens[index].flags.add("repetition")
    for index in range(2, len(tokens) - 1):
        if any(start <= index < end for start, end in spans):
            continue
        if tokens[index].clean_omitted or tokens[index + 1].clean_omitted:
            continue
        first = normalize(tokens[index - 2].text)
        second = normalize(tokens[index - 1].text)
        if len(first) < 2 or len(second) < 2:
            continue
        if first == normalize(tokens[index].text) and second == normalize(tokens[index + 1].text):
            spans.append((index - 2, index + 1))
            tokens[index].flags.add("repetition")
            tokens[index + 1].flags.add("repetition")
    return spans


# ---------------------------------------------------------------------------
# Draft building
# ---------------------------------------------------------------------------


def _overlaps(start: int, end: int, other_start: int, other_end: int) -> bool:
    return start < other_end and end > other_start


def _assign_contraction(tokens: list[TokenDraft], indices: list[int], expansion: str) -> None:
    words = expansion.split()
    if not indices or not words:
        return
    if len(indices) == 1:
        tokens[indices[0]].contraction_text = expansion
        return
    if len(words) == len(indices):
        for index, word in zip(indices, words, strict=True):
            tokens[index].contraction_text = word
        return
    for offset, index in enumerate(indices[:-1]):
        tokens[index].contraction_text = words[offset] if offset < len(words) else ""
    tokens[indices[-1]].contraction_text = " ".join(words[len(indices) - 1 :])


def build_drafts(
    sentences: list[dict[str, Any]],
    words: list[dict[str, Any]],
    phenomena: list[dict[str, Any]],
    chunks: list[dict[str, Any]],
) -> tuple[list[SentenceDraft], list[FoldDraft]]:
    by_utterance: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for word in words:
        by_utterance.setdefault(word["utterance_id"], []).append(word)

    drafts: list[SentenceDraft] = []
    groups: list[FoldDraft] = []
    token_ordinal = 0

    for sentence_row in sentences:
        sentence = SentenceDraft(
            ordinal=sentence_row["sentence_ordinal"],
            utterance_id=sentence_row["utterance_id"],
            alignment_unit_id=sentence_row["sentence_unit_id"],
            speaker=sentence_row["speaker"],
            start_ms=sentence_row["sentence_start"],
            end_ms=sentence_row["sentence_end"],
            standard_text=sentence_row["standard_text"],
            spoken_text=sentence_row["spoken_text"],
        )
        rows = sorted(by_utterance.get(sentence.utterance_id, []), key=lambda item: item["start_ms"])
        for row in rows:
            token = TokenDraft(
                ordinal=token_ordinal,
                sentence_ordinal=sentence.ordinal,
                alignment_unit_id=row["unit_id"],
                word_occurrence_id=row["word_occurrence_id"],
                text=row["surface"],
                start_ms=row["start_ms"],
                end_ms=row["end_ms"],
            )
            token_ordinal += 1
            sentence.tokens.append(token)

        for index, token in enumerate(sentence.tokens):
            if index + 1 < len(sentence.tokens):
                gap = sentence.tokens[index + 1].start_ms - token.end_ms
                token.pause_after_ms = gap if gap >= 120 else 0
            normalized = normalize(token.text)
            token.stress = (
                "primary"
                if normalized in CONTENT_WORDS or len(normalized) >= 7
                else "secondary"
                if len(normalized) >= 4
                else "none"
            )
            if index == len(sentence.tokens) - 1:
                stripped = sentence.standard_text.rstrip()
                token.tone = "rise" if stripped.endswith("?") else "fall" if stripped.endswith((".", "!")) else "neutral"

        sentence_phenomena = [
            item for item in phenomena if item["utterance_id"] == sentence.utterance_id
        ]
        for phenomenon in sentence_phenomena:
            kind = phenomenon["phenomenon_kind"]
            indices = [
                index
                for index, token in enumerate(sentence.tokens)
                if _overlaps(token.start_ms, token.end_ms, phenomenon["start_ms"], phenomenon["end_ms"])
            ]
            if not indices:
                continue
            if kind == "filler":
                for index in indices:
                    sentence.tokens[index].flags.add("filler")
            elif kind == "self_repair":
                for index in indices:
                    sentence.tokens[index].flags.add("repair")
            elif kind == "contraction":
                for index in indices:
                    sentence.tokens[index].flags.add("contraction")
                _assign_contraction(sentence.tokens, indices, phenomenon["text"])
                first_token = sentence.tokens[indices[0]]
                if first_token.contraction_text:
                    first_token.contraction_text = _match_case(
                        first_token.text, first_token.contraction_text
                    )
            elif kind in {"linking", "elision", "assimilation", "flapping", "weak_form"}:
                for index in indices:
                    sentence.tokens[index].flags.add("linking")
                    sentence.tokens[index].linking = "weak" if kind == "weak_form" else "connected"
            mapping = PHENOMENON_GROUPS.get(kind)
            if mapping is None:
                continue
            group_kind, label, expand_mode = mapping
            groups.append(
                FoldDraft(
                    key=f"phenomenon:{phenomenon['id']}",
                    kind=group_kind,
                    label=label,
                    level="token" if len(indices) == 1 else "phrase",
                    expand_mode=expand_mode,
                    members=indices,
                    sentence_ordinal=sentence.ordinal,
                    expanded_text=phenomenon["text"] if kind == "contraction" else None,
                )
            )

        for index, token in enumerate(sentence.tokens):
            if index + 1 >= len(sentence.tokens):
                continue
            follower = normalize(sentence.tokens[index + 1].text)
            if follower not in AUX_HAS_FOLLOWERS:
                continue
            pronoun = AUX_HAS_PRONOUNS.get(normalize(_strip_punctuation(token.text)[0]))
            if pronoun is None:
                continue
            token.contraction_text = _match_case(token.text, f"{pronoun} has")
            token.flags.add("contraction")

        repetition_spans = detect_repetitions(sentence.tokens)
        for start, end in repetition_spans:
            groups.append(
                FoldDraft(
                    key=f"repetition:{sentence.ordinal}:{start}",
                    kind="repetition",
                    label=REPETITION_LABEL,
                    level="token" if start + 1 == end else "phrase",
                    expand_mode="hide",
                    members=list(range(start, end)),
                    sentence_ordinal=sentence.ordinal,
                )
            )

        sentence_fold = FoldDraft(
            key=f"syntax:sentence:{sentence.ordinal}",
            kind="syntax",
            label=SYNTAX_SENTENCE_LABEL,
            level="sentence",
            expand_mode="annotate",
            members=list(range(len(sentence.tokens))),
            sentence_ordinal=sentence.ordinal,
        )
        groups.append(sentence_fold)

        sentence_chunks = [
            item for item in chunks if item["utterance_id"] == sentence.utterance_id
        ]
        chunk_by_id = {item["id"]: item for item in sentence_chunks}
        for chunk in sentence_chunks:
            indices = [
                index
                for index, token in enumerate(sentence.tokens)
                if chunk["start_ms"] <= (token.start_ms + token.end_ms) // 2 < chunk["end_ms"]
            ]
            if not indices:
                continue
            for index in indices:
                sentence.tokens[index].syntax_depth = max(sentence.tokens[index].syntax_depth, 2)
            parent_key = (
                f"syntax:chunk:{chunk['parent_id']}"
                if chunk["parent_id"] in chunk_by_id
                else sentence_fold.key
            )
            groups.append(
                FoldDraft(
                    key=f"syntax:chunk:{chunk['id']}",
                    kind="syntax",
                    label=SYNTAX_CHUNK_LABEL,
                    level="chunk",
                    expand_mode="annotate",
                    members=indices,
                    sentence_ordinal=sentence.ordinal,
                    parent_key=parent_key,
                )
            )

        for token in sentence.tokens:
            if not token.flags & HIDE_FLAGS:
                token.clean_text = token.contraction_text or _expand_contraction(token.text)
            else:
                token.clean_text = ""
                token.clean_omitted = True
                token.clean_relation = "omit"
            if token.contraction_text:
                token.clean_text = token.contraction_text
                token.clean_relation = "expand"
            elif token.clean_relation != "omit":
                token.clean_relation = "same"
        for token in sentence.tokens:
            if token.clean_text and token.flags & {"contraction", "linking"}:
                if token.clean_text == token.text:
                    token.clean_text = token.contraction_text or _expand_contraction(token.text)
                token.clean_relation = "expand" if token.clean_text != token.text else token.clean_relation

        _capitalize_visible(sentence.tokens, "clean_text")
        sentence.faithful_text = _join_texts(token.text for token in sentence.tokens)
        sentence.clean_text = _join_texts(token.clean_text for token in sentence.tokens if not token.clean_omitted)
        apply_rewrite_rules(sentence)
        _capitalize_visible(sentence.tokens, "written_text")
        _sentence_alternative(sentence)
        sentence.written_text = _join_texts(
            token.written_text for token in sentence.tokens if not token.written_omitted
        )
        drafts.append(sentence)

    _assign_primary_groups(drafts, groups)
    return drafts, groups


CONTENT_WORDS = {
    "commitment",
    "courage",
    "ownership",
    "customer",
    "because",
    "important",
    "really",
    "actually",
    "understand",
    "something",
    "everything",
    "conversation",
    "opportunity",
    "responsibility",
    "salesman",
    "salespeople",
    "personality",
}


def _assign_primary_groups(sentences: list[SentenceDraft], groups: list[FoldDraft]) -> None:
    by_sentence: dict[int, list[FoldDraft]] = {}
    for group in groups:
        if group.members:
            by_sentence.setdefault(group.sentence_ordinal, []).append(group)

    for sentence in sentences:
        sentence_groups = by_sentence.get(sentence.ordinal, [])
        for token_index, token in enumerate(sentence.tokens):
            candidates = [
                group
                for group in sentence_groups
                if token_index in group.members and group.kind in FOLD_PRIORITY
            ]
            if not candidates:
                continue
            primary = max(
                candidates,
                key=lambda group: (FOLD_PRIORITY[group.kind], len(group.members)),
            )
            token.primary_group = primary.key
            token.fold_groups.add(primary.key)
        for group in sentence_groups:
            first = next(
                (token for token in sentence.tokens if token.primary_group == group.key),
                None,
            )
            if first is not None:
                first.is_fold_leader = True


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


def _fetch(conn: Connection, segment_id: uuid.UUID) -> tuple[dict, list[dict], list[dict], list[dict], list[dict]]:
    material = conn.execute(
        text(
            """
            SELECT s.id, s.title, s.duration_seconds, v.title AS source_title, v.url AS source_url,
                   v.license_status, v.license_note, v.channel_name
            FROM segments s
            JOIN video_sources v ON v.id = s.video_source_id
            WHERE s.id = :sid AND s.deleted_at IS NULL
            """
        ),
        {"sid": segment_id},
    ).first()
    if material is None:
        raise ValueError(f"segment not found: {segment_id}")
    sentences = [
        dict(row._mapping)
        for row in conn.execute(
            text(
                """
                SELECT a.id AS sentence_unit_id, a.utterance_id,
                       a.ordinal AS sentence_ordinal, a.start_ms AS sentence_start,
                       a.end_ms AS sentence_end, a.text AS standard_text,
                       a.spoken_text, sp.display_name AS speaker
                FROM core.alignment_units a
                JOIN utterances u ON u.id = a.utterance_id
                JOIN speakers sp ON sp.id = u.speaker_id
                WHERE a.segment_id = :sid AND a.level = 'sentence'
                  AND a.alignment_version_id = (
                      SELECT av.id FROM core.alignment_versions av
                      WHERE av.segment_id = a.segment_id
                      ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
                ORDER BY a.ordinal
                """
            ),
            {"sid": segment_id},
        )
    ]
    words = [
        dict(row._mapping)
        for row in conn.execute(
            text(
                """
                SELECT a.id AS unit_id, a.utterance_id, a.ordinal, a.start_ms, a.end_ms,
                       a.text AS unit_text, a.spoken_text,
                       l.word_occurrence_id, wo.surface, wo.idx AS word_idx
                FROM core.alignment_units a
                JOIN core.alignment_unit_words l ON l.unit_id = a.id AND l.ordinal = 0
                JOIN word_occurrences wo ON wo.id = l.word_occurrence_id
                WHERE a.segment_id = :sid AND a.level = 'word'
                  AND a.alignment_version_id = (
                      SELECT av.id FROM core.alignment_versions av
                      WHERE av.segment_id = a.segment_id
                      ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
                ORDER BY a.ordinal
                """
            ),
            {"sid": segment_id},
        )
    ]
    phenomena = [
        dict(row._mapping)
        for row in conn.execute(
            text(
                """
                SELECT id, utterance_id, start_ms, end_ms, text, spoken_text, phenomenon_kind
                FROM core.alignment_units
                WHERE segment_id = :sid AND level = 'phenomenon'
                  AND alignment_version_id = (
                      SELECT av.id FROM core.alignment_versions av
                      WHERE av.segment_id = :sid
                      ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
                ORDER BY start_ms
                """
            ),
            {"sid": segment_id},
        )
    ]
    chunks = [
        dict(row._mapping)
        for row in conn.execute(
            text(
                """
                SELECT id, utterance_id, parent_id, start_ms, end_ms, level, ordinal
                FROM core.alignment_units
                WHERE segment_id = :sid AND level = 'chunk'
                  AND alignment_version_id = (
                      SELECT av.id FROM core.alignment_versions av
                      WHERE av.segment_id = :sid
                      ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
                ORDER BY start_ms
                """
            ),
            {"sid": segment_id},
        )
    ]
    return dict(material._mapping), sentences, words, phenomena, chunks


def _document_id(segment_id: uuid.UUID, version: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"reading-document:{segment_id}:{version}")


def _sentence_id(document_id: uuid.UUID, ordinal: int) -> uuid.UUID:
    return uuid.uuid5(document_id, f"sentence:{ordinal}")


def _token_id(document_id: uuid.UUID, layer: str, ordinal: int) -> uuid.UUID:
    return uuid.uuid5(document_id, f"token:{layer}:{ordinal}")


def _group_id(document_id: uuid.UUID, key: str) -> uuid.UUID:
    return uuid.uuid5(document_id, f"fold:{key}")


def _paraphrase_id(document_id: uuid.UUID, key: str) -> uuid.UUID:
    return uuid.uuid5(document_id, f"paraphrase:{key}")


def generate(
    conn: Connection,
    segment_id: uuid.UUID | str,
    *,
    version: str = DEFAULT_VERSION,
    force: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Generate or refresh one reading document.

    Re-running the same version without ``force`` is a no-op. With ``force`` the
    generated child rows are replaced deterministically while corrections and
    events are preserved.
    """

    segment_uuid = uuid.UUID(str(segment_id))
    material, sentences, words, phenomena, chunks = _fetch(conn, segment_uuid)
    drafts, groups = build_drafts(sentences, words, phenomena, chunks)
    if not drafts:
        raise ValueError("no sentence alignment found")

    existing = conn.execute(
        text(
            """
            SELECT id FROM reading.documents
            WHERE segment_id = :sid AND generation_version = :version
            """
        ),
        {"sid": segment_uuid, "version": version},
    ).scalar_one_or_none()
    document_id = existing or _document_id(segment_uuid, version)

    token_counts = {
        layer: sum(len(draft.tokens) for draft in drafts) for layer in ("faithful", "clean", "written")
    }
    paraphrase_count = sum(len(draft.paraphrases) for draft in drafts)
    summary = {
        "document_id": str(document_id),
        "segment_id": str(segment_uuid),
        "generation_version": version,
        "created": existing is None,
        "regenerated": False,
        "sentences": len(drafts),
        "tokens": token_counts,
        "fold_groups": len(groups),
        "paraphrases": paraphrase_count,
        "layers": list(LAYERS),
        "sample": [
            {
                "ordinal": draft.ordinal,
                "speaker": draft.speaker,
                "faithful": draft.faithful_text,
                "clean": draft.clean_text,
                "written": draft.written_text,
            }
            for draft in drafts[:3]
        ],
    }
    if dry_run or (existing is not None and not force):
        return summary

    passage_id = conn.execute(
        text(
            """
            SELECT id FROM reading.passages
            WHERE segment_id = :sid AND status = 'published'
            ORDER BY created_at DESC LIMIT 1
            """
        ),
        {"sid": segment_uuid},
    ).scalar_one_or_none()
    transcript_id = conn.execute(
        text(
            """
            SELECT id FROM subtitle_versions
            WHERE segment_id = :sid AND kind = 'verbatim'
            ORDER BY (format = 'srt') DESC, is_authoritative DESC, created_at DESC
            LIMIT 1
            """
        ),
        {"sid": segment_uuid},
    ).scalar_one_or_none()
    title = f"{material['title'] or material['source_title']} · 三层精读"

    if existing is not None and force:
        for statement in (
            "DELETE FROM reading.token_links WHERE document_id = :id",
            "DELETE FROM reading.paraphrase_units WHERE document_id = :id",
            "DELETE FROM reading.fold_group_members WHERE group_id IN "
            "(SELECT id FROM reading.fold_groups WHERE document_id = :id)",
            "DELETE FROM reading.fold_groups WHERE document_id = :id",
            "DELETE FROM reading.tokens WHERE document_id = :id",
            "DELETE FROM reading.sentences WHERE document_id = :id",
            "DELETE FROM reading.layers WHERE document_id = :id",
        ):
            conn.execute(text(statement), {"id": document_id})

    conn.execute(
        text(
            """
            INSERT INTO reading.documents
                (id, segment_id, passage_id, transcript_id, title, language, level, status,
                 source_kind, source_url, license_status, license_note, generation_version, metadata)
            VALUES
                (:id, :segment_id, :passage_id, :transcript_id, :title, 'en', 'B1', 'published',
                 'bilibili_demo', :source_url, :license_status, :license_note, :version,
                 CAST(:metadata AS jsonb))
            ON CONFLICT (segment_id, generation_version) DO UPDATE SET
                passage_id = EXCLUDED.passage_id,
                transcript_id = EXCLUDED.transcript_id,
                title = EXCLUDED.title,
                source_url = EXCLUDED.source_url,
                license_status = EXCLUDED.license_status,
                license_note = EXCLUDED.license_note,
                metadata = EXCLUDED.metadata,
                status = 'published',
                updated_at = now()
            """
        ),
        {
            "id": document_id,
            "segment_id": segment_uuid,
            "passage_id": passage_id,
            "transcript_id": transcript_id,
            "title": title,
            "source_url": material["source_url"],
            "license_status": material["license_status"],
            "license_note": material["license_note"],
            "version": version,
            "metadata": json.dumps(
                {
                    "generator": version,
                    "source": "core.alignment_units",
                    "source_title": material["source_title"],
                    "channel_name": material["channel_name"],
                    "word_count": len(words),
                    "sentence_count": len(drafts),
                    "non_commercial_demo": True,
                },
                ensure_ascii=False,
            ),
        },
    )

    layer_rows = []
    for layer in LAYERS:
        visible = sum(
            1
            for draft in drafts
            for token in draft.tokens
            if layer == "faithful" or (layer == "clean" and not token.clean_omitted) or (layer == "written" and not token.written_omitted)
        )
        layer_rows.append(
            {
                "id": uuid.uuid5(document_id, f"layer:{layer}"),
                "document_id": document_id,
                "layer": layer,
                "source": "rule" if layer != "faithful" else "human",
                "version": version,
                "stats": json.dumps(
                    {
                        "tokens": token_counts[layer],
                        "visible_tokens": visible,
                        "sentences": len(drafts),
                        "fold_groups": len(groups),
                        "paraphrases": paraphrase_count if layer == "written" else 0,
                    },
                    ensure_ascii=False,
                ),
            }
        )
    conn.execute(
        text(
            """
            INSERT INTO reading.layers
                (id, document_id, layer, status, source, generator_version, stats)
            VALUES
                (:id, :document_id, :layer, 'published', :source, :version, CAST(:stats AS jsonb))
            """
        ),
        layer_rows,
    )

    sentence_rows = []
    for draft in drafts:
        sentence_rows.append(
            {
                "id": _sentence_id(document_id, draft.ordinal),
                "document_id": document_id,
                "ordinal": draft.ordinal,
                "utterance_id": draft.utterance_id,
                "alignment_unit_id": draft.alignment_unit_id,
                "speaker": draft.speaker,
                "start_ms": draft.start_ms,
                "end_ms": draft.end_ms,
                "faithful_text": draft.faithful_text,
                "clean_text": draft.clean_text,
                "written_text": draft.written_text,
                "metadata": json.dumps(
                    {"standard_text": draft.standard_text, "spoken_text": draft.spoken_text},
                    ensure_ascii=False,
                ),
            }
        )
    conn.execute(
        text(
            """
            INSERT INTO reading.sentences
                (id, document_id, ordinal, utterance_id, alignment_unit_id, speaker,
                 start_ms, end_ms, faithful_text, clean_text, written_text, metadata)
            VALUES
                (:id, :document_id, :ordinal, :utterance_id, :alignment_unit_id, :speaker,
                 :start_ms, :end_ms, :faithful_text, :clean_text, :written_text,
                 CAST(:metadata AS jsonb))
            """
        ),
        sentence_rows,
    )

    token_rows = []
    for draft in drafts:
        for token in draft.tokens:
            for layer in LAYERS:
                text_value = (
                    token.text
                    if layer == "faithful"
                    else token.clean_text
                    if layer == "clean"
                    else token.written_text
                )
                omitted = (
                    False
                    if layer == "faithful"
                    else token.clean_omitted
                    if layer == "clean"
                    else token.written_omitted
                )
                token_rows.append(
                    {
                        "id": _token_id(document_id, layer, token.ordinal),
                        "document_id": document_id,
                        "sentence_id": _sentence_id(document_id, draft.ordinal),
                        "layer": layer,
                        "ordinal": token.ordinal,
                        "alignment_unit_id": token.alignment_unit_id,
                        "word_occurrence_id": token.word_occurrence_id,
                        "source_token_id": _token_id(document_id, "faithful", token.ordinal)
                        if layer != "faithful"
                        else None,
                        "text": text_value,
                        "normalized": normalize(text_value),
                        "start_ms": token.start_ms,
                        "end_ms": token.end_ms,
                        "flags": json.dumps(sorted(token.flags), ensure_ascii=False),
                        "tone": token.tone,
                        "stress": token.stress,
                        "linking": token.linking,
                        "syntax_depth": token.syntax_depth,
                        "pause_after_ms": token.pause_after_ms,
                        "is_fold_leader": token.is_fold_leader if layer == "faithful" else False,
                        "omitted": omitted,
                        "metadata": json.dumps(
                            {
                                "contraction": token.contraction_text,
                                "written_rule": token.written_rule,
                                "fold_groups": sorted(token.fold_groups),
                            },
                            ensure_ascii=False,
                        ),
                    }
                )
    conn.execute(
        text(
            """
            INSERT INTO reading.tokens
                (id, document_id, sentence_id, layer, ordinal, alignment_unit_id,
                 word_occurrence_id, source_token_id, text, normalized, start_ms, end_ms,
                 flags, tone, stress, linking, syntax_depth, pause_after_ms,
                 is_fold_leader, omitted, metadata)
            VALUES
                (:id, :document_id, :sentence_id, :layer, :ordinal, :alignment_unit_id,
                 :word_occurrence_id, :source_token_id, :text, :normalized, :start_ms, :end_ms,
                 CAST(:flags AS jsonb), :tone, :stress, :linking, :syntax_depth, :pause_after_ms,
                 :is_fold_leader, :omitted, CAST(:metadata AS jsonb))
            """
        ),
        token_rows,
    )

    group_rows = []
    member_rows = []
    drafts_by_ordinal = {draft.ordinal: draft for draft in drafts}
    for group in _order_groups(groups):
        if not group.members:
            continue
        owner = drafts_by_ordinal.get(group.sentence_ordinal)
        if owner is None:
            continue
        members = [owner.tokens[index] for index in group.members if index < len(owner.tokens)]
        if not members:
            continue
        group_id = _group_id(document_id, group.key)
        leader = members[0]
        group_rows.append(
            {
                "id": group_id,
                "document_id": document_id,
                "sentence_id": _sentence_id(document_id, owner.ordinal),
                "parent_group_id": _group_id(document_id, group.parent_key)
                if group.parent_key
                else None,
                "kind": group.kind,
                "label": group.label,
                "level": group.level,
                "start_ms": min(token.start_ms for token in members),
                "end_ms": max(token.end_ms for token in members),
                "anchor_token_id": _token_id(document_id, "faithful", leader.ordinal),
                "leader_token_id": _token_id(document_id, "faithful", leader.ordinal),
                "default_collapsed": False,
                "expand_mode": group.expand_mode,
                "expanded_text": group.expanded_text,
                "metadata": json.dumps({"key": group.key}, ensure_ascii=False),
            }
        )
        for ordinal, token in enumerate(members):
            member_rows.append(
                {
                    "group_id": group_id,
                    "token_id": _token_id(document_id, "faithful", token.ordinal),
                    "ordinal": ordinal,
                    "role": "leader" if ordinal == 0 else "member",
                }
            )

    conn.execute(
        text(
            """
            INSERT INTO reading.fold_groups
                (id, document_id, sentence_id, parent_group_id, kind, label, level,
                 start_ms, end_ms, anchor_token_id, leader_token_id, default_collapsed,
                 expand_mode, expanded_text, metadata)
            VALUES
                (:id, :document_id, :sentence_id, :parent_group_id, :kind, :label, :level,
                 :start_ms, :end_ms, :anchor_token_id, :leader_token_id, :default_collapsed,
                 :expand_mode, :expanded_text, CAST(:metadata AS jsonb))
            """
        ),
        group_rows,
    )
    conn.execute(
        text(
            """
            INSERT INTO reading.fold_group_members (group_id, token_id, ordinal, role)
            VALUES (:group_id, :token_id, :ordinal, :role)
            """
        ),
        member_rows,
    )

    link_rows = []
    for draft in drafts:
        for token in draft.tokens:
            faithful_id = _token_id(document_id, "faithful", token.ordinal)
            link_rows.append(
                {
                    "id": uuid.uuid5(document_id, f"link:clean:{token.ordinal}"),
                    "document_id": document_id,
                    "source_token_id": faithful_id,
                    "target_token_id": _token_id(document_id, "clean", token.ordinal),
                    "source_layer": "faithful",
                    "target_layer": "clean",
                    "relation": token.clean_relation,
                    "note": None,
                }
            )
            link_rows.append(
                {
                    "id": uuid.uuid5(document_id, f"link:written:{token.ordinal}"),
                    "document_id": document_id,
                    "source_token_id": faithful_id,
                    "target_token_id": _token_id(document_id, "written", token.ordinal),
                    "source_layer": "faithful",
                    "target_layer": "written",
                    "relation": token.written_relation,
                    "note": token.written_rule,
                }
            )
    conn.execute(
        text(
            """
            INSERT INTO reading.token_links
                (id, document_id, source_token_id, target_token_id, source_layer, target_layer, relation, note)
            VALUES
                (:id, :document_id, :source_token_id, :target_token_id, :source_layer, :target_layer, :relation, :note)
            """
        ),
        link_rows,
    )

    paraphrase_rows = []
    for draft in drafts:
        for paraphrase in draft.paraphrases:
            paraphrase_rows.append(
                {
                    "id": _paraphrase_id(document_id, paraphrase.key),
                    "document_id": document_id,
                    "scope": paraphrase.scope,
                    "sentence_id": _sentence_id(document_id, draft.ordinal),
                    "start_token_id": _token_id(document_id, "faithful", paraphrase.start_ordinal),
                    "end_token_id": _token_id(document_id, "faithful", paraphrase.end_ordinal),
                    "source_text": paraphrase.source_text,
                    "replacement_text": paraphrase.replacement_text,
                    "rationale": paraphrase.rationale,
                    "register": "written",
                    "source": paraphrase.source,
                    "confidence": 1.0,
                    "status": "published",
                    "version": version,
                    "metadata": json.dumps({"applied": paraphrase.applied}, ensure_ascii=False),
                }
            )
    if paraphrase_rows:
        conn.execute(
            text(
                """
                INSERT INTO reading.paraphrase_units
                    (id, document_id, scope, sentence_id, start_token_id, end_token_id,
                     source_text, replacement_text, rationale, register, source, confidence,
                     status, version, metadata)
                VALUES
                    (:id, :document_id, :scope, :sentence_id, :start_token_id, :end_token_id,
                     :source_text, :replacement_text, :rationale, :register, :source, :confidence,
                     :status, :version, CAST(:metadata AS jsonb))
                """
            ),
            paraphrase_rows,
        )

    summary["regenerated"] = existing is not None
    summary["paraphrases"] = len(paraphrase_rows)
    return summary


def _order_groups(groups: list[FoldDraft]) -> list[FoldDraft]:
    """Order groups so every parent is inserted before its children."""

    by_key = {group.key: group for group in groups}
    ordered: list[FoldDraft] = []
    placed: set[str] = set()
    visiting: set[str] = set()

    def visit(group: FoldDraft) -> None:
        if group.key in placed or group.key in visiting:
            return
        visiting.add(group.key)
        parent = by_key.get(group.parent_key) if group.parent_key else None
        if parent is not None:
            visit(parent)
        visiting.discard(group.key)
        placed.add(group.key)
        ordered.append(group)

    for group in groups:
        visit(group)
    return ordered


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--segment-id", default=None)
    parser.add_argument("--version", default=DEFAULT_VERSION)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", "postgresql:///langlab"),
    )
    args = parser.parse_args()

    engine = create_engine(
        args.database_url.replace("postgresql://", "postgresql+psycopg://", 1),
        future=True,
    )
    with engine.begin() as conn:
        segment_id = args.segment_id
        if segment_id is None:
            segment_id = conn.execute(
                text("SELECT id FROM segments WHERE deleted_at IS NULL ORDER BY idx LIMIT 1")
            ).scalar_one()
        result = generate(
            conn,
            segment_id,
            version=args.version,
            force=args.force,
            dry_run=args.dry_run,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
