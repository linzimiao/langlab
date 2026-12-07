"""Guidance SQL and rule-based composition.

The service is deliberately deterministic and local: it composes a global map,
one anchor explanation and knowledge cards from persisted transcripts and the
seeded knowledge base. No remote LLM is called in stage 5.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ...auth import AuthContext
from ...platform.content_registry import content_item_uuid
from ...platform.events import record_ingest
from ..ownership import OwnerContext, require_session_owner
from .schemas import (
    AnchorExplanationOut,
    AnchorIn,
    FeedbackIn,
    FeedbackOut,
    GlobalMapOut,
    GuidanceEventBatchIn,
    GuidanceEventBatchOut,
    HintEvaluateIn,
    HintEvaluateOut,
    HintOut,
    HintPatchIn,
    KnowledgeCardOut,
    KnowledgeEntryOut,
    KnowledgeListOut,
    LastAttemptIn,
    LearnerContext,
    MapSectionOut,
    MessageExchangeOut,
    MessageIn,
    MessageOut,
    SessionCreate,
    SessionOut,
    SessionPanelOut,
    SessionPatch,
)

MODULE_LABELS = {"listening": "听力", "reading": "阅读", "speaking": "口语"}
TYPE_LABELS = {
    "word": "单词",
    "chunk": "语块",
    "grammar": "语法",
    "phenomenon": "发音现象",
    "structure": "结构",
}
TYPE_LABELS_EN = {
    "word": "word",
    "chunk": "chunk",
    "grammar": "grammar",
    "phenomenon": "pronunciation phenomenon",
    "structure": "structure",
}
CONFIDENCE_LABELS = {
    "high": "高置信",
    "medium": "中等置信",
    "low": "低置信",
    "uncertain": "词源/信息不确定",
}
HINT_COOLDOWN_SECONDS = 60
HINT_MAX_PER_SESSION = 8
HINT_ACTIONS = ["accept", "later", "ignore", "dismiss"]
STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "so", "to", "of", "in", "on", "at", "for",
    "with", "from", "by", "as", "is", "are", "was", "were", "be", "been", "being", "it",
    "its", "this", "that", "these", "those", "i", "you", "he", "she", "we", "they", "me",
    "my", "your", "his", "her", "our", "their", "what", "which", "who", "when", "where",
    "why", "how", "do", "does", "did", "have", "has", "had", "can", "could", "would",
    "should", "will", "just", "not", "no", "yes", "up", "out", "about", "like", "get",
    "got", "going", "gonna", "there", "here", "then", "than", "very", "really", "actually",
}

SESSION_SELECT = """
    SELECT id, user_id, anonymous_id, client_session_id, module_id, content_item_id,
           language, context, context_hash, hints_enabled, status, last_active_at, created_at
    FROM guidance.sessions
"""


def _rows(conn: Connection, sql: str, params: dict[str, Any] | None = None) -> list[dict]:
    return [dict(row) for row in conn.execute(text(sql), params or {}).mappings()]


def _one(conn: Connection, sql: str, params: dict[str, Any], label: str) -> dict:
    row = conn.execute(text(sql), params).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return dict(row)


def _definition(row: dict, language: str) -> str:
    definitions = row.get("definitions") or []
    if isinstance(definitions, str):
        definitions = json.loads(definitions)
    preferred = [item for item in definitions if item.get("language") == language]
    fallback = [item for item in definitions if item.get("language") == "zh"] or definitions
    chosen = (preferred or fallback or [{}])[0]
    return str(chosen.get("text") or row.get("term") or "")


def _json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return value


def _canonical(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _session_out(row: dict) -> SessionOut:
    return SessionOut(
        id=row["id"],
        module_id=row["module_id"],
        content_item_id=row["content_item_id"],
        language=row["language"],
        context=_json(row["context"], {}),
        context_hash=row["context_hash"],
        hints_enabled=row["hints_enabled"],
        status=row["status"],
        last_active_at=row["last_active_at"],
        created_at=row["created_at"],
    )


def _message_out(row: dict) -> MessageOut:
    return MessageOut(
        id=row["id"],
        role=row["role"],
        intent=row["intent"],
        content=row["content"],
        language=row["language"],
        anchor=_json(row.get("anchor"), {}),
        knowledge_entry_id=row.get("knowledge_entry_id"),
        created_at=row["created_at"],
    )


def _hint_out(row: dict) -> HintOut:
    return HintOut(
        id=row["id"],
        session_id=row["session_id"],
        kind=row["kind"],
        trigger=row["trigger"],
        prompt=row["prompt"],
        anchor=_json(row.get("anchor"), {}),
        actions=_json(row.get("actions"), []),
        status=row["status"],
        dedupe_key=row["dedupe_key"],
        knowledge_entry_id=row.get("knowledge_entry_id"),
        confidence=row.get("confidence"),
        created_at=row["created_at"],
        responded_at=row.get("responded_at"),
    )


def _with_hint_confidence(conn: Connection, row: dict) -> dict:
    row = dict(row)
    entry_id = row.get("knowledge_entry_id")
    if entry_id:
        row["confidence"] = conn.execute(
            text("SELECT confidence FROM guidance.knowledge_entries WHERE id = :eid"),
            {"eid": entry_id},
        ).scalar_one_or_none()
    return row


def _content_rows(conn: Connection, module_id: str, content_item_id: str) -> dict[str, Any]:
    """Load the transcript/content used for the map and anchor resolution."""

    if module_id == "reading":
        document = conn.execute(
            text(
                """
                SELECT d.id, d.segment_id, d.title, d.language, d.level, d.source_url,
                       d.license_status, d.license_note, d.generation_version, d.metadata
                FROM reading.documents d
                WHERE d.id = CAST(:cid AS uuid)
                """
            ),
            {"cid": content_item_id},
        ).mappings().first()
        if document is None:
            raise HTTPException(status_code=404, detail="reading document not found")
        document = dict(document)
        sentences = _rows(
            conn,
            """
            SELECT id, ordinal, utterance_id, speaker, start_ms, end_ms,
                   faithful_text AS text, clean_text, written_text
            FROM reading.sentences
            WHERE document_id = CAST(:cid AS uuid)
            ORDER BY ordinal
            """,
            {"cid": content_item_id},
        )
        return {
            "module_id": module_id,
            "content_item_id": content_item_id,
            "title": document["title"],
            "segment_id": document["segment_id"],
            "language": document["language"],
            "level": document["level"],
            "sentence_count": len(sentences),
            "duration_ms": max((item["end_ms"] for item in sentences), default=0),
            "sentences": sentences,
            "document": document,
        }

    segment = conn.execute(
        text(
            """
            SELECT s.id, s.idx, s.title, s.summary, s.start_seconds, s.end_seconds,
                   v.title AS source_title, v.channel_name
            FROM segments s
            JOIN video_sources v ON v.id = s.video_source_id
            WHERE s.id = CAST(:cid AS uuid) AND s.deleted_at IS NULL
            """
        ),
        {"cid": content_item_id},
    ).mappings().first()
    if segment is None:
        raise HTTPException(status_code=404, detail="segment not found")
    segment = dict(segment)
    utterances = _rows(
        conn,
        """
        SELECT u.id, u.idx AS ordinal, u.start_seconds, u.end_seconds, u.text,
               sp.display_name AS speaker
        FROM utterances u
        LEFT JOIN speakers sp ON sp.id = u.speaker_id
        WHERE u.segment_id = CAST(:cid AS uuid)
        ORDER BY u.idx
        """,
        {"cid": content_item_id},
    )
    for item in utterances:
        item["start_ms"] = round(float(item.pop("start_seconds")) * 1000)
        item["end_ms"] = round(float(item.pop("end_seconds")) * 1000)
    return {
        "module_id": module_id,
        "content_item_id": content_item_id,
        "title": segment["title"] or segment["source_title"],
        "segment_id": segment["id"],
        "language": "en",
        "level": None,
        "sentence_count": len(utterances),
        "duration_ms": max((item["end_ms"] for item in utterances), default=0),
        "sentences": utterances,
        "segment": segment,
    }


def _sentence_by_anchor(content: dict[str, Any], anchor: AnchorIn | None) -> dict[str, Any] | None:
    sentences = content["sentences"]
    if not sentences:
        return None
    if anchor is None:
        return sentences[0]
    wanted = {anchor.id, anchor.sentence_id}
    for item in sentences:
        if str(item["id"]) in wanted:
            return item
    if anchor.ordinal is not None:
        for item in sentences:
            if int(item["ordinal"]) == anchor.ordinal:
                return item
    needle = (anchor.text or "").strip().lower()
    if needle:
        for item in sentences:
            if needle in str(item["text"]).lower():
                return item
    if anchor.start_ms is not None:
        containing = [
            item
            for item in sentences
            if item["start_ms"] <= anchor.start_ms < item["end_ms"]
        ]
        if containing:
            return containing[0]
        return min(sentences, key=lambda item: abs(item["start_ms"] - anchor.start_ms))
    return sentences[0]


def _load_entries(conn: Connection) -> list[dict]:
    return _rows(
        conn,
        """
        SELECT * FROM guidance.knowledge_entries
        ORDER BY confidence = 'uncertain', term_key
        """,
    )


def _direct_matches(entries: list[dict], text_value: str) -> list[dict]:
    haystack = f" {text_value.lower()} "
    matches = []
    for entry in entries:
        term = entry["term_key"].lower()
        if entry["type"] in {"word", "chunk"}:
            if re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", haystack):
                matches.append(entry)
        elif term in haystack:
            matches.append(entry)
    return matches


def _evidence_rows(conn: Connection, entry_ids: list[str]) -> dict[str, list[dict]]:
    if not entry_ids:
        return {}
    rows = _rows(
        conn,
        """
        SELECT el.knowledge_entry_id, el.source_type, el.source_id, el.relation,
               COALESCE(rs.ordinal, u.idx) AS ordinal,
               COALESCE(rs.start_ms, round(u.start_seconds * 1000)) AS start_ms,
               COALESCE(rs.end_ms, round(u.end_seconds * 1000)) AS end_ms,
               COALESCE(rs.faithful_text, u.text) AS text
        FROM guidance.evidence_links el
        LEFT JOIN reading.sentences rs
          ON el.source_type = 'reading_sentence' AND rs.id = el.source_id
        LEFT JOIN utterances u
          ON el.source_type = 'listening_cue' AND u.id = el.source_id
        WHERE el.knowledge_entry_id = ANY(CAST(:ids AS uuid[]))
        ORDER BY el.knowledge_entry_id, COALESCE(rs.ordinal, u.idx)
        """,
        {"ids": entry_ids},
    )
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(str(row["knowledge_entry_id"]), []).append(
            {
                "source_type": row["source_type"],
                "source_id": str(row["source_id"]),
                "relation": row["relation"],
                "ordinal": row["ordinal"],
                "start_ms": row["start_ms"],
                "end_ms": row["end_ms"],
                "text": row["text"],
            }
        )
    return grouped


def _card(entry: dict, language: str, evidence: list[dict] | None = None) -> KnowledgeCardOut:
    return KnowledgeCardOut(
        id=entry["id"],
        term=entry["term"],
        type=entry["type"],
        language=entry["language"],
        pronunciation=entry.get("pronunciation"),
        definition=_definition(entry, language),
        morphology=_json(entry.get("morphology"), {}),
        word_family=_json(entry.get("word_family"), []),
        etymology=_json(entry.get("etymology"), {}),
        synonyms=_json(entry.get("synonyms"), []),
        antonyms=_json(entry.get("antonyms"), []),
        register_culture=_json(entry.get("register_culture"), {}),
        usage_examples=_json(entry.get("usage_examples"), []),
        sources=_json(entry.get("sources"), []),
        confidence=entry["confidence"],
        evidence=evidence or [],
    )


def _entry_out(entry: dict, language: str, evidence: list[dict] | None = None) -> KnowledgeEntryOut:
    card = _card(entry, language, evidence)
    return KnowledgeEntryOut(
        **card.model_dump(),
        definitions=_json(entry.get("definitions"), []),
        notes=entry.get("notes"),
    )


def _related_entries(
    conn: Connection,
    content: dict[str, Any],
    anchor: AnchorIn | None,
    sentence: dict[str, Any] | None,
    limit: int = 5,
) -> list[dict]:
    entries = _load_entries(conn)
    if not entries:
        return []
    direct = _direct_matches(entries, anchor.text or "") if anchor and anchor.text else []
    if anchor and anchor.type == "token" and anchor.text:
        direct.extend(entry for entry in entries if entry["term_key"] == anchor.text.lower())
    source_ids = []
    if anchor and anchor.id:
        source_ids.append(str(anchor.id))
    if sentence:
        source_ids.append(str(sentence["id"]))
        if sentence.get("utterance_id"):
            source_ids.append(str(sentence["utterance_id"]))
    if content["module_id"] == "reading" and sentence:
        source_types = ("reading_sentence", "listening_cue")
    elif content["module_id"] == "listening" and sentence:
        source_types = ("listening_cue",)
    else:
        source_types = ("speaking_unit", "alignment_unit")
    linked_ids: set[str] = set()
    if source_ids:
        linked_rows = _rows(
            conn,
            """
            SELECT DISTINCT knowledge_entry_id
            FROM guidance.evidence_links
            WHERE source_type = ANY(:types) AND source_id::text = ANY(:ids)
            """,
            {"types": list(source_types), "ids": source_ids},
        )
        linked_ids = {str(row["knowledge_entry_id"]) for row in linked_rows}
    chosen: list[dict] = []
    seen: set[str] = set()
    for entry in direct:
        if str(entry["id"]) not in seen:
            chosen.append(entry)
            seen.add(str(entry["id"]))
    for entry in entries:
        if str(entry["id"]) in linked_ids and str(entry["id"]) not in seen:
            chosen.append(entry)
            seen.add(str(entry["id"]))
    return chosen[:limit]


def _research_cards(conn: Connection, entries: list[dict], language: str) -> list[KnowledgeCardOut]:
    evidence = _evidence_rows(conn, [str(entry["id"]) for entry in entries])
    return [_card(entry, language, evidence.get(str(entry["id"]), [])) for entry in entries]


def _keywords(texts: list[str], limit: int = 4) -> list[str]:
    counts: dict[str, int] = {}
    for value in texts:
        for word in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", value.lower()):
            if word in STOPWORDS:
                continue
            counts[word] = counts.get(word, 0) + 1
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [word for word, _ in ordered[:limit]]


def _clip(value: str, limit: int = 180) -> str:
    clean = " ".join(str(value).split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def _section_summary(language: str, label: str, question: str | None, keywords: list[str]) -> str:
    if language == "en":
        if question:
            return f"{label}: the host asks “{_clip(question, 90)}”; the answer develops around {', '.join(keywords) or 'the main idea'}."
        return f"{label}: context before the first question, introducing the speakers and topic."
    if question:
        return f"{label}：主持人问「{_clip(question, 90)}」，回答围绕 {('、'.join(keywords) or '核心观点')} 展开。"
    return f"{label}：第一个问题之前的背景，交代人物与主题。"


def _build_transcript_map(
    content: dict[str, Any], language: str, module_id: str
) -> GlobalMapOut:
    sentences = content["sentences"]
    if not sentences:
        return GlobalMapOut(
            language=language,
            title=content["title"],
            overview="当前素材还没有可用的文本。",
            duration_ms=0,
            sentence_count=0,
            sections=[],
            questions=[],
            source=module_id,
        )
    turns: list[dict[str, Any]] = []
    for index, item in enumerate(sentences):
        speaker = item.get("speaker") or ""
        if not turns or turns[-1]["speaker"] != speaker:
            turns.append({"speaker": speaker, "start": index, "end": index})
        else:
            turns[-1]["end"] = index
    question_turns = [
        turn_index
        for turn_index, turn in enumerate(turns)
        if turn_index + 1 < len(turns)
        and any("?" in str(sentences[index]["text"]) for index in range(turn["start"], turn["end"] + 1))
        and turn["end"] - turn["start"] + 1 <= 12
        and turns[turn_index + 1]["speaker"] != turn["speaker"]
    ]
    boundaries: list[tuple[str, int, int, str | None, str]] = []
    first_question = turns[question_turns[0]]["start"] if question_turns else len(sentences)
    if first_question > 0:
        boundaries.append(("opening", 0, first_question - 1, None, "开场" if language == "zh" else "Opening"))
    if not question_turns:
        chunk_size = max(1, len(sentences) // 3)
        labels = ["开头", "展开", "收束"] if language == "zh" else ["Start", "Development", "Closing"]
        for part in range(3):
            start = part * chunk_size
            end = len(sentences) - 1 if part == 2 else min(len(sentences) - 1, start + chunk_size - 1)
            if start <= end:
                boundaries.append(("qa" if part < 2 else "closing", start, end, None, labels[part]))
    else:
        for question_index, turn_index in enumerate(question_turns):
            start = turns[turn_index]["start"]
            end = (
                turns[question_turns[question_index + 1]]["start"] - 1
                if question_index + 1 < len(question_turns)
                else len(sentences) - 1
            )
            question = next(
                str(sentences[index]["text"])
                for index in range(start, turns[turn_index]["end"] + 1)
                if "?" in str(sentences[index]["text"])
            )
            label = f"问答 {question_index + 1}" if language == "zh" else f"Q&A {question_index + 1}"
            boundaries.append(("qa", start, end, question, label))
    sections: list[MapSectionOut] = []
    all_questions: list[str] = []
    for kind, start, end, question, label in boundaries:
        block = sentences[start : end + 1]
        texts = [str(item["text"]) for item in block]
        keywords = _keywords(texts, 4)
        scored = sorted(
            block,
            key=lambda item: (
                -sum(1 for kw in keywords if kw in str(item["text"]).lower()),
                len(str(item["text"])),
            ),
        )
        key_points = [
            f"{item.get('speaker') or ''}: {_clip(item['text'], 180)}".strip()
            for item in scored[:2]
        ]
        if question:
            all_questions.append(question)
        sections.append(
            MapSectionOut(
                label=label,
                kind=kind,  # type: ignore[arg-type]
                ordinal_start=int(block[0]["ordinal"]),
                ordinal_end=int(block[-1]["ordinal"]),
                start_ms=int(block[0]["start_ms"]),
                end_ms=int(block[-1]["end_ms"]),
                summary=_section_summary(language, label, question, keywords),
                key_points=key_points,
                question=question,
            )
        )
    duration = content["duration_ms"]
    if language == "en":
        overview = (
            f"{content['title']}: {len(sentences)} sentences, {len(sections)} structural sections. "
            "Start with the opening, follow each question to its answer, then check the closing."
        )
    else:
        overview = (
            f"《{content['title']}》共 {len(sentences)} 句，切成 {len(sections)} 个结构段。"
            "先听开场建立人物与主题，再按问题定位回答，最后用收束检查理解。"
        )
    return GlobalMapOut(
        language=language,
        title=content["title"],
        overview=overview,
        duration_ms=duration,
        sentence_count=len(sentences),
        sections=sections,
        questions=all_questions,
        source=module_id,  # type: ignore[arg-type]
    )


def _build_speaking_map(
    conn: Connection, content: dict[str, Any], language: str, anchor: AnchorIn | None, last_attempt: dict | None
) -> GlobalMapOut:
    target = None
    if anchor and anchor.id:
        target = conn.execute(
            text(
                """
                SELECT target_unit_id, level, text, spoken_text, start_ms, end_ms
                FROM speaking.segments
                WHERE target_unit_id = CAST(:uid AS uuid)
                """
            ),
            {"uid": anchor.id},
        ).mappings().first()
    if target is None:
        target = conn.execute(
            text(
                """
                SELECT target_unit_id, level, text, spoken_text, start_ms, end_ms
                FROM speaking.segments
                WHERE segment_id = CAST(:cid AS uuid)
                ORDER BY start_ms
                LIMIT 1
                """
            ),
            {"cid": content["content_item_id"]},
        ).mappings().first()
    sections: list[MapSectionOut] = []
    if target:
        target = dict(target)
        sections.append(
            MapSectionOut(
                label="练习目标" if language == "zh" else "Practice target",
                kind="focus",
                ordinal_start=0,
                ordinal_end=0,
                start_ms=target["start_ms"],
                end_ms=target["end_ms"],
                summary=(
                    f"当前片段类型：{target['level']}；先听参考，再录一轮。"
                    if language == "zh"
                    else f"Target level: {target['level']}; listen once, then record one take."
                ),
                key_points=[target["text"]],
            )
        )
    dimension_labels = {
        "segmental": "音段准确",
        "prosody": "韵律重音",
        "fluency": "流利度",
        "completeness": "完整度",
    }
    sections.append(
        MapSectionOut(
            label="评分维度" if language == "zh" else "Rubric",
            kind="practice",
            ordinal_start=0,
            ordinal_end=0,
            start_ms=0,
            end_ms=0,
            summary=(
                "本地基线只看四类可解释特征，不冒充教师评分。"
                if language == "zh"
                else "The local baseline reports four interpretable dimensions, not a teacher grade."
            ),
            key_points=[f"{dimension_labels[key]} {round(weight * 100)}%" for key, weight in {
                "segmental": 0.35, "prosody": 0.25, "fluency": 0.20, "completeness": 0.20
            }.items()],
        )
    )
    if last_attempt and last_attempt.get("score") is not None:
        sections.append(
            MapSectionOut(
                label="最近一次尝试" if language == "zh" else "Latest attempt",
                kind="attempt",
                ordinal_start=0,
                ordinal_end=0,
                start_ms=0,
                end_ms=0,
                summary=(
                    f"最近得分 {last_attempt['score']}，先只改一个维度：{last_attempt.get('dimension') or '最弱项'}。"
                    if language == "zh"
                    else f"Latest score {last_attempt['score']}; change one dimension only: "
                    f"{last_attempt.get('dimension') or 'the weakest one'}."
                ),
                key_points=[last_attempt.get("feedback") or ""],
            )
        )
    return GlobalMapOut(
        language=language,
        title=content["title"],
        overview=(
            "口语页的全局地图围绕一个可模仿片段、评分维度和最近一次尝试展开。"
            if language == "zh"
            else "The speaking map stays around one shadowing clip, the rubric and the latest attempt."
        ),
        duration_ms=target["end_ms"] - target["start_ms"] if target else content["duration_ms"],
        sentence_count=1,
        sections=sections,
        questions=[],
        source="speaking",
    )


def build_global_map(
    conn: Connection,
    content: dict[str, Any],
    language: str,
    anchor: AnchorIn | None = None,
    last_attempt: dict | None = None,
) -> GlobalMapOut:
    if content["module_id"] == "speaking":
        return _build_speaking_map(conn, content, language, anchor, last_attempt)
    return _build_transcript_map(content, language, content["module_id"])


def _anchor_payload(
    content: dict[str, Any], sentence: dict[str, Any], anchor: AnchorIn | None
) -> dict[str, Any]:
    return {
        "type": anchor.type if anchor else "sentence",
        "id": str(anchor.id) if anchor and anchor.id else str(sentence["id"]),
        "text": sentence["text"],
        "sentence_id": str(sentence["id"]),
        "ordinal": int(sentence["ordinal"]),
        "start_ms": int(sentence["start_ms"]),
        "end_ms": int(sentence["end_ms"]),
        "annotation_id": anchor.annotation_id if anchor else None,
        "metadata": anchor.metadata if anchor else {},
    }


def build_explanation(
    conn: Connection,
    content: dict[str, Any],
    sentence: dict[str, Any] | None,
    anchor: AnchorIn | None,
    language: str,
) -> AnchorExplanationOut:
    module_id = content["module_id"]
    module_label = MODULE_LABELS[module_id] if language == "zh" else module_id
    if sentence is None:
        text_value = (anchor.text if anchor else "") or content["title"]
        return AnchorExplanationOut(
            language=language,
            anchor_type=anchor.type if anchor else "sentence",
            text=text_value,
            what=(
                f"当前锚点是「{text_value}」，位于{module_label}素材中。"
                if language == "zh"
                else f"The current anchor is “{text_value}” inside the {module_label} material."
            ),
            why=(
                "先建立一个可复述的上下文，再决定要不要深挖。"
                if language == "zh"
                else "Establish one reproducible context before going deeper."
            ),
            action=(
                "先完整听 / 看一遍这一段，再回到锚点。"
                if language == "zh"
                else "Listen or read the whole span once, then return to the anchor."
            ),
        )
    entries = _load_entries(conn)
    matches = _direct_matches(entries, (anchor.text if anchor else "") or sentence["text"])
    chosen = matches[0] if matches else None
    sentence_text = _clip(sentence["text"], 200)
    ordinal = int(sentence["ordinal"])
    if chosen:
        term = chosen["term"]
        type_label = TYPE_LABELS[chosen["type"]] if language == "zh" else TYPE_LABELS_EN[chosen["type"]]
        definition = _definition(chosen, language)
        if language == "zh":
            what = f"你正在看「{term}」这个{type_label}：{definition}"
            why = (
                f"它在当前{module_label}语境的第 {ordinal} 句出现，原句是：{sentence_text}。"
                "先抓住它在句子里的作用，再决定是否展开词源或同反义词。"
            )
            actions = {
                "listening": f"用 0.75× 重听第 {ordinal} 句，只跟读含「{term}」的半句，连续 2 次。",
                "reading": f"先在忠实层定位「{term}」，再切到清洗层确认它是否被展开、省略或改写。",
                "speaking": f"听一遍参考，再用 0.75× 跟读含「{term}」的片段，只关注这一个词的重音。",
            }
        else:
            what = f"You are looking at “{term}” ({type_label}): {definition}"
            why = (
                f"It appears in sentence {ordinal} of the {module_label} material: {sentence_text}. "
                "Grasp its role in the sentence before opening etymology or synonyms."
            )
            actions = {
                "listening": f"Replay sentence {ordinal} at 0.75× and shadow only the half containing “{term}”, twice.",
                "reading": f"Locate “{term}” in the faithful layer, then check the clean layer for expansion or omission.",
                "speaking": f"Listen once, then shadow the span containing “{term}” at 0.75× and focus on its stress.",
            }
        return AnchorExplanationOut(
            language=language,
            anchor_type=anchor.type if anchor else "sentence",
            text=sentence["text"],
            what=what,
            why=why,
            action=actions[module_id],
            sentence_ordinal=ordinal,
            start_ms=int(sentence["start_ms"]),
            end_ms=int(sentence["end_ms"]),
            knowledge_entry_id=chosen["id"],
            confidence=chosen["confidence"],
        )
    if language == "zh":
        what = f"你选中的是第 {ordinal} 句：{sentence_text}"
        why_by_module = {
            "listening": "它处在当前听力材料的问答链中；先确认这句在回答什么问题，再决定是否逐词抠。",
            "reading": "它处在当前阅读文档的结构段中；先看忠实层的口语形式，再对照清洗层和书面层。",
            "speaking": "它是当前模仿目标；先听参考的节奏，再录一轮，不要同时改多个维度。",
        }
        action_by_module = {
            "listening": f"先完整听第 {ordinal} 句一遍，再用 0.75× 重听并在停顿处跟读一次。",
            "reading": f"在忠实层读完第 {ordinal} 句，切到清洗层只比较被展开或被隐藏的 token。",
            "speaking": "先播放参考一次，再录一轮；只挑一个最明显的差异，下一轮再改。",
        }
        why = why_by_module[module_id]
        action = action_by_module[module_id]
    else:
        what = f"You selected sentence {ordinal}: {sentence_text}"
        why = {
            "listening": "It sits in the current Q&A chain; identify the question it answers before drilling words.",
            "reading": "It sits in the current reading section; compare the faithful spoken form with the clean and written layers.",
            "speaking": "It is the current shadowing target; listen for rhythm first and change one dimension per take.",
        }[module_id]
        action = {
            "listening": f"Listen to sentence {ordinal} once, then replay at 0.75× and shadow at the pause.",
            "reading": f"Read sentence {ordinal} in the faithful layer, then compare only expanded or hidden tokens in the clean layer.",
            "speaking": "Play the reference once, record one take, and change only the most obvious difference next.",
        }[module_id]
    return AnchorExplanationOut(
        language=language,
        anchor_type=anchor.type if anchor else "sentence",
        text=sentence["text"],
        what=what,
        why=why,
        action=action,
        sentence_ordinal=ordinal,
        start_ms=int(sentence["start_ms"]),
        end_ms=int(sentence["end_ms"]),
    )


def _resolve_sentence(
    conn: Connection, module_id: str, content_item_id: str, anchor: AnchorIn | None
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    content = _content_rows(conn, module_id, content_item_id)
    sentence = _sentence_by_anchor(content, anchor)
    return content, sentence


def freeze_context(
    conn: Connection,
    payload: SessionCreate,
    auth: AuthContext | None,
) -> dict[str, Any]:
    content, sentence = _resolve_sentence(conn, payload.module_id, payload.content_item_id, payload.anchor)
    anchor_payload = _anchor_payload(content, sentence, payload.anchor) if sentence else {}
    media = {}
    if payload.module_id == "reading":
        document = content["document"]
        media = {
            "source_url": document["source_url"],
            "license_status": document["license_status"],
            "license_note": document["license_note"],
            "non_commercial_demo": bool(_json(document.get("metadata"), {}).get("non_commercial_demo")),
        }
    else:
        media = {
            "source_title": content["segment"]["source_title"],
            "channel_name": content["segment"].get("channel_name"),
            "non_commercial_demo": True,
        }
    snapshot = {
        "module_id": payload.module_id,
        "content_item_id": payload.content_item_id,
        "title": content["title"],
        "language": payload.language,
        "frozen_at": datetime.now(UTC).isoformat(),
        "content": {
            "segment_id": str(content["segment_id"]),
            "duration_ms": int(content["duration_ms"]),
            "sentence_count": int(content["sentence_count"]),
            "level": content.get("level"),
            **media,
        },
        "anchor": anchor_payload,
        "layer": payload.layer,
        "fold_state": payload.fold_state,
        "last_attempt": payload.last_attempt.model_dump() if payload.last_attempt else None,
        "learner": payload.learner.model_dump() if payload.learner else None,
        "user_id": str(auth.user_id) if auth else None,
        "anonymous_id": str(payload.anonymous_id) if payload.anonymous_id else None,
    }
    return snapshot


def _snapshot_for_message(session: dict, anchor: AnchorIn | None, language: str) -> dict[str, Any]:
    context = _json(session["context"], {})
    snapshot = dict(context)
    snapshot["frozen_at"] = datetime.now(UTC).isoformat()
    snapshot["language"] = language
    if anchor:
        sentence = {
            "id": anchor.sentence_id or anchor.id or "",
            "text": anchor.text or "",
            "ordinal": anchor.ordinal or 0,
            "start_ms": anchor.start_ms or 0,
            "end_ms": anchor.end_ms or 0,
        }
        snapshot["anchor"] = {
            "type": anchor.type,
            "id": anchor.id,
            "text": anchor.text,
            "sentence_id": anchor.sentence_id,
            "ordinal": anchor.ordinal,
            "start_ms": anchor.start_ms,
            "end_ms": anchor.end_ms,
            "annotation_id": anchor.annotation_id,
            "metadata": anchor.metadata,
        }
        _ = sentence
    return snapshot


def create_session(
    conn: Connection,
    payload: SessionCreate,
    auth: AuthContext | None,
    anonymous_id: UUID | None = None,
) -> SessionPanelOut:
    anonymous_id = payload.anonymous_id or anonymous_id
    if payload.client_session_id and anonymous_id:
        existing = conn.execute(
            text(
                SESSION_SELECT
                + " WHERE anonymous_id = :anon AND client_session_id = :client"
            ),
            {"anon": anonymous_id, "client": payload.client_session_id},
        ).mappings().first()
        if existing:
            return session_panel(conn, dict(existing))
    snapshot = freeze_context(conn, payload, auth)
    context_hash = _canonical(snapshot)
    if auth is None and anonymous_id is None:
        anonymous_id = uuid4()
    session_registry_id = content_item_uuid(
        conn,
        module=payload.module_id,
        kind="guidance_content",
        source_id=payload.content_item_id,
    )
    row = conn.execute(
        text(
            """
            INSERT INTO guidance.sessions
                (user_id, anonymous_id, client_session_id, module_id, content_item_id,
                 content_item_uuid, language, context, context_hash, hints_enabled)
            VALUES
                (:user_id, :anonymous_id, :client_session_id, :module_id, :content_item_id,
                 :content_item_uuid, :language, CAST(:context AS jsonb), :context_hash, true)
            RETURNING id, user_id, anonymous_id, client_session_id, module_id, content_item_id,
                      language, context, context_hash, hints_enabled, status,
                      last_active_at, created_at
            """
        ),
        {
            "user_id": auth.user_id if auth else None,
            "anonymous_id": anonymous_id,
            "client_session_id": payload.client_session_id,
            "module_id": payload.module_id,
            "content_item_id": payload.content_item_id,
            "content_item_uuid": session_registry_id,
            "language": payload.language,
            "context": json.dumps(snapshot, ensure_ascii=False),
            "context_hash": context_hash,
        },
    ).mappings().first()
    conn.commit()
    return session_panel(conn, dict(row))


def get_session(conn: Connection, session_id: UUID) -> dict:
    return _one(conn, SESSION_SELECT + " WHERE id = :sid", {"sid": session_id}, "guidance session")


def session_panel(conn: Connection, session: dict) -> SessionPanelOut:
    context = _json(session["context"], {})
    language = session["language"]
    anchor = AnchorIn(**(context.get("anchor") or {})) if context.get("anchor") else None
    content, sentence = _resolve_sentence(
        conn, session["module_id"], session["content_item_id"], anchor
    )
    global_map = build_global_map(
        conn, content, language, anchor, _json(context.get("last_attempt"), None)
    )
    explanation = build_explanation(conn, content, sentence, anchor, language)
    entries = _related_entries(conn, content, anchor, sentence)
    research = _research_cards(conn, entries, language)
    hints = [
        _hint_out(row)
        for row in _rows(
            conn,
            "SELECT * FROM guidance.hints WHERE session_id = :sid ORDER BY created_at DESC LIMIT 10",
            {"sid": session["id"]},
        )
    ]
    messages = [
        _message_out(row)
        for row in _rows(
            conn,
            "SELECT * FROM guidance.messages WHERE session_id = :sid ORDER BY created_at LIMIT 50",
            {"sid": session["id"]},
        )
    ]
    return SessionPanelOut(
        session=_session_out(session),
        context=context,
        global_map=global_map,
        explanation=explanation,
        research=research,
        hints=hints,
        messages=messages,
    )


def patch_session(
    conn: Connection, session_id: UUID, payload: SessionPatch, owner: OwnerContext
) -> SessionOut:
    session = get_session(conn, session_id)
    require_session_owner(session, owner, detail="guidance session not found")
    context = _json(session["context"], {})
    fields = payload.model_fields_set
    updates = []
    params: dict[str, Any] = {"sid": session_id}
    if payload.language is not None:
        updates.append("language = :language")
        params["language"] = payload.language
    if payload.hints_enabled is not None:
        updates.append("hints_enabled = :hints_enabled")
        params["hints_enabled"] = payload.hints_enabled
    rebuild = bool(fields & {"anchor", "layer", "fold_state", "last_attempt", "learner"})
    if rebuild:
        anchor = payload.anchor
        if anchor is None and context.get("anchor"):
            anchor = AnchorIn(**context["anchor"])
        last_attempt = payload.last_attempt
        if last_attempt is None and context.get("last_attempt"):
            last_attempt = LastAttemptIn(**context["last_attempt"])
        learner = payload.learner
        if learner is None and context.get("learner"):
            learner = LearnerContext(**context["learner"])
        refresh = SessionCreate(
            module_id=session["module_id"],
            content_item_id=session["content_item_id"],
            anchor=anchor,
            layer=payload.layer if "layer" in fields else context.get("layer"),
            fold_state=payload.fold_state if "fold_state" in fields else context.get("fold_state") or {},
            last_attempt=last_attempt,
            learner=learner,
            language=payload.language or session["language"],
            anonymous_id=UUID(str(session["anonymous_id"])) if session["anonymous_id"] else None,
        )
        snapshot = freeze_context(conn, refresh, None)
        snapshot["user_id"] = context.get("user_id")
        snapshot["anonymous_id"] = context.get("anonymous_id")
        updates.append("context = CAST(:context AS jsonb)")
        params["context"] = json.dumps(snapshot, ensure_ascii=False)
        updates.append("context_hash = :context_hash")
        params["context_hash"] = _canonical(snapshot)
    elif payload.language is not None:
        context["language"] = payload.language
        updates.append("context = CAST(:context AS jsonb)")
        params["context"] = json.dumps(context, ensure_ascii=False)
        updates.append("context_hash = :context_hash")
        params["context_hash"] = _canonical(context)
    if not updates:
        return _session_out(session)
    updates.append("last_active_at = now()")
    row = conn.execute(
        text(
            "UPDATE guidance.sessions SET "
            + ", ".join(updates)
            + " WHERE id = :sid RETURNING id, user_id, anonymous_id, client_session_id, module_id, content_item_id,"
              " language, context, context_hash, hints_enabled, status, last_active_at, created_at"
        ),
        params,
    ).mappings().first()
    conn.commit()
    return _session_out(dict(row))


def _compose_answer(
    session: dict,
    intent: str,
    question: str | None,
    global_map: GlobalMapOut,
    explanation: AnchorExplanationOut,
    cards: list[KnowledgeCardOut],
    language: str,
) -> str:
    module_label = MODULE_LABELS[session["module_id"]]
    if intent == "map":
        lines = [global_map.overview]
        for section in global_map.sections:
            lines.append(f"· {section.label}（第 {section.ordinal_start}–{section.ordinal_end} 句）：{section.summary}")
        return "\n".join(lines)
    if intent == "explain":
        return f"{explanation.what}\n\n为什么练：{explanation.why}\n\n一条可执行建议：{explanation.action}"
    if intent == "research":
        if not cards:
            return "当前锚点还没有可靠的知识条目。先回到当前解释，用一条可执行建议练习；不会为了填满卡片而编造词源。"
        lines = []
        for card in cards:
            lines.append(f"· {card.term}（{TYPE_LABELS[card.type]}，{CONFIDENCE_LABELS[card.confidence]}）：{card.definition}")
            if card.etymology.get("status") == "uncertain":
                lines.append("  词源：资料不足，已标 uncertain，不编造。")
        return "\n".join(lines)
    prompt = (question or "").strip()
    if cards:
        primary = cards[0]
        lines = [f"关于「{prompt or primary.term}」：", primary.definition]
        if primary.morphology:
            parts = [
                f"{key} {value}"
                for key, value in primary.morphology.items()
                if key in {"prefix", "root", "suffix"} and value
            ]
            if parts:
                lines.append("构词：" + "；".join(parts))
        if primary.etymology.get("status") == "uncertain":
            lines.append("词源资料不足，已标 uncertain，不编造。")
        evidence = primary.evidence[0] if primary.evidence else None
        if evidence and evidence.get("ordinal"):
            lines.append(
                f"在材料里的位置：第 {evidence['ordinal']} 句「{_clip(evidence.get('text') or '', 160)}」"
            )
            ordinal = evidence["ordinal"]
            action = {
                "listening": f"用 0.75× 重听第 {ordinal} 句，只跟读含「{primary.term}」的半句，连续 2 次。",
                "reading": f"先在忠实层定位第 {ordinal} 句，再切到清洗层比较「{primary.term}」是否被展开或隐藏。",
                "speaking": f"听一遍参考，再用 0.75× 跟读含「{primary.term}」的片段，只关注一个重音。",
            }[session["module_id"]]
        else:
            lines.append(f"在材料里的位置：{explanation.what}")
            action = explanation.action
        lines.append(f"建议：{action}")
        return "\n".join(line for line in lines if line)
    lines = [
        f"我先把这个问题放回当前{module_label}上下文。",
        explanation.what,
        explanation.why,
        f"建议：{explanation.action}",
    ]
    if global_map.sections:
        section = global_map.sections[0]
        lines.append(f"结构定位：{section.label}（第 {section.ordinal_start}–{section.ordinal_end} 句）。")
    return "\n".join(lines)


def create_message(
    conn: Connection, session_id: UUID, payload: MessageIn, owner: OwnerContext
) -> MessageExchangeOut:
    session = get_session(conn, session_id)
    require_session_owner(session, owner, detail="guidance session not found")
    language = payload.language or session["language"]
    anchor = payload.anchor
    if anchor is None:
        context = _json(session["context"], {})
        anchor = AnchorIn(**(context.get("anchor") or {})) if context.get("anchor") else None
    content, sentence = _resolve_sentence(
        conn, session["module_id"], session["content_item_id"], anchor
    )
    global_map = build_global_map(
        conn, content, language, anchor, _json(_json(session["context"], {}).get("last_attempt"), None)
    )
    explanation = build_explanation(conn, content, sentence, anchor, language)
    entries = _related_entries(conn, content, anchor, sentence)
    cards = _research_cards(conn, entries, language)
    if payload.intent == "ask" and payload.question:
        query_terms = payload.question.lower()
        direct = [entry for entry in _load_entries(conn) if entry["term_key"] in query_terms]
        if direct:
            cards = _research_cards(conn, direct[:3] + [entry for entry in entries if entry["id"] not in {item["id"] for item in direct[:3]}], language)
    snapshot = _snapshot_for_message(session, anchor, language)
    reply_client_id = f"{payload.client_message_id}-reply"[:120]
    existing_reply = conn.execute(
        text(
            "SELECT * FROM guidance.messages WHERE session_id = :sid AND client_message_id = :cid"
        ),
        {"sid": session_id, "cid": reply_client_id},
    ).mappings().first()
    if existing_reply:
        return MessageExchangeOut(
            session=_session_out(session),
            messages=list_messages(conn, session_id),
            reply=_message_out(dict(existing_reply)),
            global_map=global_map,
            explanation=explanation,
            research=cards,
        )
    messages: list[MessageOut] = []
    if payload.intent == "ask" and payload.question:
        user_row = conn.execute(
            text(
                """
                INSERT INTO guidance.messages
                    (session_id, role, intent, content, language, anchor, context_snapshot, client_message_id)
                VALUES
                    (:sid, 'user', 'ask', :content, :language, CAST(:anchor AS jsonb),
                     CAST(:snapshot AS jsonb), :client_id)
                ON CONFLICT (session_id, client_message_id) DO NOTHING
                RETURNING id, role, intent, content, language, anchor, knowledge_entry_id, created_at
                """
            ),
            {
                "sid": session_id,
                "content": payload.question,
                "language": language,
                "anchor": json.dumps(snapshot.get("anchor") or {}, ensure_ascii=False),
                "snapshot": json.dumps(snapshot, ensure_ascii=False),
                "client_id": payload.client_message_id,
            },
        ).mappings().first()
        if user_row:
            messages.append(_message_out(dict(user_row)))
    reply_text = _compose_answer(
        session, payload.intent, payload.question, global_map, explanation, cards, language
    )
    assistant_row = conn.execute(
        text(
            """
            INSERT INTO guidance.messages
                (session_id, role, intent, content, language, anchor, context_snapshot,
                 knowledge_entry_id, client_message_id)
            VALUES
                (:sid, 'assistant', :intent, :content, :language, CAST(:anchor AS jsonb),
                 CAST(:snapshot AS jsonb), :entry_id, :client_id)
            RETURNING id, role, intent, content, language, anchor, knowledge_entry_id, created_at
            """
        ),
        {
            "sid": session_id,
            "intent": payload.intent,
            "content": reply_text,
            "language": language,
            "anchor": json.dumps(snapshot.get("anchor") or {}, ensure_ascii=False),
            "snapshot": json.dumps(snapshot, ensure_ascii=False),
            "entry_id": cards[0].id if cards else None,
            "client_id": f"{payload.client_message_id}-reply"[:120],
        },
    ).mappings().first()
    conn.execute(
        text(
            "UPDATE guidance.sessions SET language = :language, last_active_at = now() WHERE id = :sid"
        ),
        {"language": language, "sid": session_id},
    )
    conn.commit()
    reply = _message_out(dict(assistant_row))
    messages.append(reply)
    return MessageExchangeOut(
        session=_session_out(get_session(conn, session_id)),
        messages=messages,
        reply=reply,
        global_map=global_map,
        explanation=explanation,
        research=cards,
    )


def list_messages(
    conn: Connection, session_id: UUID, limit: int = 100, owner: OwnerContext | None = None
) -> list[MessageOut]:
    session = get_session(conn, session_id)
    if owner is not None:
        require_session_owner(session, owner, detail="guidance session not found")
    rows = _rows(
        conn,
        """
        SELECT id, role, intent, content, language, anchor, knowledge_entry_id, created_at
        FROM guidance.messages
        WHERE session_id = :sid
        ORDER BY created_at
        LIMIT :limit
        """,
        {"sid": session_id, "limit": limit},
    )
    return [_message_out(row) for row in rows]


def _hint_candidate(signals: list, language: str) -> tuple[str, float, str] | None:
    strongest: tuple[str, float, str] | None = None
    priority = {"low_score": 4, "replay": 3, "pause": 2, "skip": 1}
    for signal in signals:
        kind = signal.kind
        value = float(signal.value)
        qualifies = (
            (kind == "replay" and value >= 2)
            or (kind == "pause" and value >= 8)
            or (kind == "low_score" and value < 60)
            or (kind == "skip" and value >= 3)
        )
        if not qualifies:
            continue
        candidate = (kind, value, "")
        if strongest is None or priority[kind] > priority[strongest[0]]:
            strongest = candidate
    return strongest


def _hint_prompt(
    kind: str, value: float, language: str, explanation: AnchorExplanationOut
) -> tuple[str, str]:
    term = explanation.text
    if language == "en":
        prompts = {
            "replay": f"You replayed this span {int(value)} times. Split it into two thought groups and listen once more?",
            "pause": f"The pause here is over {int(value)}s. One hint, without stopping playback?",
            "low_score": f"The latest take scored {value:.0f}. Change one dimension only in the next take?",
            "skip": f"You skipped {int(value)} spans in a row. Switch to a shorter sentence chunk?",
            "confusion": "Several confusion signals appeared. Try one smaller step?",
        }
        return prompts[kind], f"Anchor: {_clip(term, 120)}"
    prompts = {
        "replay": f"你已经重听这一句 {int(value)} 次。要不要先拆成两个意群，再听一遍？",
        "pause": f"这里停顿超过 {int(value)} 秒。先看一条提示，不打断播放？",
        "low_score": f"这次模仿得分 {value:.0f}。下一轮只改一个维度，好吗？",
        "skip": f"你连续跳过了 {int(value)} 个片段。要不要换一个更短的句块？",
        "confusion": "连续出现几个困惑信号。先只处理一个小步骤？",
    }
    return prompts[kind], f"锚点：{_clip(term, 120)}"


def evaluate_hint(
    conn: Connection, session_id: UUID, payload: HintEvaluateIn, owner: OwnerContext
) -> HintEvaluateOut:
    session = get_session(conn, session_id)
    require_session_owner(session, owner, detail="guidance session not found")
    language = payload.language or session["language"]
    if not session["hints_enabled"]:
        return HintEvaluateOut(hint=None, reason="disabled", cooldown_seconds=HINT_COOLDOWN_SECONDS)
    candidate = _hint_candidate(payload.signals, language)
    if candidate is None:
        return HintEvaluateOut(hint=None, reason="below_threshold", cooldown_seconds=HINT_COOLDOWN_SECONDS)
    kind, value, _ = candidate
    anchor = payload.anchor
    if anchor is None:
        context = _json(session["context"], {})
        anchor = AnchorIn(**(context.get("anchor") or {})) if context.get("anchor") else None
    content, sentence = _resolve_sentence(
        conn, session["module_id"], session["content_item_id"], anchor
    )
    explanation = build_explanation(conn, content, sentence, anchor, language)
    anchor_payload = _anchor_payload(content, sentence, anchor) if sentence else {}
    anchor_ref = anchor_payload.get("id") or (anchor.id if anchor and anchor.id else "context")
    dedupe_key = f"{kind}:{anchor_ref}"
    existing = conn.execute(
        text("SELECT * FROM guidance.hints WHERE session_id = :sid AND dedupe_key = :key"),
        {"sid": session_id, "key": dedupe_key},
    ).mappings().first()
    if existing:
        existing = _with_hint_confidence(conn, dict(existing))
        if existing["status"] in {"dismissed", "ignored"}:
            return HintEvaluateOut(
                hint=_hint_out(existing), reason="dismissed", cooldown_seconds=HINT_COOLDOWN_SECONDS
            )
        return HintEvaluateOut(
            hint=_hint_out(existing), reason="existing", cooldown_seconds=HINT_COOLDOWN_SECONDS
        )
    last = conn.execute(
        text(
            """
            SELECT created_at FROM guidance.hints
            WHERE session_id = :sid AND trigger = 'proactive'
            ORDER BY created_at DESC LIMIT 1
            """
        ),
        {"sid": session_id},
    ).scalar_one_or_none()
    if last and datetime.now(UTC) - last < timedelta(seconds=HINT_COOLDOWN_SECONDS):
        return HintEvaluateOut(hint=None, reason="cooldown", cooldown_seconds=HINT_COOLDOWN_SECONDS)
    count = conn.execute(
        text("SELECT count(*) FROM guidance.hints WHERE session_id = :sid AND trigger = 'proactive'"),
        {"sid": session_id},
    ).scalar_one()
    if count >= HINT_MAX_PER_SESSION:
        return HintEvaluateOut(hint=None, reason="cooldown", cooldown_seconds=HINT_COOLDOWN_SECONDS)
    prompt, _anchor_note = _hint_prompt(kind, value, language, explanation)
    row = conn.execute(
        text(
            """
            INSERT INTO guidance.hints
                (session_id, kind, trigger, prompt, anchor, actions, dedupe_key, knowledge_entry_id)
            VALUES
                (:sid, :kind, 'proactive', :prompt, CAST(:anchor AS jsonb),
                 CAST(:actions AS jsonb), :dedupe_key, :entry_id)
            RETURNING *
            """
        ),
        {
            "sid": session_id,
            "kind": kind,
            "prompt": prompt,
            "anchor": json.dumps(anchor_payload, ensure_ascii=False),
            "actions": json.dumps(HINT_ACTIONS),
            "dedupe_key": dedupe_key,
            "entry_id": explanation.knowledge_entry_id,
        },
    ).mappings().first()
    event_registry_id = content_item_uuid(
        conn,
        module="guidance",
        kind="guidance_content",
        source_id=session["content_item_id"],
    )
    conn.execute(
        text(
            """
            INSERT INTO guidance.events
                (session_id, anonymous_id, client_event_id, event_type, module_id,
                 content_item_id, content_item_uuid, annotation_id, trigger,
                 knowledge_entry_id, confidence, payload)
            VALUES
                (:sid, :anon, :client_id, 'hint_shown', 'guidance', :content_id,
                 :content_item_uuid, :annotation_id, 'proactive', :entry_id, :confidence,
                 CAST(:payload AS jsonb))
            ON CONFLICT (session_id, client_event_id) DO NOTHING
            """
        ),
        {
            "sid": session_id,
            "anon": session["anonymous_id"],
            "client_id": payload.client_event_id,
            "content_id": session["content_item_id"],
            "content_item_uuid": event_registry_id,
            "annotation_id": anchor_payload.get("id"),
            "entry_id": explanation.knowledge_entry_id,
            "confidence": explanation.confidence,
            "payload": json.dumps({"kind": kind, "value": value}, ensure_ascii=False),
        },
    )
    conn.commit()
    created = dict(row)
    created["confidence"] = explanation.confidence
    return HintEvaluateOut(
        hint=_hint_out(created), reason="created", cooldown_seconds=HINT_COOLDOWN_SECONDS
    )


def patch_hint(
    conn: Connection, hint_id: UUID, payload: HintPatchIn, owner: OwnerContext
) -> HintOut:
    session = conn.execute(
        text(
            """
            SELECT s.id, s.user_id, s.anonymous_id
            FROM guidance.hints h
            JOIN guidance.sessions s ON s.id = h.session_id
            WHERE h.id = :hid
            """
        ),
        {"hid": hint_id},
    ).mappings().first()
    if session is None:
        raise HTTPException(status_code=404, detail="guidance hint not found")
    require_session_owner(dict(session), owner, detail="guidance hint not found")
    status = {"accept": "accepted", "ignore": "ignored", "later": "later", "dismiss": "dismissed"}[
        payload.action
    ]
    row = conn.execute(
        text(
            """
            UPDATE guidance.hints
            SET status = :status, responded_at = now()
            WHERE id = :hid
            RETURNING *
            """
        ),
        {"status": status, "hid": hint_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="guidance hint not found")
    conn.commit()
    return _hint_out(_with_hint_confidence(conn, dict(row)))


def list_hints(conn: Connection, session_id: UUID, owner: OwnerContext) -> list[HintOut]:
    require_session_owner(
        get_session(conn, session_id), owner, detail="guidance session not found"
    )
    rows = _rows(
        conn,
        "SELECT * FROM guidance.hints WHERE session_id = :sid ORDER BY created_at DESC",
        {"sid": session_id},
    )
    return [_hint_out(_with_hint_confidence(conn, row)) for row in rows]


def create_feedback(
    conn: Connection, session_id: UUID, payload: FeedbackIn, owner: OwnerContext
) -> FeedbackOut:
    session = get_session(conn, session_id)
    require_session_owner(session, owner, detail="guidance session not found")
    if payload.message_id:
        _one(
            conn,
            "SELECT id FROM guidance.messages WHERE id = :mid AND session_id = :sid",
            {"mid": payload.message_id, "sid": session_id},
            "guidance message",
        )
    if payload.hint_id:
        _one(
            conn,
            "SELECT id FROM guidance.hints WHERE id = :hid AND session_id = :sid",
            {"hid": payload.hint_id, "sid": session_id},
            "guidance hint",
        )
    row = conn.execute(
        text(
            """
            INSERT INTO guidance.feedback
                (session_id, message_id, hint_id, knowledge_entry_id, rating, reason)
            VALUES
                (:sid, :message_id, :hint_id, :entry_id, :rating, :reason)
            RETURNING id, session_id, rating, created_at
            """
        ),
        {
            "sid": session_id,
            "message_id": payload.message_id,
            "hint_id": payload.hint_id,
            "entry_id": payload.knowledge_entry_id,
            "rating": payload.rating,
            "reason": payload.reason,
        },
    ).mappings().first()
    confidence = None
    if payload.knowledge_entry_id:
        confidence = conn.execute(
            text("SELECT confidence FROM guidance.knowledge_entries WHERE id = :eid"),
            {"eid": payload.knowledge_entry_id},
        ).scalar_one_or_none()
    feedback_registry_id = content_item_uuid(
        conn,
        module="guidance",
        kind="guidance_content",
        source_id=session["content_item_id"],
    )
    conn.execute(
        text(
            """
            INSERT INTO guidance.events
                (session_id, anonymous_id, client_event_id, event_type, module_id,
                 content_item_id, content_item_uuid, annotation_id, trigger,
                 knowledge_entry_id, confidence, payload)
            VALUES
                (:sid, :anon, :client_id, 'feedback', 'guidance', :content_id,
                 :content_item_uuid, NULL, 'user', :entry_id, :confidence,
                 CAST(:payload AS jsonb))
            ON CONFLICT (session_id, client_event_id) DO NOTHING
            """
        ),
        {
            "sid": session_id,
            "anon": session["anonymous_id"],
            "client_id": f"fb-{row['id']}",
            "content_id": session["content_item_id"],
            "content_item_uuid": feedback_registry_id,
            "entry_id": payload.knowledge_entry_id,
            "confidence": confidence,
            "payload": json.dumps({"rating": payload.rating, "reason": payload.reason}, ensure_ascii=False),
        },
    )
    conn.commit()
    return FeedbackOut(**dict(row))


def list_knowledge(
    conn: Connection,
    query: str | None,
    type_filter: str | None,
    language: str = "zh",
    limit: int = 50,
) -> KnowledgeListOut:
    clauses = []
    params: dict[str, Any] = {"limit": limit}
    if query:
        clauses.append(
            "(term_key ILIKE :q OR definitions::text ILIKE :q OR word_family::text ILIKE :q)"
        )
        params["q"] = f"%{query.lower()}%"
    if type_filter:
        clauses.append("type = :type")
        params["type"] = type_filter
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = _rows(
        conn,
        "SELECT * FROM guidance.knowledge_entries"
        + where
        + " ORDER BY confidence = 'uncertain', type, term_key LIMIT :limit",
        params,
    )
    evidence = _evidence_rows(conn, [str(row["id"]) for row in rows])
    items = [_entry_out(row, language, evidence.get(str(row["id"]), [])) for row in rows]
    total = conn.execute(
        text("SELECT count(*) FROM guidance.knowledge_entries" + where),
        {key: value for key, value in params.items() if key != "limit"},
    ).scalar_one()
    return KnowledgeListOut(total=total, items=items)


def get_knowledge(conn: Connection, entry_id: UUID, language: str = "zh") -> KnowledgeEntryOut:
    row = _one(
        conn,
        "SELECT * FROM guidance.knowledge_entries WHERE id = :eid",
        {"eid": entry_id},
        "knowledge entry",
    )
    evidence = _evidence_rows(conn, [str(entry_id)]).get(str(entry_id), [])
    return _entry_out(row, language, evidence)


def ingest_events(
    conn: Connection,
    session_id: UUID,
    payload: GuidanceEventBatchIn,
    auth: AuthContext | None,
    owner: OwnerContext,
) -> GuidanceEventBatchOut:
    session = get_session(conn, session_id)
    require_session_owner(session, owner, detail="guidance session not found")
    accepted = 0
    duplicates = 0
    event_ids: list[UUID] = []
    for event in payload.events:
        resolved_content_id = event.content_item_id or session["content_item_id"]
        event_registry_id = content_item_uuid(
            conn, module="guidance", kind="guidance_content", source_id=resolved_content_id
        )
        row = conn.execute(
            text(
                """
                INSERT INTO guidance.events
                    (session_id, anonymous_id, client_event_id, event_type, module_id,
                     content_item_id, content_item_uuid, annotation_id, trigger,
                     knowledge_entry_id, confidence, payload)
                VALUES
                    (:sid, :anon, :client_id, :event_type, 'guidance', :content_id,
                     :content_item_uuid, :annotation_id, :trigger, :entry_id, :confidence,
                     CAST(:payload AS jsonb))
                ON CONFLICT (session_id, client_event_id) DO NOTHING
                RETURNING id
                """
            ),
            {
                "sid": session_id,
                "anon": payload.anonymous_id or session["anonymous_id"],
                "client_id": event.client_event_id,
                "event_type": event.event_type,
                "content_id": resolved_content_id,
                "content_item_uuid": event_registry_id,
                "annotation_id": event.annotation_id,
                "trigger": event.trigger,
                "entry_id": event.knowledge_entry_id,
                "confidence": event.confidence,
                "payload": json.dumps(event.payload, ensure_ascii=False),
            },
        ).first()
        if row is None:
            duplicates += 1
            continue
        accepted += 1
        event_ids.append(row[0])
    record_ingest(conn, "guidance", accepted, duplicates)
    conn.commit()
    return GuidanceEventBatchOut(accepted=accepted, duplicates=duplicates, event_ids=event_ids)
