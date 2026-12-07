"""Writing studio SQL and deterministic composition.

Stage 6 is rules-only: task prompts come from templates, metrics come from
observable text properties, feedback comes from fixed checks.  No cloud LLM is
called and no grammar correctness is claimed.
"""

from __future__ import annotations

import json
import re
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ...auth import AuthContext
from ...platform.content_registry import content_item_uuid
from ...platform.events import record_ingest
from ..ownership import OwnerContext, require_session_owner
from . import metrics
from .schemas import (
    AttemptOut,
    DraftOut,
    DraftSaveIn,
    DraftSaveOut,
    EvaluateIn,
    EvaluateOut,
    FeedbackOut,
    FeedbackPatchIn,
    ItemUsageIn,
    ItemUsageRecordOut,
    LearnedItemListOut,
    LearnedItemOut,
    PromptGenerateIn,
    RevisionOut,
    TargetProgressOut,
    TrendPointOut,
    UsageItemOut,
    UsageListOut,
    UsageSummaryOut,
    WritingEventBatchIn,
    WritingEventBatchOut,
    WritingPromptOut,
    WritingSessionCreate,
    WritingSessionOut,
    WritingSessionPanelOut,
    WritingSessionPatch,
)

GENERATOR_VERSION = "writing-rules-v1"
MODULE_LABELS = {"listening": "听力", "reading": "阅读", "speaking": "口语"}
GENRE_LABELS = {
    "personal_narrative": "个人叙事",
    "work": "工作场景",
    "story": "故事",
    "diary": "日记",
    "topic_response": "话题回应",
    "retell": "复述写作",
}
DIFFICULTY_LABELS = {
    "word": "词组级",
    "short": "短句级",
    "paragraph": "段落级",
    "full": "全文级",
}
WORD_RANGES = {
    "word": (10, 30),
    "short": (30, 60),
    "paragraph": (60, 120),
    "full": (120, 200),
}
TARGET_COUNTS = {"word": 3, "short": 4, "paragraph": 5, "full": 6}
TYPE_PREFERENCE = {
    "word": {"word": 3, "chunk": 2, "sentence": 0},
    "short": {"word": 2, "chunk": 3, "sentence": 1},
    "paragraph": {"word": 1, "chunk": 3, "sentence": 2},
    "full": {"word": 0, "chunk": 2, "sentence": 3},
}
INTEREST_HINTS = {
    "销售": "sales", "工作": "work", "职业": "career", "商业": "business",
    "旅行": "travel", "科技": "technology", "教育": "education",
    "健康": "health", "文化": "culture", "故事": "story", "阅读": "reading",
    "口语": "speaking", "听力": "listening", "写作": "writing",
}
MODULE_ORDER = {"listening": 0, "reading": 1, "speaking": 2}
TYPE_ORDER = {"sentence": 0, "chunk": 1, "word": 2}

TASK_TEXT = {
    "personal_narrative": {
        "word": "围绕一次真实经历，写出 5 组「人物 + 动作 + 感受」的英文关键词。",
        "short": "写 3–5 句，讲一件最近发生的小事：发生了什么、你的反应、结果。",
        "paragraph": "写一段叙事：交代时间地点，描述一个转折，并说明你的感受或收获。",
        "full": "写一篇完整叙事：开头设定场景，中间写冲突与选择，结尾反思这件事的影响。",
    },
    "work": {
        "word": "设想你要向同事说明一个工作问题，先写出问题、影响、请求三组英文关键词。",
        "short": "用 3–5 个英文短句向同事说明一个问题、它影响到谁，以及你希望对方做什么。",
        "paragraph": "写一段工作消息：描述问题、给出一个证据或例子、提出下一步。",
        "full": "写一封工作邮件：背景、问题、影响、可选方案与你建议的下一步。",
    },
    "story": {
        "word": "写 5 组故事关键词：人物、目标、障碍、转折、结局。",
        "short": "用 3–5 句写一个微型故事：谁想要什么、遇到什么阻碍、最后怎样。",
        "paragraph": "写一段故事：设置一个具体场景，让主角做出一个选择，并给出结果。",
        "full": "写一篇故事：开头建立人物与愿望，中段制造冲突，结尾用行动或对话收束。",
    },
    "diary": {
        "word": "用英文关键词记录今天：三件发生的事、两个感受、一个明天的计划。",
        "short": "写 3–5 句英文日记：今天最值得记住的一个瞬间，以及它为什么重要。",
        "paragraph": "写一则英文日记：按时间顺序记录一个片段，并写一句自我观察。",
        "full": "写一篇英文日记：回顾一天的高光与低谷，分析原因，并给明天一个具体行动。",
    },
    "topic_response": {
        "word": "围绕给定话题，写支持与反对各 3 个英文关键词。",
        "short": "用 3–5 句回应话题：先表明立场，再给一个理由或例子。",
        "paragraph": "写一段话题回应：表明立场、给出两个理由，并用一个例子支撑。",
        "full": "写一篇话题回应：引入话题、表明立场、给出两个理由与一个反例，最后总结。",
    },
    "retell": {
        "word": "从刚学过的材料中选 5 个关键词，写出它们之间的联系。",
        "short": "用 3–5 句复述刚学过的材料：谁、发生了什么、结论是什么。",
        "paragraph": "用一段话复述刚学过的材料，保留关键人物、数字和结论。",
        "full": "完整复述刚学过的材料：背景、主要观点、关键细节和你的评价。",
    },
}

PROMPT_SELECT = """
    SELECT id, title, prompt, genre, level, source_segment_id, rubric, created_at,
           difficulty, goal, interests, target_items, instructions_zh, source,
           generator_version, metadata
    FROM writing.prompts
"""
SESSION_SELECT = """
    SELECT id, user_id, anonymous_id, client_session_id, prompt_id, content_item_id, goal,
           interests, status, started_at, last_active_at, ended_at, created_at, updated_at
    FROM writing.sessions
"""
DRAFT_SELECT = """
    SELECT id, session_id, prompt_id, version, content, word_count, status,
           metrics, created_at, updated_at
    FROM writing.drafts
"""
REVISION_SELECT = """
    SELECT id, draft_id, version, content, word_count, diff, metrics, note, created_at
    FROM writing.revisions
"""
ATTEMPT_SELECT = """
    SELECT id, session_id, prompt_id, draft_id, revision_id, metric_version,
           metrics, target_coverage, created_at
    FROM writing.attempts
"""
FEEDBACK_SELECT = """
    SELECT id, attempt_id, draft_id, code, severity, message, suggestion, evidence,
           metric, status, created_at, responded_at
    FROM writing.feedback
"""
USAGE_SELECT = """
    SELECT id, source_module, content_item_id, anchor_id, item_type, text,
           normalized, used, count, attempt_id, created_at
    FROM writing.item_usage
"""

LEARNED_QUERIES = {
    ("listening", "sentence"): """
        SELECT 'listening' AS source_module, au.segment_id::text AS content_item_id,
               au.id::text AS source_id, au.id::text AS anchor_id, 'sentence' AS item_type,
               au.text AS text, COALESCE(NULLIF(p.text, ''), s.title) AS example,
               s.title AS source_title, au.ordinal, au.start_ms, au.end_ms
        FROM core.alignment_units au
        JOIN segments s ON s.id = au.segment_id AND s.deleted_at IS NULL
        LEFT JOIN core.alignment_units p ON p.id = au.parent_id
        WHERE au.level = 'sentence' AND (CAST(:q AS text) IS NULL OR au.text ILIKE :q)
          AND au.alignment_version_id = (
              SELECT av.id FROM core.alignment_versions av
              WHERE av.segment_id = au.segment_id
              ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
        ORDER BY au.ordinal LIMIT :cap
    """,
    ("listening", "chunk"): """
        SELECT 'listening' AS source_module, au.segment_id::text AS content_item_id,
               au.id::text AS source_id, au.id::text AS anchor_id, 'chunk' AS item_type,
               au.text AS text, p.text AS example, s.title AS source_title,
               au.ordinal, au.start_ms, au.end_ms
        FROM core.alignment_units au
        JOIN segments s ON s.id = au.segment_id AND s.deleted_at IS NULL
        LEFT JOIN core.alignment_units p ON p.id = au.parent_id
        WHERE au.level = 'chunk' AND (CAST(:q AS text) IS NULL OR au.text ILIKE :q)
          AND au.alignment_version_id = (
              SELECT av.id FROM core.alignment_versions av
              WHERE av.segment_id = au.segment_id
              ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
        ORDER BY au.ordinal LIMIT :cap
    """,
    ("listening", "word"): """
        SELECT 'listening' AS source_module, au.segment_id::text AS content_item_id,
               au.id::text AS source_id, au.id::text AS anchor_id, 'word' AS item_type,
               au.text AS text, p.text AS example, s.title AS source_title,
               au.ordinal, au.start_ms, au.end_ms
        FROM core.alignment_units au
        JOIN segments s ON s.id = au.segment_id AND s.deleted_at IS NULL
        LEFT JOIN core.alignment_units p ON p.id = au.parent_id
        WHERE au.level = 'word' AND (CAST(:q AS text) IS NULL OR au.text ILIKE :q)
          AND au.alignment_version_id = (
              SELECT av.id FROM core.alignment_versions av
              WHERE av.segment_id = au.segment_id
              ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
        ORDER BY au.ordinal LIMIT :cap
    """,
    ("reading", "sentence"): """
        SELECT 'reading' AS source_module, s.document_id::text AS content_item_id,
               s.id::text AS source_id, s.id::text AS anchor_id, 'sentence' AS item_type,
               s.written_text AS text, s.faithful_text AS example, d.title AS source_title,
               s.ordinal, s.start_ms, s.end_ms, s.id::text AS sentence_id
        FROM reading.sentences s
        JOIN reading.documents d ON d.id = s.document_id AND d.status = 'published'
        WHERE s.written_text <> '' AND (CAST(:q AS text) IS NULL OR s.written_text ILIKE :q)
        ORDER BY s.ordinal LIMIT :cap
    """,
    ("reading", "chunk"): """
        SELECT 'reading' AS source_module, pu.document_id::text AS content_item_id,
               pu.id::text AS source_id, pu.id::text AS anchor_id, 'chunk' AS item_type,
               btrim(pu.replacement_text, ' .,!?;:') AS text, pu.source_text AS example, d.title AS source_title,
               rs.ordinal, rs.start_ms, rs.end_ms, pu.sentence_id::text AS sentence_id
        FROM reading.paraphrase_units pu
        JOIN reading.documents d ON d.id = pu.document_id AND d.status = 'published'
        LEFT JOIN reading.sentences rs ON rs.id = pu.sentence_id
        WHERE pu.scope = 'chunk' AND pu.status = 'published'
          AND btrim(pu.replacement_text, ' .,!?;:') <> ''
          AND (CAST(:q AS text) IS NULL OR pu.replacement_text ILIKE :q OR pu.source_text ILIKE :q)
        ORDER BY rs.ordinal, pu.id LIMIT :cap
    """,
    ("reading", "word"): """
        SELECT 'reading' AS source_module, t.document_id::text AS content_item_id,
               t.id::text AS source_id, t.id::text AS anchor_id, 'word' AS item_type,
               btrim(t.text, ' .,!?;:"“”()') AS text, rs.faithful_text AS example,
               d.title AS source_title, t.ordinal, t.start_ms, t.end_ms, t.sentence_id::text AS sentence_id
        FROM reading.tokens t
        JOIN reading.sentences rs ON rs.id = t.sentence_id
        JOIN reading.documents d ON d.id = t.document_id AND d.status = 'published'
        WHERE t.layer = 'faithful' AND (CAST(:q AS text) IS NULL OR t.text ILIKE :q)
        ORDER BY t.ordinal LIMIT :cap
    """,
    ("speaking", "sentence"): """
        SELECT 'speaking' AS source_module, sg.segment_id::text AS content_item_id,
               sg.id::text AS source_id, sg.id::text AS anchor_id, 'sentence' AS item_type,
               sg.text AS text, COALESCE(s.summary, sg.text) AS example, s.title AS source_title,
               0 AS ordinal, sg.start_ms, sg.end_ms, sg.target_unit_id::text AS target_unit_id
        FROM speaking.segments sg
        JOIN segments s ON s.id = sg.segment_id
        WHERE sg.level = 'sentence' AND (CAST(:q AS text) IS NULL OR sg.text ILIKE :q)
        ORDER BY sg.start_ms LIMIT :cap
    """,
    ("speaking", "chunk"): """
        SELECT 'speaking' AS source_module, sg.segment_id::text AS content_item_id,
               sg.id::text AS source_id, sg.id::text AS anchor_id, 'chunk' AS item_type,
               sg.text AS text, COALESCE(s.summary, sg.text) AS example, s.title AS source_title,
               0 AS ordinal, sg.start_ms, sg.end_ms, sg.target_unit_id::text AS target_unit_id
        FROM speaking.segments sg
        JOIN segments s ON s.id = sg.segment_id
        WHERE sg.level = 'chunk' AND (CAST(:q AS text) IS NULL OR sg.text ILIKE :q)
        ORDER BY sg.start_ms LIMIT :cap
    """,
    ("speaking", "word"): """
        SELECT 'speaking' AS source_module, sg.segment_id::text AS content_item_id,
               sg.id::text AS source_id, sg.id::text AS anchor_id, 'word' AS item_type,
               sg.text AS text, COALESCE(s.summary, sg.text) AS example, s.title AS source_title,
               0 AS ordinal, sg.start_ms, sg.end_ms, sg.target_unit_id::text AS target_unit_id
        FROM speaking.segments sg
        JOIN segments s ON s.id = sg.segment_id
        WHERE sg.level = 'word' AND (CAST(:q AS text) IS NULL OR sg.text ILIKE :q)
        ORDER BY sg.start_ms LIMIT :cap
    """,
}


def _rows(conn: Connection, sql: str, params: dict[str, Any] | None = None) -> list[dict]:
    return [dict(row) for row in conn.execute(text(sql), params or {}).mappings()]


def _one(conn: Connection, sql: str, params: dict[str, Any], label: str) -> dict:
    row = conn.execute(text(sql), params).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return dict(row)


def _json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return value


def _clip(value: str, limit: int = 160) -> str:
    clean = " ".join(str(value).split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def _prompt_out(row: dict) -> WritingPromptOut:
    return WritingPromptOut(
        id=row["id"],
        title=row["title"],
        prompt=row["prompt"],
        genre=row["genre"],
        level=row["level"],
        source_segment_id=row["source_segment_id"],
        rubric=_json(row["rubric"], {}),
        created_at=row["created_at"],
        difficulty=row["difficulty"],
        goal=row["goal"],
        interests=row["interests"] or [],
        target_items=_json(row["target_items"], []),
        instructions_zh=row["instructions_zh"],
        source=row["source"],
        generator_version=row["generator_version"],
        metadata=_json(row["metadata"], {}),
    )


def _session_out(row: dict) -> WritingSessionOut:
    return WritingSessionOut(
        id=row["id"],
        prompt_id=row["prompt_id"],
        content_item_id=row["content_item_id"],
        goal=row["goal"],
        interests=row["interests"] or [],
        status=row["status"],
        started_at=row["started_at"],
        last_active_at=row["last_active_at"],
        ended_at=row["ended_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _draft_out(row: dict) -> DraftOut:
    return DraftOut(
        id=row["id"],
        session_id=row["session_id"],
        prompt_id=row["prompt_id"],
        version=row["version"],
        content=row["content"],
        word_count=row["word_count"],
        status=row["status"],
        metrics=_json(row["metrics"], {}),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _revision_out(row: dict) -> RevisionOut:
    return RevisionOut(
        id=row["id"],
        draft_id=row["draft_id"],
        version=row["version"],
        content=row["content"],
        word_count=row["word_count"],
        diff=_json(row["diff"], {}),
        metrics=_json(row["metrics"], {}),
        note=row["note"],
        created_at=row["created_at"],
    )


def _attempt_out(row: dict) -> AttemptOut:
    coverage = row["target_coverage"]
    return AttemptOut(
        id=row["id"],
        session_id=row["session_id"],
        prompt_id=row["prompt_id"],
        draft_id=row["draft_id"],
        revision_id=row["revision_id"],
        metric_version=row["metric_version"],
        metrics=_json(row["metrics"], {}),
        target_coverage=float(coverage) if coverage is not None else None,
        created_at=row["created_at"],
    )


def _feedback_out(row: dict) -> FeedbackOut:
    return FeedbackOut(
        id=row["id"],
        attempt_id=row["attempt_id"],
        draft_id=row["draft_id"],
        code=row["code"],
        severity=row["severity"],
        message=row["message"],
        suggestion=row["suggestion"],
        evidence=_json(row["evidence"], {}),
        metric=row["metric"],
        status=row["status"],
        created_at=row["created_at"],
        responded_at=row["responded_at"],
    )


def _usage_out(row: dict) -> UsageItemOut:
    return UsageItemOut(
        id=row["id"],
        source_module=row["source_module"],
        content_item_id=row["content_item_id"],
        anchor_id=row["anchor_id"],
        item_type=row["item_type"],
        text=row["text"],
        normalized=row["normalized"],
        used=row["used"],
        count=row["count"],
        attempt_id=row["attempt_id"],
        created_at=row["created_at"],
    )


def get_prompt(conn: Connection, prompt_id: UUID) -> dict:
    return _one(
        conn,
        PROMPT_SELECT + " WHERE id = :pid AND status = 'published'",
        {"pid": prompt_id},
        "writing prompt",
    )


def list_prompts(
    conn: Connection,
    genre: str | None = None,
    difficulty: str | None = None,
    limit: int = 30,
    language: str | None = None,
) -> list[WritingPromptOut]:
    clauses = ["status = 'published'"]
    params: dict[str, Any] = {"limit": limit}
    if genre:
        clauses.append("genre = :genre")
        params["genre"] = genre
    if difficulty:
        clauses.append("difficulty = :difficulty")
        params["difficulty"] = difficulty
    if language:
        clauses.append(
            """
            EXISTS (
                SELECT 1 FROM language.content_tags t
                WHERE t.content_type = 'writing_prompt'
                  AND t.content_id = writing.prompts.id::text AND t.language = :language
            )
            """
        )
        params["language"] = language
    rows = _rows(
        conn,
        PROMPT_SELECT + " WHERE " + " AND ".join(clauses)
        + " ORDER BY created_at DESC LIMIT :limit",
        params,
    )
    return [_prompt_out(row) for row in rows]


def get_session(conn: Connection, session_id: UUID) -> dict:
    return _one(conn, SESSION_SELECT + " WHERE id = :sid", {"sid": session_id}, "writing session")


def get_draft(conn: Connection, session_id: UUID) -> dict:
    return _one(
        conn,
        DRAFT_SELECT + " WHERE session_id = :sid",
        {"sid": session_id},
        "writing draft",
    )


def _record_event(
    conn: Connection,
    session: dict,
    event_type: str,
    client_event_id: str | None = None,
    *,
    content_item_id: str | None = None,
    annotation_id: str | None = None,
    prompt_id: UUID | str | None = None,
    draft_id: UUID | str | None = None,
    metric_version: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    resolved_content_id = content_item_id or session.get("content_item_id")
    event_registry_id = content_item_uuid(
        conn, module="writing", kind="writing_content", source_id=resolved_content_id
    )
    conn.execute(
        text(
            """
            INSERT INTO writing.events
                (session_id, anonymous_id, client_event_id, event_type, module_id,
                 content_item_id, content_item_uuid, annotation_id, prompt_id, draft_id,
                 metric_version, payload)
            VALUES
                (:sid, :anon, :client_id, :event_type, 'writing',
                 :content_id, :content_item_uuid, :annotation_id, :prompt_id, :draft_id,
                 :metric_version, CAST(:payload AS jsonb))
            ON CONFLICT (session_id, client_event_id) DO NOTHING
            """
        ),
        {
            "sid": session["id"],
            "anon": session.get("anonymous_id"),
            "client_id": client_event_id or f"srv-{uuid4().hex}",
            "event_type": event_type,
            "content_id": resolved_content_id,
            "content_item_uuid": event_registry_id,
            "annotation_id": annotation_id,
            "prompt_id": prompt_id or session["prompt_id"],
            "draft_id": draft_id,
            "metric_version": metric_version,
            "payload": json.dumps(payload or {}, ensure_ascii=False),
        },
    )


def _touch_session(conn: Connection, session_id: UUID) -> None:
    conn.execute(
        text("UPDATE writing.sessions SET last_active_at = now() WHERE id = :sid"),
        {"sid": session_id},
    )


def _prompt_targets(prompt: dict) -> list[dict[str, Any]]:
    targets = _json(prompt.get("target_items"), [])
    return [target for target in targets if str(target.get("text") or "").strip()]


def collect_learned_items(
    conn: Connection,
    module: str | None = None,
    query: str | None = None,
    limit: int = 90,
) -> list[LearnedItemOut]:
    """Return a balanced cross-module workbench of learned words/chunks/sentences."""

    modules = [module] if module else ["listening", "reading", "speaking"]
    combos = 3 if module else 9
    cap = max(8, limit // combos + 1)
    pattern = f"%{query.strip()}%" if query and query.strip() else None
    items: list[LearnedItemOut] = []
    seen: set[tuple[str, str, str]] = set()
    for current_module in modules:
        for item_type in ("sentence", "chunk", "word"):
            sql = LEARNED_QUERIES.get((current_module, item_type))
            if sql is None:
                continue
            for row in _rows(conn, sql, {"q": pattern, "cap": cap}):
                raw = str(row["text"] or "").strip()
                normalized = metrics.normalize_text(raw)
                if not normalized:
                    continue
                key = (row["source_module"], row["anchor_id"], normalized)
                if key in seen:
                    continue
                seen.add(key)
                items.append(
                    LearnedItemOut(
                        source_module=row["source_module"],
                        content_item_id=row["content_item_id"],
                        source_id=row["source_id"],
                        anchor_id=row["anchor_id"],
                        item_type=row["item_type"],
                        text=raw,
                        normalized=normalized,
                        example=_clip(row["example"], 240) if row["example"] else None,
                        source_title=row["source_title"],
                        ordinal=row["ordinal"],
                        start_ms=row["start_ms"],
                        end_ms=row["end_ms"],
                        anchor={
                            "type": row["item_type"],
                            "id": row["anchor_id"],
                            "source_module": row["source_module"],
                            "content_item_id": row["content_item_id"],
                            "sentence_id": row.get("sentence_id"),
                            "target_unit_id": row.get("target_unit_id"),
                            "ordinal": row["ordinal"],
                            "start_ms": row["start_ms"],
                            "end_ms": row["end_ms"],
                        },
                    )
                )
    items.sort(
        key=lambda item: (
            MODULE_ORDER.get(item.source_module, 9),
            TYPE_ORDER.get(item.item_type, 9),
            item.ordinal if item.ordinal is not None else 0,
            item.normalized,
        )
    )
    return items[:limit]


def learned_items(
    conn: Connection, module: str | None, query: str | None, limit: int
) -> LearnedItemListOut:
    items = collect_learned_items(conn, module, query, limit)
    return LearnedItemListOut(total=len(items), items=items)


def _interest_keywords(goal: str | None, interests: list[str]) -> set[str]:
    raw = " ".join([goal or "", *interests]).lower()
    keywords = {word for word in re.findall(r"[a-z][a-z'-]{2,}", raw)}
    for label, hint in INTEREST_HINTS.items():
        if label in raw:
            keywords.add(hint)
    return keywords


def _auto_targets(
    conn: Connection,
    genre: str,
    difficulty: str,
    goal: str | None,
    interests: list[str],
) -> list[dict[str, Any]]:
    pool = collect_learned_items(conn, None, None, 240)
    keywords = _interest_keywords(goal, interests)

    def score(item: LearnedItemOut) -> tuple:
        haystack = f"{item.text} {item.example or ''}".lower()
        hits = sum(1 for keyword in keywords if keyword in haystack)
        return (
            -hits,
            MODULE_ORDER.get(item.source_module, 9),
            item.ordinal if item.ordinal is not None else 0,
            len(item.text),
            item.normalized,
        )

    buckets: dict[str, list[LearnedItemOut]] = {"word": [], "chunk": [], "sentence": []}
    for item in sorted(pool, key=score):
        if item.source_module == "listening" and item.item_type == "chunk":
            # Alignment chunks split mid-phrase; keep them in the workbench but
            # do not make them required task targets.
            continue
        if len(item.text) > 160:
            continue
        buckets[item.item_type].append(item)
    preference = TYPE_PREFERENCE[difficulty]
    order = sorted(preference, key=lambda item_type: -preference[item_type])
    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()
    cursor = {item_type: 0 for item_type in order}
    while len(chosen) < TARGET_COUNTS[difficulty]:
        progressed = False
        for item_type in order:
            bucket = buckets[item_type]
            while cursor[item_type] < len(bucket):
                item = bucket[cursor[item_type]]
                cursor[item_type] += 1
                if item.normalized in seen:
                    continue
                seen.add(item.normalized)
                chosen.append(
                    {
                        "text": item.text,
                        "example": item.example,
                        "source_module": item.source_module,
                        "content_item_id": item.content_item_id,
                        "anchor_id": item.anchor_id,
                        "item_type": item.item_type,
                    }
                )
                progressed = True
                break
            if len(chosen) >= TARGET_COUNTS[difficulty]:
                break
        if not progressed:
            break
    return chosen


def build_rubric(difficulty: str, targets: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "mode": "rules",
        "metric_version": metrics.METRIC_VERSION,
        "word_range": list(WORD_RANGES[difficulty]),
        "target_items": [str(target["text"]) for target in targets],
        "checks": [
            "native_ratio", "ttr", "msttr", "avg_sentence_length",
            "target_coverage", "repetition", "spelling",
        ],
        "not_graded": ["grammar_correctness", "teacher_score"],
    }


def build_instruction_text(
    genre: str,
    difficulty: str,
    level: str,
    goal: str | None,
    interests: list[str],
    targets: list[dict[str, Any]],
) -> str:
    minimum, maximum = WORD_RANGES[difficulty]
    genre_label = GENRE_LABELS[genre]
    difficulty_label = DIFFICULTY_LABELS[difficulty]
    lines = [
        f"【任务】{genre_label} · {difficulty_label}（{level}）",
        TASK_TEXT[genre][difficulty],
        "",
        f"【语言】用英文输出，目标 {minimum}–{maximum} 词。卡住时可以先用中文写关键词，"
        "再把它们逐步替换成英文；专有名词可以保留。",
    ]
    if goal:
        lines.append(f"【学习目标】{goal}")
    if interests:
        lines.append(f"【兴趣线索】{'、'.join(interests)}")
    if targets:
        lines.append("")
        lines.append("【已学表达】尽量自然用上，不必全部塞进一句话：")
        for target in targets:
            origin = MODULE_LABELS.get(str(target.get("source_module") or ""), "已学内容")
            sample = target.get("example")
            suffix = ""
            if sample and str(sample).strip() and str(sample).strip() != str(target["text"]).strip():
                suffix = f"；来源例句：{_clip(str(sample), 110)}"
            lines.append(f"· {target['text']}（{origin}{suffix}）")
    lines.extend(
        [
            "",
            "【写法提示】先列 2–3 个要点再成段；写完保存，系统只给出可解释的基础指标"
            "（母语占比、词汇多样性、句长、目标表达覆盖、重复与基础拼写），"
            "不评判语法正确性，也不给教师式分数。",
        ]
    )
    return "\n".join(lines)


def generate_prompt(conn: Connection, payload: PromptGenerateIn) -> WritingPromptOut:
    targets = [target.model_dump() for target in payload.target_items]
    if not targets:
        targets = _auto_targets(conn, payload.genre, payload.difficulty, payload.goal, payload.interests)
    instructions = build_instruction_text(
        payload.genre,
        payload.difficulty,
        payload.level,
        payload.goal,
        payload.interests,
        targets,
    )
    title = f"{GENRE_LABELS[payload.genre]} · {DIFFICULTY_LABELS[payload.difficulty]}写作"
    if payload.interests:
        title += f"（{_clip(payload.interests[0], 12)}）"
    source_segment_id = None
    for target in targets:
        if target.get("source_module") == "listening" and target.get("content_item_id"):
            try:
                source_segment_id = UUID(str(target["content_item_id"]))
            except ValueError:
                source_segment_id = None
            break
    rubric = build_rubric(payload.difficulty, targets)
    metadata = {
        "generator_version": GENERATOR_VERSION,
        "genre": payload.genre,
        "difficulty": payload.difficulty,
        "target_count": len(targets),
        "interest_keywords": sorted(_interest_keywords(payload.goal, payload.interests)),
    }
    row = conn.execute(
        text(
            """
            INSERT INTO writing.prompts
                (title, prompt, genre, level, source_segment_id, rubric, status,
                 difficulty, goal, interests, target_items, instructions_zh, source,
                 generator_version, metadata)
            VALUES
                (:title, :prompt, :genre, :level, :source_segment_id,
                 CAST(:rubric AS jsonb), 'published', :difficulty, :goal,
                 :interests, CAST(:target_items AS jsonb), :instructions_zh, 'rule',
                 :generator_version, CAST(:metadata AS jsonb))
            RETURNING id, title, prompt, genre, level, source_segment_id, rubric, created_at,
                      difficulty, goal, interests, target_items, instructions_zh, source,
                      generator_version, metadata
            """
        ),
        {
            "title": title,
            "prompt": instructions,
            "genre": payload.genre,
            "level": payload.level,
            "source_segment_id": source_segment_id,
            "rubric": json.dumps(rubric, ensure_ascii=False),
            "difficulty": payload.difficulty,
            "goal": payload.goal,
            "interests": payload.interests,
            "target_items": json.dumps(targets, ensure_ascii=False),
            "instructions_zh": instructions,
            "generator_version": GENERATOR_VERSION,
            "metadata": json.dumps(metadata, ensure_ascii=False),
        },
    ).mappings().first()
    conn.commit()
    return _prompt_out(dict(row))


def create_session(
    conn: Connection,
    payload: WritingSessionCreate,
    auth: AuthContext | None,
    anonymous_id: UUID | None = None,
) -> WritingSessionPanelOut:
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
    prompt = get_prompt(conn, payload.prompt_id)
    targets = _prompt_targets(prompt)
    content_item_id = None
    if targets:
        content_item_id = str(targets[0].get("content_item_id") or "") or None
    if not content_item_id and prompt["source_segment_id"]:
        content_item_id = str(prompt["source_segment_id"])
    goal = payload.goal or prompt["goal"]
    interests = payload.interests or list(prompt["interests"] or [])
    if auth is None and anonymous_id is None:
        anonymous_id = uuid4()
    session_registry_id = content_item_uuid(
        conn, module="writing", kind="writing_content", source_id=content_item_id
    )
    context = {
        "goal": goal,
        "interests": interests,
        "prompt_title": prompt["title"],
        "genre": prompt["genre"],
        "difficulty": prompt["difficulty"],
    }
    session = conn.execute(
        text(
            """
            INSERT INTO writing.sessions
                (user_id, anonymous_id, client_session_id, prompt_id, content_item_id,
                 content_item_uuid, goal, interests, context)
            VALUES
                (:user_id, :anonymous_id, :client_session_id, :prompt_id, :content_item_id,
                 :content_item_uuid, :goal, :interests, CAST(:context AS jsonb))
            RETURNING id, user_id, anonymous_id, prompt_id, content_item_id, goal, interests,
                      status, started_at, last_active_at, ended_at, created_at, updated_at
            """
        ),
        {
            "user_id": auth.user_id if auth else None,
            "anonymous_id": anonymous_id,
            "client_session_id": payload.client_session_id,
            "prompt_id": payload.prompt_id,
            "content_item_id": content_item_id,
            "content_item_uuid": session_registry_id,
            "goal": goal,
            "interests": interests,
            "context": json.dumps(context, ensure_ascii=False),
        },
    ).mappings().first()
    session = dict(session)
    draft = conn.execute(
        text(
            """
            INSERT INTO writing.drafts (session_id, prompt_id)
            VALUES (:sid, :pid)
            RETURNING id, session_id, prompt_id, version, content, word_count, status,
                      metrics, created_at, updated_at
            """
        ),
        {"sid": session["id"], "pid": payload.prompt_id},
    ).mappings().first()
    _record_event(
        conn,
        session,
        "session_open",
        prompt_id=payload.prompt_id,
        draft_id=draft["id"],
        payload={"genre": prompt["genre"], "difficulty": prompt["difficulty"]},
    )
    conn.commit()
    return session_panel(conn, session)


def patch_session(
    conn: Connection, session_id: UUID, payload: WritingSessionPatch, owner: OwnerContext
) -> WritingSessionOut:
    require_session_owner(
        get_session(conn, session_id), owner, detail="writing session not found"
    )
    updates = []
    params: dict[str, Any] = {"sid": session_id}
    if payload.status is not None:
        updates.append("status = :status")
        params["status"] = payload.status
        if payload.status == "completed":
            updates.append("ended_at = now()")
        elif payload.status == "active":
            updates.append("ended_at = NULL")
    if payload.goal is not None:
        updates.append("goal = :goal")
        params["goal"] = payload.goal
    if payload.interests is not None:
        updates.append("interests = :interests")
        params["interests"] = payload.interests
    if updates:
        updates.append("last_active_at = now()")
        row = conn.execute(
            text(
                "UPDATE writing.sessions SET " + ", ".join(updates)
                + " WHERE id = :sid RETURNING id, prompt_id, content_item_id, goal, interests,"
                  " status, started_at, last_active_at, ended_at, created_at, updated_at"
            ),
            params,
        ).mappings().first()
        conn.commit()
        return _session_out(dict(row))
    return _session_out(get_session(conn, session_id))


def _usage_summary(
    conn: Connection,
    session_id: UUID,
    draft: dict,
    prompt: dict,
) -> UsageSummaryOut:
    rows = _rows(
        conn,
        USAGE_SELECT + " WHERE session_id = :sid ORDER BY created_at",
        {"sid": session_id},
    )
    by_module = {
        module: {"inserted": 0, "used": 0} for module in ("listening", "reading", "speaking")
    }
    used_items = 0
    for row in rows:
        bucket = by_module.setdefault(row["source_module"], {"inserted": 0, "used": 0})
        bucket["inserted"] += 1
        if row["used"]:
            used_items += 1
            bucket["used"] += 1
    content = str(draft.get("content") or "")
    targets = _prompt_targets(prompt)
    matched, _ = metrics.target_match(content, targets)
    matched_set = {str(item) for item in matched}
    target_progress = [
        TargetProgressOut(
            text=str(target["text"]),
            item_type=target.get("item_type"),
            source_module=target.get("source_module"),
            present=str(target["text"]) in matched_set,
        )
        for target in targets
    ]
    coverage = _json(draft.get("metrics"), {}).get("target_coverage")
    inserted = len(rows)
    return UsageSummaryOut(
        inserted_items=inserted,
        used_items=used_items,
        reuse_rate=round(used_items / inserted, 4) if inserted else None,
        target_coverage=coverage,
        by_module=by_module,
        targets=target_progress,
    )


def _trend(conn: Connection, session_id: UUID) -> list[TrendPointOut]:
    rows = _rows(
        conn,
        """
        SELECT a.id AS attempt_id, a.revision_id, a.metrics, a.target_coverage, a.created_at,
               r.version
        FROM writing.attempts a
        JOIN writing.revisions r ON r.id = a.revision_id
        WHERE a.session_id = :sid
        ORDER BY a.created_at
        """,
        {"sid": session_id},
    )
    points = []
    for row in rows:
        values = _json(row["metrics"], {})
        points.append(
            TrendPointOut(
                attempt_id=row["attempt_id"],
                revision_id=row["revision_id"],
                version=row["version"],
                created_at=row["created_at"],
                word_count=int(values.get("word_count") or 0),
                native_ratio=values.get("native_ratio"),
                ttr=values.get("ttr"),
                msttr=values.get("msttr"),
                avg_sentence_length=values.get("avg_sentence_length"),
                target_coverage=values.get("target_coverage"),
            )
        )
    return points


def session_panel(conn: Connection, session: dict) -> WritingSessionPanelOut:
    prompt = get_prompt(conn, session["prompt_id"])
    draft = get_draft(conn, session["id"])
    revisions = _rows(
        conn,
        REVISION_SELECT + " WHERE draft_id = :did ORDER BY version DESC",
        {"did": draft["id"]},
    )
    attempts = _rows(
        conn,
        ATTEMPT_SELECT + " WHERE session_id = :sid ORDER BY created_at DESC",
        {"sid": session["id"]},
    )
    feedback = _rows(
        conn,
        FEEDBACK_SELECT + " WHERE draft_id = :did ORDER BY created_at DESC",
        {"did": draft["id"]},
    )
    return WritingSessionPanelOut(
        session=_session_out(session),
        prompt=_prompt_out(prompt),
        draft=_draft_out(draft),
        latest_revision=_revision_out(revisions[0]) if revisions else None,
        revisions=[_revision_out(row) for row in revisions],
        attempts=[_attempt_out(row) for row in attempts],
        feedback=[_feedback_out(row) for row in feedback],
        usage=_usage_summary(conn, session["id"], draft, prompt),
        trend=_trend(conn, session["id"]),
    )


def save_draft(
    conn: Connection, session_id: UUID, payload: DraftSaveIn, owner: OwnerContext
) -> DraftSaveOut:
    session = get_session(conn, session_id)
    require_session_owner(session, owner, detail="writing session not found")
    draft = get_draft(conn, session_id)
    prompt = get_prompt(conn, draft["prompt_id"])
    targets = _prompt_targets(prompt)
    content = payload.content
    computed = metrics.compute_metrics(content, targets)
    latest = conn.execute(
        text(REVISION_SELECT + " WHERE draft_id = :did ORDER BY version DESC LIMIT 1"),
        {"did": draft["id"]},
    ).mappings().first()
    latest = dict(latest) if latest else None
    revision = None
    created_revision = False
    if not (latest is None and content == ""):
        if latest is None or latest["content"] != content:
            version = 1 if latest is None else int(latest["version"]) + 1
            diff = metrics.diff_content(latest["content"] if latest else "", content)
            revision = conn.execute(
                text(
                    """
                    INSERT INTO writing.revisions
                        (draft_id, version, content, word_count, diff, metrics, note)
                    VALUES
                        (:did, :version, :content, :word_count, CAST(:diff AS jsonb),
                         CAST(:metrics AS jsonb), :note)
                    RETURNING id, draft_id, version, content, word_count, diff, metrics,
                              note, created_at
                    """
                ),
                {
                    "did": draft["id"],
                    "version": version,
                    "content": content,
                    "word_count": computed["word_count"],
                    "diff": json.dumps(diff, ensure_ascii=False),
                    "metrics": json.dumps(computed, ensure_ascii=False),
                    "note": payload.note,
                },
            ).mappings().first()
            revision = dict(revision)
            created_revision = True
    version = revision["version"] if revision else int(draft["version"])
    draft = conn.execute(
        text(
            """
            UPDATE writing.drafts
            SET content = :content, word_count = :word_count, version = :version,
                metrics = CAST(:metrics AS jsonb), status = 'draft'
            WHERE id = :did
            RETURNING id, session_id, prompt_id, version, content, word_count, status,
                      metrics, created_at, updated_at
            """
        ),
        {
            "content": content,
            "word_count": computed["word_count"],
            "version": version,
            "metrics": json.dumps(computed, ensure_ascii=False),
            "did": draft["id"],
        },
    ).mappings().first()
    draft = dict(draft)
    _touch_session(conn, session_id)
    _record_event(
        conn,
        session,
        "revision_save" if created_revision else "draft_save",
        payload.client_event_id,
        draft_id=draft["id"],
        metric_version=metrics.METRIC_VERSION,
        payload={
            "version": version,
            "word_count": computed["word_count"],
            "created_revision": created_revision,
        },
    )
    conn.commit()
    return DraftSaveOut(
        draft=_draft_out(draft),
        revision=_revision_out(revision) if revision else None,
        metrics=computed,
        usage=_usage_summary(conn, session_id, draft, prompt),
    )


def evaluate(
    conn: Connection, session_id: UUID, payload: EvaluateIn, owner: OwnerContext
) -> EvaluateOut:
    session = get_session(conn, session_id)
    require_session_owner(session, owner, detail="writing session not found")
    draft = get_draft(conn, session_id)
    prompt = get_prompt(conn, draft["prompt_id"])
    if payload.revision_id:
        revision = _one(
            conn,
            REVISION_SELECT + " WHERE id = :rid AND draft_id = :did",
            {"rid": payload.revision_id, "did": draft["id"]},
            "writing revision",
        )
    else:
        row = conn.execute(
            text(REVISION_SELECT + " WHERE draft_id = :did ORDER BY version DESC LIMIT 1"),
            {"did": draft["id"]},
        ).mappings().first()
        if row is None:
            raise HTTPException(status_code=422, detail="draft is empty")
        revision = dict(row)
    if not str(revision["content"]).strip():
        raise HTTPException(status_code=422, detail="draft is empty")
    existing = conn.execute(
        text(
            ATTEMPT_SELECT + " WHERE draft_id = :did AND revision_id = :rid"
        ),
        {"did": draft["id"], "rid": revision["id"]},
    ).mappings().first()
    if existing:
        attempt = _attempt_out(dict(existing))
        feedback = [
            _feedback_out(row)
            for row in _rows(
                conn,
                FEEDBACK_SELECT + " WHERE attempt_id = :aid ORDER BY created_at",
                {"aid": attempt.id},
            )
        ]
        return EvaluateOut(
            attempt=attempt,
            feedback=feedback,
            usage=_usage_summary(conn, session_id, draft, prompt),
            metrics=attempt.metrics,
        )
    targets = _prompt_targets(prompt)
    computed = metrics.compute_metrics(str(revision["content"]), targets)
    coverage = computed.get("target_coverage")
    attempt = conn.execute(
        text(
            """
            INSERT INTO writing.attempts
                (session_id, prompt_id, draft_id, revision_id, metric_version, metrics,
                 target_coverage)
            VALUES
                (:sid, :pid, :did, :rid, :metric_version, CAST(:metrics AS jsonb),
                 :target_coverage)
            RETURNING id, session_id, prompt_id, draft_id, revision_id, metric_version,
                      metrics, target_coverage, created_at
            """
        ),
        {
            "sid": session_id,
            "pid": draft["prompt_id"],
            "did": draft["id"],
            "rid": revision["id"],
            "metric_version": metrics.METRIC_VERSION,
            "metrics": json.dumps(computed, ensure_ascii=False),
            "target_coverage": coverage,
        },
    ).mappings().first()
    attempt = dict(attempt)
    feedback_rows = []
    for suggestion in metrics.build_feedback(str(revision["content"]), computed, targets):
        row = conn.execute(
            text(
                """
                INSERT INTO writing.feedback
                    (attempt_id, draft_id, code, severity, message, suggestion, evidence, metric)
                VALUES
                    (:aid, :did, :code, :severity, :message, :suggestion,
                     CAST(:evidence AS jsonb), :metric)
                ON CONFLICT (attempt_id, code) DO NOTHING
                RETURNING id, attempt_id, draft_id, code, severity, message, suggestion,
                          evidence, metric, status, created_at, responded_at
                """
            ),
            {
                "aid": attempt["id"],
                "did": draft["id"],
                "code": suggestion["code"],
                "severity": suggestion["severity"],
                "message": suggestion["message"],
                "suggestion": suggestion["suggestion"],
                "evidence": json.dumps(suggestion.get("evidence") or {}, ensure_ascii=False),
                "metric": suggestion.get("metric"),
            },
        ).mappings().first()
        if row:
            feedback_rows.append(dict(row))
    normalized_content = f" {metrics.normalize_text(str(revision['content']))} "
    conn.execute(
        text(
            """
            UPDATE writing.item_usage
            SET attempt_id = :aid,
                used = (position(' ' || normalized || ' ' IN :content) > 0),
                updated_at = now()
            WHERE draft_id = :did
            """
        ),
        {"aid": attempt["id"], "content": normalized_content, "did": draft["id"]},
    )
    _touch_session(conn, session_id)
    _record_event(
        conn,
        session,
        "evaluate",
        payload.client_event_id,
        draft_id=draft["id"],
        metric_version=metrics.METRIC_VERSION,
        payload={
            "attempt_id": str(attempt["id"]),
            "revision_id": str(revision["id"]),
            "target_coverage": coverage,
            "word_count": computed["word_count"],
        },
    )
    conn.commit()
    return EvaluateOut(
        attempt=_attempt_out(attempt),
        feedback=[_feedback_out(row) for row in feedback_rows],
        usage=_usage_summary(conn, session_id, draft, prompt),
        metrics=computed,
    )


def _item_used(normalized: str, content: str) -> bool:
    if not normalized:
        return False
    return f" {normalized} " in f" {metrics.normalize_text(content)} "


def record_item_usage(
    conn: Connection, session_id: UUID, payload: ItemUsageIn, owner: OwnerContext
) -> ItemUsageRecordOut:
    session = get_session(conn, session_id)
    require_session_owner(session, owner, detail="writing session not found")
    draft = get_draft(conn, session_id)
    prompt = get_prompt(conn, draft["prompt_id"])
    normalized = metrics.normalize_text(payload.normalized or payload.text)
    if not normalized:
        raise HTTPException(status_code=422, detail="item text has no matchable characters")
    used = _item_used(normalized, draft["content"])
    item_registry_id = content_item_uuid(
        conn,
        module=payload.source_module,
        kind="writing_item",
        source_id=payload.content_item_id,
    )
    row = conn.execute(
        text(
            """
            INSERT INTO writing.item_usage
                (session_id, draft_id, source_module, content_item_id, content_item_uuid,
                 anchor_id, item_type, text, normalized, used, metadata)
            VALUES
                (:sid, :did, :source_module, :content_item_id, :content_item_uuid,
                 :anchor_id, :item_type, :text, :normalized, :used, CAST(:metadata AS jsonb))
            ON CONFLICT (draft_id, source_module, content_item_id, anchor_id, normalized)
            DO UPDATE SET
                count = writing.item_usage.count + 1,
                content_item_uuid = EXCLUDED.content_item_uuid,
                used = EXCLUDED.used,
                text = EXCLUDED.text,
                metadata = EXCLUDED.metadata,
                updated_at = now()
            RETURNING id, source_module, content_item_id, anchor_id, item_type, text,
                      normalized, used, count, attempt_id, created_at
            """
        ),
        {
            "sid": session_id,
            "did": draft["id"],
            "source_module": payload.source_module,
            "content_item_id": payload.content_item_id,
            "content_item_uuid": item_registry_id,
            "anchor_id": payload.anchor_id,
            "item_type": payload.item_type,
            "text": payload.text,
            "normalized": normalized,
            "used": used,
            "metadata": json.dumps(payload.metadata, ensure_ascii=False),
        },
    ).mappings().first()
    row = dict(row)
    _touch_session(conn, session_id)
    _record_event(
        conn,
        session,
        "item_insert",
        payload.client_event_id,
        content_item_id=payload.content_item_id,
        annotation_id=payload.anchor_id,
        draft_id=draft["id"],
        payload={
            "item_type": payload.item_type,
            "text": payload.text,
            "normalized": normalized,
            "count": row["count"],
            "source_module": payload.source_module,
        },
    )
    conn.commit()
    return ItemUsageRecordOut(
        item=_usage_out(row),
        summary=_usage_summary(conn, session_id, draft, prompt),
    )


def list_item_usage(conn: Connection, session_id: UUID, owner: OwnerContext) -> UsageListOut:
    require_session_owner(
        get_session(conn, session_id), owner, detail="writing session not found"
    )
    draft = get_draft(conn, session_id)
    prompt = get_prompt(conn, draft["prompt_id"])
    rows = _rows(
        conn,
        USAGE_SELECT + " WHERE session_id = :sid ORDER BY created_at",
        {"sid": session_id},
    )
    return UsageListOut(
        summary=_usage_summary(conn, session_id, draft, prompt),
        items=[_usage_out(row) for row in rows],
    )


def patch_feedback(
    conn: Connection, feedback_id: UUID, payload: FeedbackPatchIn, owner: OwnerContext
) -> FeedbackOut:
    row = conn.execute(
        text(
            FEEDBACK_SELECT + " WHERE id = :fid"
        ),
        {"fid": feedback_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="writing feedback not found")
    feedback = dict(row)
    attempt = _one(
        conn,
        ATTEMPT_SELECT + " WHERE id = :aid",
        {"aid": feedback["attempt_id"]},
        "writing attempt",
    )
    session = get_session(conn, attempt["session_id"])
    require_session_owner(session, owner, detail="writing feedback not found")
    status = "accepted" if payload.action == "accept" else "dismissed"
    updated = conn.execute(
        text(
            """
            UPDATE writing.feedback
            SET status = :status, responded_at = now(), updated_at = now()
            WHERE id = :fid
            RETURNING id, attempt_id, draft_id, code, severity, message, suggestion,
                      evidence, metric, status, created_at, responded_at
            """
        ),
        {"status": status, "fid": feedback_id},
    ).mappings().first()
    _record_event(
        conn,
        session,
        "feedback_action",
        payload.client_event_id,
        draft_id=feedback["draft_id"],
        payload={"feedback_id": str(feedback_id), "action": payload.action, "code": feedback["code"]},
    )
    conn.commit()
    return _feedback_out(dict(updated))


def ingest_events(
    conn: Connection, session_id: UUID, payload: WritingEventBatchIn, owner: OwnerContext
) -> WritingEventBatchOut:
    session = get_session(conn, session_id)
    require_session_owner(session, owner, detail="writing session not found")
    accepted = 0
    duplicates = 0
    event_ids: list[UUID] = []
    for event in payload.events:
        resolved_content_id = event.content_item_id or session["content_item_id"]
        event_registry_id = content_item_uuid(
            conn, module="writing", kind="writing_content", source_id=resolved_content_id
        )
        row = conn.execute(
            text(
                """
                INSERT INTO writing.events
                    (session_id, anonymous_id, client_event_id, event_type, module_id,
                     content_item_id, content_item_uuid, annotation_id, prompt_id, draft_id,
                     metric_version, payload)
                VALUES
                    (:sid, :anon, :client_id, :event_type, 'writing', :content_id,
                     :content_item_uuid, :annotation_id, :prompt_id, :draft_id,
                     :metric_version, CAST(:payload AS jsonb))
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
                "prompt_id": event.prompt_id or session["prompt_id"],
                "draft_id": event.draft_id,
                "metric_version": event.metric_version,
                "payload": json.dumps(event.payload, ensure_ascii=False),
            },
        ).first()
        if row is None:
            duplicates += 1
            continue
        accepted += 1
        event_ids.append(row[0])
    record_ingest(conn, "writing", accepted, duplicates)
    conn.commit()
    return WritingEventBatchOut(accepted=accepted, duplicates=duplicates, event_ids=event_ids)
