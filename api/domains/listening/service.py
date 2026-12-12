"""Listening domain service layer.

All SQL for the listening feature lives here. Routers only translate HTTP to
service calls, which keeps the domain contract testable and makes a later move
to a separate service/worker a file-level change instead of a rewrite.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ...auth import AuthContext
from ...platform.events import record_ingest
from ...platform.research_envelope import mirror_listening_event
from ...platform.versioning import clone_alignment_version_for_edit
from ...research import service as research_service
from ..common import media_url
from .schemas import (
    AlignmentPageOut,
    AlignmentPatchIn,
    AlignmentUnitOut,
    CueOut,
    EventBatchIn,
    EventBatchOut,
    EventIn,
    LevelCountsOut,
    ListeningSessionCreate,
    ListeningSessionOut,
    ListeningSessionSummaryOut,
    MediaOut,
    PlaybackOut,
    PlayerOut,
    PreviewOut,
    SegmentListItemOut,
    SegmentOut,
    WordAnchorOut,
)

SPEEDS = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 3.0, 4.0]
PHENOMENON_KINDS = {
    "contraction",
    "linking",
    "weak_form",
    "elision",
    "assimilation",
    "flapping",
    "filler",
    "self_repair",
    "other",
}


def _rows(conn: Connection, sql: str, params: dict | None = None) -> list[dict]:
    return [dict(row._mapping) for row in conn.execute(text(sql), params or {})]


def _one(conn: Connection, sql: str, params: dict | None = None) -> dict | None:
    row = conn.execute(text(sql), params or {}).first()
    return dict(row._mapping) if row else None


def _require(conn: Connection, sql: str, params: dict, label: str) -> dict:
    row = _one(conn, sql, params)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return row


def _note(metadata: dict | None) -> str | None:
    if not metadata:
        return None
    note = metadata.get("note")
    return str(note) if note else None


def _unit_out(row: dict, links: dict[UUID, list[UUID]]) -> AlignmentUnitOut:
    return AlignmentUnitOut(
        id=row["id"],
        level=row["level"],
        parent_id=row["parent_id"],
        ordinal=row["ordinal"],
        start=round(row["start_ms"] / 1000, 3),
        end=round(row["end_ms"] / 1000, 3),
        text=row["text"],
        spoken_text=row["spoken_text"],
        phenomenon_kind=row["phenomenon_kind"],
        source=row["source"],
        confidence=float(row["confidence"]) if row["confidence"] is not None else None,
        is_verified=bool(row["is_verified"]),
        word_occurrence_ids=links.get(row["id"], []),
        alignment_version_id=row.get("alignment_version_id"),
        note=_note(row.get("metadata")),
    )


def _links_by_unit(
    conn: Connection, segment_id: UUID, version_id: UUID | None = None
) -> dict[UUID, list[UUID]]:
    version_clause = "AND a.alignment_version_id = :version_id" if version_id is not None else ""
    rows = _rows(
        conn,
        f"""
        SELECT l.unit_id, l.word_occurrence_id
        FROM core.alignment_unit_words l
        JOIN core.alignment_units a ON a.id = l.unit_id
        WHERE a.segment_id = :sid {version_clause}
        ORDER BY l.unit_id, l.ordinal
        """,
        {"sid": segment_id, "version_id": version_id},
    )
    grouped: dict[UUID, list[UUID]] = {}
    for row in rows:
        grouped.setdefault(row["unit_id"], []).append(row["word_occurrence_id"])
    return grouped


def _current_alignment_version(conn: Connection, segment_id: UUID) -> UUID | None:
    row = conn.execute(
        text(
            """
            SELECT id FROM core.alignment_versions
            WHERE segment_id = :sid
            ORDER BY created_at DESC, version DESC
            LIMIT 1
            """
        ),
        {"sid": segment_id},
    ).first()
    return row[0] if row is not None else None


def list_segments(conn: Connection, language: str | None = None) -> list[SegmentListItemOut]:
    clause = ""
    params: dict[str, Any] = {}
    if language:
        clause = """
            WHERE EXISTS (
                SELECT 1 FROM language.content_tags t
                WHERE t.content_type = 'material'
                  AND t.content_id = m.id::text AND t.language = :language
            )
        """
        params["language"] = language
    rows = _rows(
        conn,
        """
        SELECT m.id, m.idx, m.title, m.summary, m.duration_seconds,
               m.source_title, m.license_status, m.retention_policy,
               ci.metadata,
               EXISTS (
                   SELECT 1 FROM listening.previews p
                   WHERE p.segment_id = m.id AND p.status = 'published'
               ) AS preview_ready,
               EXISTS (
                   SELECT 1 FROM core.alignment_units a
                   WHERE a.segment_id = m.id AND a.level = 'sentence'
                     AND a.alignment_version_id = (
                         SELECT av.id FROM core.alignment_versions av
                         WHERE av.segment_id = m.id
                         ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
               ) AS alignment_ready,
               (SELECT count(*) FROM core.alignment_units a
                 WHERE a.segment_id = m.id AND a.level = 'sentence'
                   AND a.alignment_version_id = (
                       SELECT av.id FROM core.alignment_versions av
                       WHERE av.segment_id = m.id
                       ORDER BY av.created_at DESC, av.version DESC LIMIT 1)) AS sentence_count,
               (SELECT count(*) FROM listening.sessions s
                 WHERE s.segment_id = m.id) AS session_count
        FROM core.materials m
        LEFT JOIN core.content_items ci
          ON ci.module = 'listening' AND ci.kind = 'segment' AND ci.source_id = m.id::text
        """
        + clause
        + """
        ORDER BY coalesce((ci.metadata->>'is_default')::boolean, false) DESC, m.idx
        """,
        params,
    )
    items = []
    for row in rows:
        metadata = row.pop("metadata", None) or {}
        row.update(
            draft=bool(metadata.get("draft")),
            draft_note=metadata.get("draft_note"),
            segment_label=metadata.get("segment_label"),
            is_default=bool(metadata.get("is_default")),
        )
        items.append(SegmentListItemOut(**row))
    return items


def _material(conn: Connection, segment_id: UUID) -> dict:
    return _require(
        conn,
        """
        SELECT m.id, m.idx, m.title, m.summary, m.start_seconds, m.end_seconds,
               m.duration_seconds, m.source_title, m.source_url, m.channel_name,
               m.license_status, m.license_note, m.retention_policy,
               ci.metadata,
               (SELECT count(*) FROM core.alignment_units a
                 WHERE a.segment_id = m.id AND a.level = 'word'
                   AND a.alignment_version_id = (
                       SELECT av.id FROM core.alignment_versions av
                       WHERE av.segment_id = m.id
                       ORDER BY av.created_at DESC, av.version DESC LIMIT 1)) AS word_count,
               (SELECT count(*) FROM core.alignment_units a
                 WHERE a.segment_id = m.id AND a.level = 'chunk'
                   AND a.alignment_version_id = (
                       SELECT av.id FROM core.alignment_versions av
                       WHERE av.segment_id = m.id
                       ORDER BY av.created_at DESC, av.version DESC LIMIT 1)) AS chunk_count,
               (SELECT count(*) FROM core.alignment_units a
                 WHERE a.segment_id = m.id AND a.level = 'sentence'
                   AND a.alignment_version_id = (
                       SELECT av.id FROM core.alignment_versions av
                       WHERE av.segment_id = m.id
                       ORDER BY av.created_at DESC, av.version DESC LIMIT 1)) AS sentence_count,
               (SELECT count(*) FROM core.alignment_units a
                 WHERE a.segment_id = m.id AND a.level = 'phenomenon'
                   AND a.alignment_version_id = (
                       SELECT av.id FROM core.alignment_versions av
                       WHERE av.segment_id = m.id
                       ORDER BY av.created_at DESC, av.version DESC LIMIT 1)) AS phenomenon_count
        FROM core.materials m
        LEFT JOIN core.content_items ci
          ON ci.module = 'listening' AND ci.kind = 'segment' AND ci.source_id = m.id::text
        WHERE m.id = :sid
        """,
        {"sid": segment_id},
        "segment",
    )


def _media(conn: Connection, segment_id: UUID, material: dict) -> MediaOut:
    audio = _one(
        conn,
        """
        SELECT object_key, uri, mime_type, duration_seconds
        FROM core.media_assets
        WHERE segment_id = :sid AND asset_type = 'audio'
        ORDER BY bytes DESC
        LIMIT 1
        """,
        {"sid": segment_id},
    )
    metadata = material.get("metadata") or {}
    media = metadata.get("media") or {}
    prefix = os.environ.get("LISTENING_MEDIA_PREFIX", "/media/demo/seg01")
    audio_only = bool(media.get("audio_only"))
    video_url = None if audio_only else media.get("video")
    if not metadata:
        demo_video = os.environ.get("LISTENING_DEMO_VIDEO", "1").lower() not in {"0", "false", "no"}
        video_url = f"{prefix}/proto_media.mp4" if demo_video else None
    audio_url = media.get("audio") or (
        media_url(audio["uri"], audio["object_key"], prefix) if audio else None
    )
    poster_url = media.get("poster") or f"{prefix}/poster.jpg"
    return MediaOut(
        kind="video" if video_url else "audio",
        video_url=video_url,
        audio_url=audio_url,
        poster_url=poster_url,
        duration_seconds=float(material["duration_seconds"]),
        license_status=material["license_status"],
        retention_policy=material["retention_policy"],
        license_note=material["license_note"],
        demo_video=bool(video_url) and bool(metadata.get("demo")),
        demo_audio=audio is not None or bool(audio_url),
        captions_burned_in=bool(media.get("captions_burned_in")),
    )


def _preview(conn: Connection, segment_id: UUID) -> PreviewOut | None:
    row = _one(
        conn,
        """
        SELECT id, segment_id, version, title, summary, structure, key_points,
               quiz, mind_map, glossary, estimated_seconds, status
        FROM listening.previews
        WHERE segment_id = :sid AND status = 'published'
        ORDER BY version DESC
        LIMIT 1
        """,
        {"sid": segment_id},
    )
    return PreviewOut(**row) if row else None


def _cues(conn: Connection, segment_id: UUID) -> tuple[list[CueOut], list[AlignmentUnitOut], LevelCountsOut]:
    version_id = _current_alignment_version(conn, segment_id)
    sentences = _rows(
        conn,
        """
        SELECT a.id, a.utterance_id, a.level, a.parent_id, a.ordinal, a.start_ms, a.end_ms,
               a.text, a.spoken_text, a.phenomenon_kind, a.source, a.confidence,
               a.is_verified, a.metadata, a.alignment_version_id,
               s.idx AS cue_idx, s.speaker, s.speaker_color,
               s.metadata AS sentence_metadata
        FROM core.alignment_units a
        JOIN core.sentences s ON s.id = a.utterance_id
        WHERE a.segment_id = :sid AND a.level = 'sentence'
          AND a.alignment_version_id = :avid
        ORDER BY a.ordinal
        """,
        {"sid": segment_id, "avid": version_id},
    )
    words = _rows(
        conn,
        """
        SELECT a.id, a.utterance_id, a.ordinal, a.start_ms, a.end_ms,
               a.text AS text, a.metadata,
               l.word_occurrence_id, wo.idx AS word_idx, wo.surface,
               wo.confidence, wo.is_uncertain
        FROM core.alignment_units a
        JOIN core.alignment_unit_words l ON l.unit_id = a.id AND l.ordinal = 0
        JOIN word_occurrences wo ON wo.id = l.word_occurrence_id
        WHERE a.segment_id = :sid AND a.level = 'word'
          AND a.alignment_version_id = :avid
        ORDER BY a.ordinal
        """,
        {"sid": segment_id, "avid": version_id},
    )
    others = _rows(
        conn,
        """
        SELECT id, utterance_id, level, parent_id, ordinal, start_ms, end_ms, text,
               spoken_text, phenomenon_kind, source, confidence, is_verified, metadata,
               alignment_version_id
        FROM core.alignment_units
        WHERE segment_id = :sid AND level IN ('chunk', 'phenomenon')
          AND alignment_version_id = :avid
        ORDER BY level, ordinal
        """,
        {"sid": segment_id, "avid": version_id},
    )
    links = _links_by_unit(conn, segment_id, version_id)

    words_by_utterance: dict[UUID, list[dict]] = {}
    for row in words:
        words_by_utterance.setdefault(row["utterance_id"], []).append(row)
    phenomena_by_utterance: dict[UUID, list[dict]] = {}
    for row in others:
        if row["level"] == "phenomenon":
            phenomena_by_utterance.setdefault(row["utterance_id"], []).append(row)

    cues: list[CueOut] = []
    for sentence in sentences:
        word_anchors = [
            WordAnchorOut(
                id=word["id"],
                occurrence_id=word["word_occurrence_id"],
                idx=word["word_idx"],
                surface=word["surface"],
                start=round(word["start_ms"] / 1000, 3),
                end=round(word["end_ms"] / 1000, 3),
                confidence=float(word["confidence"]) if word["confidence"] is not None else None,
                is_uncertain=bool(word["is_uncertain"]),
            )
            for word in sorted(words_by_utterance.get(sentence["utterance_id"], []), key=lambda item: item["ordinal"])
        ]
        cues.append(
            CueOut(
                id=sentence["id"],
                idx=sentence["cue_idx"],
                utterance_id=sentence["utterance_id"],
                speaker=sentence["speaker"],
                speaker_color=sentence["speaker_color"],
                start=round(sentence["start_ms"] / 1000, 3),
                end=round(sentence["end_ms"] / 1000, 3),
                text=sentence["text"],
                spoken_text=sentence["spoken_text"] or sentence["text"],
                translation=(sentence["sentence_metadata"] or {}).get("translation_zh"),
                words=word_anchors,
                phenomena=[
                    _unit_out(row, links)
                    for row in sorted(
                        phenomena_by_utterance.get(sentence["utterance_id"], []),
                        key=lambda item: item["start_ms"],
                    )
                ],
            )
        )

    units = [_unit_out(row, links) for row in others]
    units.extend(
        _unit_out(row, links)
        for row in sentences
    )
    levels = LevelCountsOut(
        word=len(words),
        chunk=sum(1 for row in others if row["level"] == "chunk"),
        sentence=len(sentences),
        phenomenon=sum(1 for row in others if row["level"] == "phenomenon"),
    )
    return cues, units, levels


def get_player(conn: Connection, segment_id: UUID) -> PlayerOut:
    material = _material(conn, segment_id)
    cues, units, levels = _cues(conn, segment_id)
    if levels.sentence == 0:
        raise HTTPException(
            status_code=409,
            detail="listening alignment is not seeded for this segment; run make seed-listening",
        )
    speakers = _rows(
        conn,
        """
        SELECT DISTINCT speaker FROM core.sentences
        WHERE segment_id = :sid ORDER BY speaker
        """,
        {"sid": segment_id},
    )
    segment = SegmentOut(
        id=material["id"],
        idx=material["idx"],
        title=material["title"],
        summary=material["summary"],
        start_seconds=float(material["start_seconds"]),
        end_seconds=float(material["end_seconds"]),
        duration_seconds=float(material["duration_seconds"]),
        source_title=material["source_title"],
        source_url=material["source_url"],
        channel_name=material["channel_name"],
        speaker_names=[row["speaker"] for row in speakers],
        draft=bool((material.get("metadata") or {}).get("draft")),
        draft_note=(material.get("metadata") or {}).get("draft_note"),
        segment_label=(material.get("metadata") or {}).get("segment_label"),
        is_default=bool((material.get("metadata") or {}).get("is_default")),
    )
    return PlayerOut(
        segment=segment,
        media=_media(conn, segment_id, material),
        playback=PlaybackOut(
            speeds=SPEEDS,
            default_speed=1.0,
            min_speed=0.25,
            max_speed=4.0,
            speed_step=0.25,
        ),
        levels=levels,
        cues=cues,
        units=units,
        preview=_preview(conn, segment_id),
        generated_at=datetime.now(UTC),
    )


def get_preview(conn: Connection, segment_id: UUID) -> PreviewOut:
    preview = _preview(conn, segment_id)
    if preview is None:
        raise HTTPException(status_code=404, detail="preview not found")
    return preview


def list_alignments(conn: Connection, segment_id: UUID, level: str) -> AlignmentPageOut:
    _require(conn, "SELECT id FROM core.materials WHERE id = :sid", {"sid": segment_id}, "segment")
    version_id = _current_alignment_version(conn, segment_id)
    rows = _rows(
        conn,
        """
        SELECT id, level, parent_id, ordinal, start_ms, end_ms, text, spoken_text,
               phenomenon_kind, source, confidence, is_verified, metadata,
               alignment_version_id
        FROM core.alignment_units
        WHERE segment_id = :sid AND level = :level
          AND alignment_version_id = :avid
        ORDER BY ordinal
        """,
        {"sid": segment_id, "level": level, "avid": version_id},
    )
    links = _links_by_unit(conn, segment_id, version_id)
    return AlignmentPageOut(
        segment_id=segment_id,
        level=level,
        total=len(rows),
        items=[_unit_out(row, links) for row in rows],
    )


def _session_row(conn: Connection, session_id: UUID) -> dict:
    return _require(
        conn,
        """
        SELECT id, user_id, anonymous_id, research_id, segment_id, practice_session_id,
               status, preview_mode, started_at, ended_at, last_event_at,
               client, summary, created_at
        FROM listening.sessions
        WHERE id = :sid
        """,
        {"sid": session_id},
        "listening session",
    )


def _check_owner(row: dict, auth: AuthContext | None, anonymous_id: UUID | None) -> None:
    if auth is not None:
        if row["user_id"] is not None and row["user_id"] != auth.user_id:
            raise HTTPException(status_code=404, detail="listening session not found")
        if row["user_id"] is None:
            if anonymous_id is None or str(anonymous_id) != row["anonymous_id"]:
                raise HTTPException(status_code=404, detail="listening session not found")
        return
    if row["user_id"] is not None:
        raise HTTPException(status_code=404, detail="listening session not found")
    if anonymous_id is None or str(anonymous_id) != row["anonymous_id"]:
        raise HTTPException(status_code=404, detail="listening session not found")


def create_session(
    conn: Connection,
    payload: ListeningSessionCreate,
    auth: AuthContext | None,
) -> ListeningSessionOut:
    _require(
        conn,
        "SELECT id FROM core.materials WHERE id = :sid",
        {"sid": payload.segment_id},
        "segment",
    )
    if auth is None and payload.anonymous_id is None:
        raise HTTPException(status_code=422, detail="anonymous_id is required when not signed in")

    practice_session_id = None
    if auth is not None:
        practice = _one(
            conn,
            """
            INSERT INTO practice_sessions (user_id, segment_id, mode, details)
            VALUES (:uid, :sid, 'listening', CAST(:details AS jsonb))
            RETURNING id
            """,
            {
                "uid": auth.user_id,
                "sid": payload.segment_id,
                "details": json.dumps(
                    {"source": "listening-mvp", "preview_mode": payload.preview_mode},
                    ensure_ascii=False,
                ),
            },
        )
        practice_session_id = practice["id"]

    subject = research_service.resolve_subject(
        conn, auth, payload.anonymous_id, create=True
    )
    row = _one(
        conn,
        """
        INSERT INTO listening.sessions
            (user_id, anonymous_id, research_id, segment_id, practice_session_id,
             preview_mode, client)
        VALUES (:uid, :anon, :research_id, :sid, :psid, :preview_mode, CAST(:client AS jsonb))
        RETURNING id, segment_id, user_id, anonymous_id, practice_session_id,
                  status, preview_mode, started_at, ended_at
        """,
        {
            "uid": auth.user_id if auth else None,
            "anon": str(payload.anonymous_id) if payload.anonymous_id else None,
            "research_id": subject["research_id"] if subject else None,
            "sid": payload.segment_id,
            "psid": practice_session_id,
            "preview_mode": payload.preview_mode,
            "client": json.dumps(payload.client, ensure_ascii=False),
        },
    )
    if payload.preview_mode != "none":
        preview = _one(
            conn,
            """
            SELECT id FROM listening.previews
            WHERE segment_id = :sid AND status = 'published'
            ORDER BY version DESC LIMIT 1
            """,
            {"sid": payload.segment_id},
        )
        if preview is not None:
            conn.execute(
                text(
                    """
                    INSERT INTO listening.preview_views (session_id, preview_id, opened_at)
                    VALUES (:session_id, :preview_id, now())
                    ON CONFLICT (session_id, preview_id) DO UPDATE SET opened_at = now()
                    """
                ),
                {"session_id": row["id"], "preview_id": preview["id"]},
            )
    conn.commit()
    return ListeningSessionOut(**row)


def get_session(
    conn: Connection,
    session_id: UUID,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
) -> ListeningSessionSummaryOut:
    row = _session_row(conn, session_id)
    _check_owner(row, auth, anonymous_id)
    counts = _one(
        conn,
        """
        SELECT count(*) AS event_count,
               count(*) FILTER (WHERE event_type = 'loop_start') AS loop_count,
               count(DISTINCT alignment_unit_id) AS distinct_units
        FROM listening.events WHERE session_id = :sid
        """,
        {"sid": session_id},
    )
    preview = _one(
        conn,
        """
        SELECT skip_reason FROM listening.preview_views
        WHERE session_id = :sid
        ORDER BY created_at DESC LIMIT 1
        """,
        {"sid": session_id},
    )
    return ListeningSessionSummaryOut(
        id=row["id"],
        segment_id=row["segment_id"],
        status=row["status"],
        preview_mode=row["preview_mode"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
        last_event_at=row["last_event_at"],
        event_count=counts["event_count"],
        loop_count=counts["loop_count"],
        distinct_units=counts["distinct_units"],
        preview_skipped=bool(preview and preview["skip_reason"]),
        skip_reason=preview["skip_reason"] if preview else None,
        summary=row["summary"] or {},
    )


def _append_preview_event(conn: Connection, session_id: UUID, event: EventIn) -> None:
    payload = event.payload or {}
    if event.event_type == "preview_skip":
        conn.execute(
            text(
                """
                UPDATE listening.preview_views
                SET skip_reason_code = :code,
                    skip_reason = :reason,
                    closed_at = now(),
                    dwell_ms = :dwell
                WHERE session_id = :sid
                """
            ),
            {
                "code": event.reason_code or payload.get("reason_code"),
                "reason": payload.get("reason"),
                "dwell": payload.get("dwell_ms"),
                "sid": session_id,
            },
        )
    elif event.event_type == "preview_complete":
        conn.execute(
            text(
                """
                UPDATE listening.preview_views
                SET closed_at = now(), dwell_ms = :dwell, helpful = :helpful
                WHERE session_id = :sid
                """
            ),
            {
                "dwell": payload.get("dwell_ms"),
                "helpful": payload.get("helpful"),
                "sid": session_id,
            },
        )
    elif event.event_type == "preview_section":
        section = payload.get("section")
        if section:
            conn.execute(
                text(
                    """
                    UPDATE listening.preview_views
                    SET sections_viewed = sections_viewed || CAST(:section AS jsonb)
                    WHERE session_id = :sid
                    """
                ),
                {"section": json.dumps([section], ensure_ascii=False), "sid": session_id},
            )
    elif event.event_type == "preview_quiz_answer":
        answer = {
            "quiz_id": payload.get("quiz_id"),
            "answer_index": payload.get("answer_index"),
            "is_correct": payload.get("is_correct"),
        }
        conn.execute(
            text(
                """
                UPDATE listening.preview_views
                SET quiz_answers = quiz_answers || CAST(:answer AS jsonb)
                WHERE session_id = :sid
                """
            ),
            {"answer": json.dumps([answer], ensure_ascii=False), "sid": session_id},
        )


def ingest_events(
    conn: Connection,
    session_id: UUID,
    payload: EventBatchIn,
    auth: AuthContext | None,
) -> EventBatchOut:
    row = _session_row(conn, session_id)
    _check_owner(row, auth, payload.anonymous_id)

    unit_ids = {event.alignment_unit_id for event in payload.events if event.alignment_unit_id is not None}
    unit_versions: dict[UUID, UUID | None] = {}
    if unit_ids:
        rows = _rows(
            conn,
            """
            SELECT id, alignment_version_id FROM core.alignment_units
            WHERE segment_id = :sid AND id = ANY(:ids)
            """,
            {"sid": row["segment_id"], "ids": list(unit_ids)},
        )
        known = {item["id"] for item in rows}
        unknown = unit_ids - known
        if unknown:
            raise HTTPException(status_code=422, detail="event references an alignment unit outside this segment")
        unit_versions = {item["id"]: item["alignment_version_id"] for item in rows}

    current_version_id = _current_alignment_version(conn, row["segment_id"])

    accepted = 0
    duplicates = 0
    seqs: list[int] = []
    for event in payload.events:
        event_version_id = unit_versions.get(event.alignment_unit_id) or current_version_id
        inserted = _one(
            conn,
            """
            INSERT INTO listening.events
                (session_id, client_event_id, event_type, segment_id,
                 alignment_unit_id, level, position_ms, start_ms, end_ms,
                 playback_rate, loop_count, subtitle_mode, level_mode,
                 reason_code, payload, client_ts, research_id,
                 content_version_id, envelope_version)
            VALUES
                (:session_id, :client_event_id, :event_type, :segment_id,
                 :alignment_unit_id, :level, :position_ms, :start_ms, :end_ms,
                 :playback_rate, :loop_count, :subtitle_mode, :level_mode,
                 :reason_code, CAST(:payload AS jsonb), :client_ts, :research_id,
                 :content_version_id, 1)
            ON CONFLICT (session_id, client_event_id) DO NOTHING
            RETURNING seq
            """,
            {
                "session_id": session_id,
                "client_event_id": event.client_event_id,
                "event_type": event.event_type,
                "segment_id": row["segment_id"],
                "alignment_unit_id": event.alignment_unit_id,
                "level": event.level,
                "position_ms": event.position_ms,
                "start_ms": event.start_ms,
                "end_ms": event.end_ms,
                "playback_rate": event.playback_rate,
                "loop_count": event.loop_count,
                "subtitle_mode": event.subtitle_mode,
                "level_mode": event.level_mode,
                "reason_code": event.reason_code,
                "payload": json.dumps(event.payload, ensure_ascii=False),
                "client_ts": event.client_ts,
                "research_id": row["research_id"],
                "content_version_id": event_version_id,
            },
        )
        if inserted is None:
            duplicates += 1
            continue
        accepted += 1
        seqs.append(int(inserted["seq"]))
        mirror_listening_event(
            conn,
            session_id=session_id,
            anonymous_id=row["anonymous_id"],
            client_event_id=event.client_event_id,
            event_type=event.event_type,
            segment_id=row["segment_id"],
            alignment_unit_id=event.alignment_unit_id,
            content_version_id=event_version_id,
            research_id=row["research_id"],
            client_ts=event.client_ts,
            payload=event.payload,
            level=event.level,
            position_ms=event.position_ms,
            start_ms=event.start_ms,
            end_ms=event.end_ms,
            playback_rate=event.playback_rate,
            loop_count=event.loop_count,
            subtitle_mode=event.subtitle_mode,
            level_mode=event.level_mode,
            reason_code=event.reason_code,
        )
        _append_preview_event(conn, session_id, event)

    if row["status"] != "active" and accepted:
        conn.rollback()
        raise HTTPException(status_code=409, detail="listening session is not active")

    if accepted:
        conn.execute(
            text("UPDATE listening.sessions SET last_event_at = now() WHERE id = :sid"),
            {"sid": session_id},
        )
        end_event = next((event for event in payload.events if event.event_type == "session_end"), None)
        if end_event is not None:
            conn.execute(
                text(
                    """
                    UPDATE listening.sessions
                    SET status = 'completed', ended_at = now(), summary = CAST(:summary AS jsonb)
                    WHERE id = :sid
                    """
                ),
                {
                    "summary": json.dumps(end_event.payload or {}, ensure_ascii=False),
                    "sid": session_id,
                },
            )
    record_ingest(conn, "listening", accepted, duplicates)
    conn.commit()
    return EventBatchOut(session_id=session_id, accepted=accepted, duplicates=duplicates, seqs=seqs)


def end_session(
    conn: Connection,
    session_id: UUID,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
    summary: dict[str, Any] | None = None,
) -> ListeningSessionOut:
    row = _session_row(conn, session_id)
    _check_owner(row, auth, anonymous_id)
    updated = _one(
        conn,
        """
        UPDATE listening.sessions
        SET status = 'completed', ended_at = now(), summary = CAST(:summary AS jsonb)
        WHERE id = :sid
        RETURNING id, segment_id, user_id, anonymous_id, practice_session_id,
                  status, preview_mode, started_at, ended_at
        """,
        {"sid": session_id, "summary": json.dumps(summary or {}, ensure_ascii=False)},
    )
    conn.commit()
    return ListeningSessionOut(**updated)


def update_alignment(
    conn: Connection,
    unit_id: UUID,
    payload: AlignmentPatchIn,
    auth: AuthContext,
) -> AlignmentUnitOut:
    user = _one(conn, "SELECT role FROM users WHERE id = :uid AND deleted_at IS NULL", {"uid": auth.user_id})
    if user is None or user["role"] not in {"editor", "admin"}:
        raise HTTPException(status_code=403, detail="editor or admin role required")
    if payload.phenomenon_kind is not None and payload.phenomenon_kind not in PHENOMENON_KINDS:
        raise HTTPException(status_code=422, detail="unknown phenomenon_kind")

    target = _one(
        conn,
        "SELECT segment_id, alignment_version_id FROM core.alignment_units WHERE id = :uid",
        {"uid": unit_id},
    )
    if target is None:
        conn.rollback()
        raise HTTPException(status_code=404, detail="alignment unit not found")
    versioned = target["alignment_version_id"] is not None
    if versioned:
        edits = {
            "text": payload.text,
            "spoken_text": payload.spoken_text,
            "start_ms": payload.start_ms,
            "end_ms": payload.end_ms,
            "phenomenon_kind": payload.phenomenon_kind,
            "is_verified": payload.is_verified,
            "metadata": {
                "corrected_by": str(auth.user_id),
                "corrected_at": datetime.now(UTC).isoformat(),
            },
        }
        new_unit_id = clone_alignment_version_for_edit(
            conn, unit_id=unit_id, edits=edits, actor_id=auth.user_id
        )
        if new_unit_id != unit_id:
            row = _one(
                conn,
                """
                SELECT id, level, parent_id, ordinal, start_ms, end_ms, text,
                       spoken_text, phenomenon_kind, source, confidence, is_verified,
                       metadata, alignment_version_id
                FROM core.alignment_units WHERE id = :uid
                """,
                {"uid": new_unit_id},
            )
            links = _links_by_unit(conn, target["segment_id"])
            conn.commit()
            assert row is not None
            return _unit_out(row, links)

    assignments = [
        "text = COALESCE(:text, text)",
        "spoken_text = COALESCE(:spoken_text, spoken_text)",
        "start_ms = COALESCE(:start_ms, start_ms)",
        "end_ms = COALESCE(:end_ms, end_ms)",
        "phenomenon_kind = COALESCE(:phenomenon_kind, phenomenon_kind)",
        "source = 'human'",
        "confidence = 1.0",
        "is_verified = :is_verified",
        "metadata = metadata || CAST(:metadata AS jsonb)",
        "updated_at = now()",
    ]
    row = _one(
        conn,
        f"""
        UPDATE core.alignment_units
        SET {", ".join(assignments)}
        WHERE id = :uid
        RETURNING id, level, parent_id, ordinal, start_ms, end_ms, text,
                  spoken_text, phenomenon_kind, source, confidence, is_verified,
                  metadata, alignment_version_id
        """,
        {
            "uid": unit_id,
            "text": payload.text,
            "spoken_text": payload.spoken_text,
            "start_ms": payload.start_ms,
            "end_ms": payload.end_ms,
            "phenomenon_kind": payload.phenomenon_kind,
            "is_verified": payload.is_verified,
            "metadata": json.dumps(
                {"corrected_by": str(auth.user_id), "corrected_at": datetime.now(UTC).isoformat()},
                ensure_ascii=False,
            ),
        },
    )
    if row is None:
        conn.rollback()
        raise HTTPException(status_code=404, detail="alignment unit not found")
    links = _links_by_unit(conn, target["segment_id"])
    conn.commit()
    return _unit_out(row, links)
