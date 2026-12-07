"""Reading domain SQL: documents, three annotation layers, corrections, events."""

from __future__ import annotations

import json
import os
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ...auth import AuthContext
from ...platform.content_registry import content_item_uuid
from ...research import service as research_service
from ..common import media_url
from .schemas import (
    ComparisonOut,
    ComparisonSentenceOut,
    CorrectionIn,
    CorrectionOut,
    DocumentDetailOut,
    DocumentSummaryOut,
    LayerInfoOut,
    ParaphraseOut,
    PassageOut,
    ReadingEventBatchIn,
    ReadingEventBatchOut,
    ReadingFoldGroup,
    ReadingLayer,
    ReadingMedia,
    ReadingRender,
)

READING_LAYER_IDS = ("tone", "stress", "pause", "filler", "repair", "linking", "syntax")
READING_LAYER_LABELS = {
    "tone": "语调",
    "stress": "重音",
    "pause": "停顿",
    "filler": "填充词",
    "repair": "修正",
    "linking": "连读弱读",
    "syntax": "句法层级",
}
READING_LAYER_DEFAULTS = {
    "tone": False,
    "stress": True,
    "pause": False,
    "filler": True,
    "repair": True,
    "linking": True,
    "syntax": True,
}
MODE_BY_LAYER = {"faithful": "faithful", "clean": "clean", "written": "rewritten"}
SENTENCE_TEXT_COLUMNS = {
    "faithful": "faithful_text",
    "clean": "clean_text",
    "written": "written_text",
}

SUMMARY_SELECT = """
    SELECT d.id, d.segment_id, d.passage_id, d.transcript_id, d.title, d.language,
           d.level, d.status, d.source_kind, d.source_url, d.license_status,
           d.license_note, d.generation_version, d.created_at, d.updated_at,
           (SELECT count(*) FROM reading.sentences s
             WHERE s.document_id = d.id) AS sentence_count,
           (SELECT count(*) FROM reading.tokens t
             WHERE t.document_id = d.id AND t.layer = 'faithful') AS token_count,
           (SELECT count(*) FROM reading.fold_groups g
             WHERE g.document_id = d.id) AS fold_group_count,
           (SELECT count(*) FROM reading.paraphrase_units p
             WHERE p.document_id = d.id) AS paraphrase_count
    FROM reading.documents d
"""


def _one(conn: Connection, sql: str, params: dict[str, Any], label: str) -> dict:
    row = conn.execute(text(sql), params).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return dict(row)


def _rows(conn: Connection, sql: str, params: dict[str, Any] | None = None) -> list[dict]:
    return [dict(row) for row in conn.execute(text(sql), params or {}).mappings()]


def list_passages(conn: Connection, limit: int = 20) -> list[PassageOut]:
    rows = conn.execute(
        text(
            """
            SELECT id, segment_id, title, body, language, level, source, created_at
            FROM reading.passages
            WHERE status = 'published'
            ORDER BY created_at DESC
            LIMIT :limit
            """
        ),
        {"limit": limit},
    )
    return [PassageOut(**dict(row._mapping)) for row in rows]


def list_documents(
    conn: Connection, limit: int = 20, language: str | None = None
) -> list[DocumentSummaryOut]:
    clauses = ["d.status = 'published'"]
    params: dict[str, Any] = {"limit": limit}
    if language:
        clauses.append(
            """
            EXISTS (
                SELECT 1 FROM language.content_tags t
                WHERE t.content_type = 'reading_document'
                  AND t.content_id = d.id::text AND t.language = :language
            )
            """
        )
        params["language"] = language
    rows = _rows(
        conn,
        SUMMARY_SELECT
        + " WHERE "
        + " AND ".join(clauses)
        + """
        ORDER BY d.created_at DESC
        LIMIT :limit
        """,
        params,
    )
    return [DocumentSummaryOut(**row) for row in rows]


def _document_summary(conn: Connection, document_id: UUID) -> dict:
    return _one(
        conn,
        SUMMARY_SELECT + " WHERE d.id = :id",
        {"id": document_id},
        "reading document",
    )


def _media(conn: Connection, segment_id: UUID, summary: dict) -> ReadingMedia:
    material = _one(
        conn,
        """
        SELECT m.duration_seconds, m.license_status, m.license_note, m.retention_policy
        FROM core.materials m WHERE m.id = :sid
        """,
        {"sid": segment_id},
        "segment",
    )
    audio = _rows(
        conn,
        """
        SELECT object_key, uri
        FROM core.media_assets
        WHERE segment_id = :sid AND asset_type = 'audio'
        ORDER BY bytes DESC
        LIMIT 1
        """,
        {"sid": segment_id},
    )
    prefix = os.environ.get(
        "READING_MEDIA_PREFIX", os.environ.get("LISTENING_MEDIA_PREFIX", "/media/demo/seg01")
    )
    demo_video = os.environ.get("LISTENING_DEMO_VIDEO", "1").lower() not in {"0", "false", "no"}
    video_url = f"{prefix}/proto_media.mp4" if demo_video else None
    return ReadingMedia(
        kind="video" if video_url else "audio",
        video_url=video_url,
        audio_url=media_url(audio[0]["uri"], audio[0]["object_key"], prefix) if audio else None,
        poster_url=f"{prefix}/poster.jpg",
        duration_seconds=float(material["duration_seconds"]),
        license_status=summary["license_status"] or material["license_status"],
        license_note=summary["license_note"] or material["license_note"],
        retention_policy=material["retention_policy"],
        demo_video=demo_video,
        non_commercial_demo=summary["source_kind"] == "bilibili_demo",
    )


def get_document(conn: Connection, document_id: UUID) -> DocumentDetailOut:
    summary = _document_summary(conn, document_id)
    layers = _rows(
        conn,
        """
        SELECT layer, status, source, generator_version, stats
        FROM reading.layers
        WHERE document_id = :id
        ORDER BY array_position(ARRAY['faithful','clean','written'], layer)
        """,
        {"id": document_id},
    )
    corrections = conn.execute(
        text(
            """
            SELECT count(*) FROM reading.corrections
            WHERE document_id = :id AND status = 'applied'
            """
        ),
        {"id": document_id},
    ).scalar_one()
    metadata = conn.execute(
        text("SELECT metadata FROM reading.documents WHERE id = :id"),
        {"id": document_id},
    ).scalar_one()
    return DocumentDetailOut(
        **summary,
        layers=[LayerInfoOut(**row) for row in layers],
        media=_media(conn, summary["segment_id"], summary),
        corrections_applied=int(corrections),
        metadata=metadata or {},
    )


def _corrections(conn: Connection, document_id: UUID) -> list[dict]:
    return _rows(
        conn,
        """
        SELECT id, document_id, layer, target_type, target_id, field,
               old_value, new_value, status, note, corrected_by, created_at
        FROM reading.corrections
        WHERE document_id = :id AND status = 'applied'
        ORDER BY created_at, id
        """,
        {"id": document_id},
    )


def _correction_for(
    corrections: list[dict],
    layer: str,
    target_type: str,
    target_id: str,
    field: str,
) -> dict | None:
    found = None
    for row in corrections:
        if (
            row["target_type"] == target_type
            and str(row["target_id"]) == target_id
            and row["field"] == field
            and row["layer"] in (layer, "all")
        ):
            found = row
    return found


def _correction_any(
    corrections: list[dict],
    target_type: str,
    target_id: str,
    field: str,
) -> dict | None:
    found = None
    for row in corrections:
        if (
            row["target_type"] == target_type
            and str(row["target_id"]) == target_id
            and row["field"] == field
        ):
            found = row
    return found


def _fold_group_rows(conn: Connection, document_id: UUID) -> list[dict]:
    return _rows(
        conn,
        """
        SELECT g.id, g.sentence_id, g.parent_group_id, g.kind, g.label, g.level,
               g.start_ms, g.end_ms, g.anchor_token_id, g.leader_token_id,
               g.default_collapsed, g.expand_mode, g.expanded_text, g.metadata,
               s.ordinal AS sentence_ordinal
        FROM reading.fold_groups g
        JOIN reading.sentences s ON s.id = g.sentence_id
        WHERE g.document_id = :id
        ORDER BY g.start_ms, g.kind, g.id
        """,
        {"id": document_id},
    )


def _fold_group_members(conn: Connection, group_ids: list[UUID]) -> dict[str, list[str]]:
    if not group_ids:
        return {}
    rows = _rows(
        conn,
        """
        SELECT group_id, token_id
        FROM reading.fold_group_members
        WHERE group_id = ANY(:ids)
        ORDER BY group_id, ordinal
        """,
        {"ids": group_ids},
    )
    members: dict[str, list[str]] = {}
    for row in rows:
        members.setdefault(str(row["group_id"]), []).append(str(row["token_id"]))
    return members


def _fold_groups(conn: Connection, document_id: UUID) -> list[dict]:
    groups = _fold_group_rows(conn, document_id)
    members = _fold_group_members(conn, [row["id"] for row in groups])
    for row in groups:
        row["member_token_ids"] = members.get(str(row["id"]), [])
        row["key"] = (row.get("metadata") or {}).get("key")
    return groups


def list_fold_groups(conn: Connection, document_id: UUID) -> list[ReadingFoldGroup]:
    _document_summary(conn, document_id)
    out = []
    for row in _fold_groups(conn, document_id):
        out.append(
            ReadingFoldGroup(
                id=str(row["id"]),
                kind=row["kind"],
                label=row["label"],
                default_collapsed=row["default_collapsed"],
                member_token_ids=row["member_token_ids"],
                leader_token_id=str(row["leader_token_id"]) if row["leader_token_id"] else None,
                expanded_text=row["expanded_text"],
                parent_group_id=str(row["parent_group_id"]) if row["parent_group_id"] else None,
                level=row["level"],
                sentence_id=str(row["sentence_id"]),
                sentence_ordinal=row["sentence_ordinal"],
                start_ms=row["start_ms"],
                end_ms=row["end_ms"],
                expand_mode=row["expand_mode"],
            )
        )
    return out


def _token_rows(conn: Connection, document_id: UUID) -> list[dict]:
    return _rows(
        conn,
        """
        SELECT f.id, f.sentence_id, f.ordinal, f.text AS faithful_text,
               f.start_ms, f.end_ms, f.alignment_unit_id, f.flags, f.tone,
               f.stress, f.linking, f.syntax_depth, f.pause_after_ms,
               f.is_fold_leader, f.metadata,
               c.text AS clean_text, c.omitted AS clean_omitted,
               w.text AS written_text, w.omitted AS written_omitted,
               s.ordinal AS sentence_ordinal, s.speaker
        FROM reading.tokens f
        JOIN reading.tokens c
          ON c.document_id = f.document_id AND c.layer = 'clean' AND c.ordinal = f.ordinal
        JOIN reading.tokens w
          ON w.document_id = f.document_id AND w.layer = 'written' AND w.ordinal = f.ordinal
        JOIN reading.sentences s ON s.id = f.sentence_id
        WHERE f.document_id = :id AND f.layer = 'faithful'
        ORDER BY f.ordinal
        """,
        {"id": document_id},
    )


def get_render(conn: Connection, document_id: UUID, layer: ReadingLayer) -> ReadingRender:
    summary = _document_summary(conn, document_id)
    rows = _token_rows(conn, document_id)
    if not rows:
        raise HTTPException(status_code=404, detail="reading layer not found")
    groups = _fold_groups(conn, document_id)
    corrections = _corrections(conn, document_id)
    key_to_group = {row["key"]: str(row["id"]) for row in groups if row["key"]}

    tokens = []
    visible = 0
    by_group: dict[str, ReadingFoldGroup] = {}
    for row in groups:
        group = ReadingFoldGroup(
            id=str(row["id"]),
            kind=row["kind"],
            label=row["label"],
            default_collapsed=row["default_collapsed"],
            member_token_ids=row["member_token_ids"],
            leader_token_id=str(row["leader_token_id"]) if row["leader_token_id"] else None,
            expanded_text=row["expanded_text"],
            parent_group_id=str(row["parent_group_id"]) if row["parent_group_id"] else None,
            level=row["level"],
            sentence_id=str(row["sentence_id"]),
            sentence_ordinal=row["sentence_ordinal"],
            start_ms=row["start_ms"],
            end_ms=row["end_ms"],
            expand_mode=row["expand_mode"],
        )
        correction = _correction_any(corrections, "fold_group", str(row["id"]), "label")
        if correction is not None:
            group.label = correction["new_value"]
        correction = _correction_any(corrections, "fold_group", str(row["id"]), "expanded_text")
        if correction is not None:
            group.expanded_text = correction["new_value"]
        by_group[str(row["id"])] = group

    for row in rows:
        primary = (row["metadata"] or {}).get("fold_groups") or []
        fold_group_id = key_to_group.get(primary[0]) if primary else None
        faithful_text = row["faithful_text"]
        clean_text = None if row["clean_omitted"] else row["clean_text"]
        written_text = None if row["written_omitted"] else row["written_text"]
        omitted = (
            row["clean_omitted"]
            if layer == "clean"
            else row["written_omitted"]
            if layer == "written"
            else False
        )
        token_id = str(row["id"])
        correction = _correction_for(corrections, "faithful", "token", token_id, "text")
        if correction is not None:
            faithful_text = correction["new_value"]
        correction = _correction_for(corrections, "clean", "token", token_id, "text")
        if correction is not None:
            clean_text = correction["new_value"] or None
        correction = _correction_for(corrections, "written", "token", token_id, "text")
        if correction is not None:
            written_text = correction["new_value"] or None
        if not omitted:
            visible += 1
        tokens.append(
            {
                "id": token_id,
                "ordinal": row["ordinal"],
                "sentence_id": str(row["sentence_id"]),
                "speaker": row["speaker"],
                "text": faithful_text,
                "clean_text": clean_text,
                "written_text": written_text,
                "start_ms": row["start_ms"],
                "end_ms": row["end_ms"],
                "anchor": {
                    "segment_id": str(summary["segment_id"]),
                    "alignment_unit_id": str(row["alignment_unit_id"]),
                    "start_ms": row["start_ms"],
                    "end_ms": row["end_ms"],
                },
                "tone": row["tone"],
                "stress": row["stress"],
                "pause_after_ms": row["pause_after_ms"],
                "flags": row["flags"] or [],
                "linking": row["linking"],
                "syntax_depth": row["syntax_depth"],
                "fold_group_id": fold_group_id,
                "is_fold_leader": row["is_fold_leader"],
                "omitted": omitted,
            }
        )

    layers = _rows(
        conn,
        "SELECT layer, stats FROM reading.layers WHERE document_id = :id",
        {"id": document_id},
    )
    stats = {"tokens": len(tokens), "visible_tokens": visible, "sentences": 0, "fold_groups": len(groups)}
    for item in layers:
        item_stats = item["stats"] or {}
        stats["sentences"] = max(stats["sentences"], int(item_stats.get("sentences", 0)))
        if item["layer"] == "written":
            stats["paraphrases"] = int(item_stats.get("paraphrases", 0))
    stats.setdefault("paraphrases", 0)

    return ReadingRender(
        document_id=str(document_id),
        source_module="reading",
        source_id=summary["segment_id"],
        language_tag=summary["language"],
        script="Latn",
        direction="ltr",
        mode=MODE_BY_LAYER[layer],
        layers=[
            {
                "id": layer_id,
                "label": READING_LAYER_LABELS[layer_id],
                "enabled": READING_LAYER_DEFAULTS[layer_id],
            }
            for layer_id in READING_LAYER_IDS
        ],
        tokens=tokens,
        fold_groups=list(by_group.values()),
        stats=stats,
        layer=layer,
        generation_version=summary["generation_version"],
        corrections_applied=len(corrections),
    )


def list_paraphrases(conn: Connection, document_id: UUID) -> list[ParaphraseOut]:
    _document_summary(conn, document_id)
    rows = _rows(
        conn,
        """
        SELECT p.id, p.scope, p.sentence_id, p.start_token_id, p.end_token_id,
               p.source_text, p.replacement_text, p.rationale, p.register, p.source,
               p.confidence, p.status, p.version, p.metadata
        FROM reading.paraphrase_units p
        JOIN reading.sentences s ON s.id = p.sentence_id
        WHERE p.document_id = :id
        ORDER BY s.ordinal, p.scope, p.start_token_id
        """,
        {"id": document_id},
    )
    corrections = _corrections(conn, document_id)
    out = []
    for row in rows:
        replacement = row["replacement_text"]
        correction = _correction_for(
            corrections, "written", "paraphrase", str(row["id"]), "replacement_text"
        )
        if correction is not None:
            replacement = correction["new_value"]
        out.append(
            ParaphraseOut(
                id=row["id"],
                scope=row["scope"],
                sentence_id=row["sentence_id"],
                start_token_id=row["start_token_id"],
                end_token_id=row["end_token_id"],
                source_text=row["source_text"],
                replacement_text=replacement,
                rationale=row["rationale"],
                register=row["register"],
                source=row["source"],
                confidence=float(row["confidence"]),
                status=row["status"],
                version=row["version"],
                applied=bool((row["metadata"] or {}).get("applied")),
            )
        )
    return out


def get_comparison(conn: Connection, document_id: UUID) -> ComparisonOut:
    summary = _document_summary(conn, document_id)
    sentences = _rows(
        conn,
        """
        SELECT id, ordinal, speaker, start_ms, end_ms,
               faithful_text, clean_text, written_text
        FROM reading.sentences
        WHERE document_id = :id
        ORDER BY ordinal
        """,
        {"id": document_id},
    )
    paraphrases = list_paraphrases(conn, document_id)
    corrections = _corrections(conn, document_id)
    by_sentence: dict[str, list[ParaphraseOut]] = {}
    for item in paraphrases:
        by_sentence.setdefault(str(item.sentence_id), []).append(item)

    out = []
    for row in sentences:
        texts = {
            "faithful_text": row["faithful_text"],
            "clean_text": row["clean_text"],
            "written_text": row["written_text"],
        }
        for layer, column in SENTENCE_TEXT_COLUMNS.items():
            correction = _correction_for(corrections, layer, "sentence", str(row["id"]), "text")
            if correction is not None:
                texts[column] = correction["new_value"]
        out.append(
            ComparisonSentenceOut(
                ordinal=row["ordinal"],
                sentence_id=row["id"],
                speaker=row["speaker"],
                start_ms=row["start_ms"],
                end_ms=row["end_ms"],
                faithful_text=texts["faithful_text"],
                clean_text=texts["clean_text"],
                written_text=texts["written_text"],
                paraphrases=by_sentence.get(str(row["id"]), []),
            )
        )

    stats = {"sentences": len(out), "paraphrases": len(paraphrases)}
    token_counts = conn.execute(
        text(
            """
            SELECT layer, count(*) FILTER (WHERE NOT omitted) AS visible
            FROM reading.tokens
            WHERE document_id = :id
            GROUP BY layer
            """
        ),
        {"id": document_id},
    ).mappings()
    for row in token_counts:
        stats[f"{row['layer']}_tokens"] = int(row["visible"])
    stats["faithful_tokens"] = int(stats.get("faithful_tokens", 0))
    return ComparisonOut(
        document_id=document_id,
        generation_version=summary["generation_version"],
        sentences=out,
        stats=stats,
        corrections_applied=len(corrections),
    )


def _current_value(conn: Connection, document_id: UUID, payload: CorrectionIn) -> str | None:
    if payload.target_type == "token":
        base = _one(
            conn,
            """
            SELECT id, source_token_id FROM reading.tokens
            WHERE document_id = :did AND id = :tid
            """,
            {"did": document_id, "tid": payload.target_id},
            "token",
        )
        canonical = base["source_token_id"] or base["id"]
        layer = payload.layer if payload.layer != "all" else "faithful"
        row = _rows(
            conn,
            """
            SELECT text FROM reading.tokens
            WHERE document_id = :did AND layer = :layer
              AND (id = :cid OR source_token_id = :cid)
            """,
            {"did": document_id, "layer": layer, "cid": canonical},
        )
        return row[0]["text"] if row else None
    if payload.target_type == "sentence":
        column = SENTENCE_TEXT_COLUMNS[payload.layer if payload.layer != "all" else "faithful"]
        row = _rows(
            conn,
            f"SELECT {column} AS value FROM reading.sentences WHERE document_id = :did AND id = :tid",
            {"did": document_id, "tid": payload.target_id},
        )
        return row[0]["value"] if row else None
    if payload.target_type == "fold_group":
        row = _rows(
            conn,
            """
            SELECT label, expanded_text FROM reading.fold_groups
            WHERE document_id = :did AND id = :tid
            """,
            {"did": document_id, "tid": payload.target_id},
        )
        if not row:
            return None
        return row[0]["expanded_text"] if payload.field == "expanded_text" else row[0]["label"]
    row = _rows(
        conn,
        """
        SELECT replacement_text FROM reading.paraphrase_units
        WHERE document_id = :did AND id = :tid
        """,
        {"did": document_id, "tid": payload.target_id},
    )
    return row[0]["replacement_text"] if row else None


def _validate_correction_target(conn: Connection, document_id: UUID, payload: CorrectionIn) -> None:
    if payload.target_type == "token":
        if payload.field != "text":
            raise HTTPException(status_code=422, detail="token corrections only support field=text")
        exists = conn.execute(
            text("SELECT 1 FROM reading.tokens WHERE document_id = :did AND id = :tid"),
            {"did": document_id, "tid": payload.target_id},
        ).first()
        label = "token"
    elif payload.target_type == "sentence":
        if payload.field != "text":
            raise HTTPException(status_code=422, detail="sentence corrections only support field=text")
        exists = conn.execute(
            text("SELECT 1 FROM reading.sentences WHERE document_id = :did AND id = :tid"),
            {"did": document_id, "tid": payload.target_id},
        ).first()
        label = "sentence"
    elif payload.target_type == "fold_group":
        if payload.field not in {"label", "expanded_text"}:
            raise HTTPException(status_code=422, detail="fold_group corrections support label or expanded_text")
        exists = conn.execute(
            text("SELECT 1 FROM reading.fold_groups WHERE document_id = :did AND id = :tid"),
            {"did": document_id, "tid": payload.target_id},
        ).first()
        label = "fold_group"
    else:
        if payload.field != "replacement_text":
            raise HTTPException(
                status_code=422, detail="paraphrase corrections support replacement_text"
            )
        exists = conn.execute(
            text("SELECT 1 FROM reading.paraphrase_units WHERE document_id = :did AND id = :tid"),
            {"did": document_id, "tid": payload.target_id},
        ).first()
        label = "paraphrase"
    if exists is None:
        raise HTTPException(status_code=404, detail=f"{label} not found in document")


def apply_correction(
    conn: Connection, document_id: UUID, payload: CorrectionIn, auth: AuthContext
) -> CorrectionOut:
    _document_summary(conn, document_id)
    _validate_correction_target(conn, document_id, payload)
    old_value = payload.old_value
    if old_value is None:
        old_value = _current_value(conn, document_id, payload)
    row = _one(
        conn,
        """
        INSERT INTO reading.corrections
            (document_id, layer, target_type, target_id, field, old_value,
             new_value, status, note, corrected_by)
        VALUES
            (:document_id, :layer, :target_type, :target_id, :field, :old_value,
             :new_value, 'applied', :note, :corrected_by)
        RETURNING id, document_id, layer, target_type, target_id, field,
                  old_value, new_value, status, note, corrected_by, created_at
        """,
        {
            "document_id": document_id,
            "layer": payload.layer,
            "target_type": payload.target_type,
            "target_id": payload.target_id,
            "field": payload.field,
            "old_value": old_value,
            "new_value": payload.new_value,
            "note": payload.note,
            "corrected_by": auth.user_id,
        },
        "document",
    )
    conn.commit()
    return CorrectionOut(**row)


def _validate_event_refs(conn: Connection, document_id: UUID, payload: ReadingEventBatchIn) -> None:
    fold_ids = {event.fold_group_id for event in payload.events if event.fold_group_id}
    if fold_ids:
        known = {
            row["id"]
            for row in _rows(
                conn,
                "SELECT id FROM reading.fold_groups WHERE document_id = :did AND id = ANY(:ids)",
                {"did": document_id, "ids": list(fold_ids)},
            )
        }
        if fold_ids - known:
            raise HTTPException(status_code=422, detail="event references a fold group outside this document")
    sentence_ids = {event.sentence_id for event in payload.events if event.sentence_id}
    if sentence_ids:
        known = {
            row["id"]
            for row in _rows(
                conn,
                "SELECT id FROM reading.sentences WHERE document_id = :did AND id = ANY(:ids)",
                {"did": document_id, "ids": list(sentence_ids)},
            )
        }
        if sentence_ids - known:
            raise HTTPException(status_code=422, detail="event references a sentence outside this document")
    token_ids = {event.token_id for event in payload.events if event.token_id}
    if token_ids:
        known = {
            row["id"]
            for row in _rows(
                conn,
                "SELECT id FROM reading.tokens WHERE document_id = :did AND id = ANY(:ids)",
                {"did": document_id, "ids": list(token_ids)},
            )
        }
        if token_ids - known:
            raise HTTPException(status_code=422, detail="event references a token outside this document")


def ingest_events(
    conn: Connection,
    document_id: UUID,
    payload: ReadingEventBatchIn,
    auth: AuthContext | None,
) -> ReadingEventBatchOut:
    _document_summary(conn, document_id)
    _validate_event_refs(conn, document_id, payload)
    if auth is None and payload.anonymous_id is None:
        raise HTTPException(status_code=422, detail="anonymous_id is required when not signed in")
    subject = research_service.resolve_subject(conn, auth, payload.anonymous_id, create=True)
    research_id = subject["research_id"] if subject else None
    anonymous_id = payload.anonymous_id or (subject["anonymous_id"] if subject else None)

    accepted = 0
    duplicates = 0
    seqs: list[int] = []
    for event in payload.events:
        resolved_content_id = event.content_item_id or str(document_id)
        event_registry_id = content_item_uuid(
            conn, module="reading", kind="reading_content", source_id=resolved_content_id
        )
        inserted = conn.execute(
            text(
                """
                INSERT INTO reading.events
                    (document_id, session_id, anonymous_id, research_id, client_event_id,
                     event_type, module_id, content_item_id, content_item_uuid, annotation_id,
                     layer, fold_group_id, sentence_id, token_id, position_ms, start_ms, end_ms,
                     payload, client_ts)
                VALUES
                    (:document_id, :session_id, :anonymous_id, :research_id, :client_event_id,
                     :event_type, 'reading', :content_item_id, :content_item_uuid, :annotation_id,
                     :layer, :fold_group_id, :sentence_id, :token_id, :position_ms, :start_ms,
                     :end_ms, CAST(:payload AS jsonb), :client_ts)
                ON CONFLICT (document_id, session_id, client_event_id) DO NOTHING
                RETURNING seq
                """
            ),
            {
                "document_id": document_id,
                "session_id": payload.session_id,
                "anonymous_id": str(anonymous_id) if anonymous_id else None,
                "research_id": research_id,
                "client_event_id": event.client_event_id,
                "event_type": event.event_type,
                "content_item_id": resolved_content_id,
                "content_item_uuid": event_registry_id,
                "annotation_id": event.annotation_id,
                "layer": event.layer,
                "fold_group_id": event.fold_group_id,
                "sentence_id": event.sentence_id,
                "token_id": event.token_id,
                "position_ms": event.position_ms,
                "start_ms": event.start_ms,
                "end_ms": event.end_ms,
                "payload": json.dumps(event.payload, ensure_ascii=False),
                "client_ts": event.client_ts,
            },
        ).first()
        if inserted is None:
            duplicates += 1
            continue
        accepted += 1
        seqs.append(int(inserted[0]))
    if accepted:
        conn.commit()
    return ReadingEventBatchOut(
        document_id=document_id,
        session_id=payload.session_id,
        accepted=accepted,
        duplicates=duplicates,
        seqs=seqs,
    )
