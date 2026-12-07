"""LangLab data API v0.1 (read-first, authenticated practice writes).

The API exposes the real segment-01 corpus and the catalog/selection provenance
that produced it. Public catalog reads are anonymous; practice writes and
account operations require an email magic-link session with CSRF protection.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from .auth import AuthContext, require_csrf
from .auth import pages as auth_pages
from .auth import router as auth_router
from .db import get_conn
from .platform.catalog import build_registry
from .platform.router import build_platform_router
from .platform.runtime import build_context
from .schemas import (
    AssetOut,
    CueOut,
    CuePage,
    CueWordOut,
    DiscoveryOut,
    HealthOut,
    NoteOut,
    OccurrenceOut,
    PracticeEventCreate,
    PracticeEventOut,
    PracticeSessionCreate,
    PracticeSessionOut,
    SearchItem,
    SearchPage,
    SegmentBrief,
    SegmentDetail,
    SelectionOut,
    SenseOut,
    SpeakerOut,
    StatsOut,
    SubtitleOut,
    TopicOut,
    VideoDetail,
    VideoSummary,
    WordBrief,
    WordDetail,
)
from .security import SecurityMiddleware, install_error_handlers
from .settings import settings

APP_VERSION = "0.10.0"
SCHEMA_VERSION = "v0.4"

logger = logging.getLogger("langlab.api")

app = FastAPI(
    title="LangLab Data API",
    version=APP_VERSION,
    description=(
        "Read API for the langlab v0.1 data foundation. "
        "PostgreSQL is the source of truth; object binaries stay in local/S3 storage."
    ),
)

app.add_middleware(SecurityMiddleware, settings=settings)
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["content-type", "x-request-id", "x-csrf-token"],
        allow_credentials=True,
        max_age=600,
    )
install_error_handlers(app)
app.include_router(auth_router)
app.include_router(auth_pages)

MODULE_REGISTRY = build_registry()
MODULE_CONTEXT = build_context(MODULE_REGISTRY)
app.include_router(build_platform_router(MODULE_REGISTRY, MODULE_CONTEXT))
MODULE_REGISTRY.compose(app, MODULE_CONTEXT)
app.state.module_registry = MODULE_REGISTRY

MEDIA_DIR = Path(__file__).resolve().parents[1] / "web" / "public" / "media"
if MEDIA_DIR.is_dir():
    # Local demo media only; production should redirect to signed object-store URLs.
    app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def rows(conn: Connection, sql: str, params: dict | None = None) -> list[dict]:
    result = conn.execute(text(sql), params or {})
    return [dict(row._mapping) for row in result]


def one(conn: Connection, sql: str, params: dict | None = None) -> dict | None:
    result = conn.execute(text(sql), params or {}).first()
    return dict(result._mapping) if result else None


def require_one(conn: Connection, sql: str, params: dict | None, label: str) -> dict:
    row = one(conn, sql, params)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return row


def asset_rows(conn: Connection, video_id: UUID, segment_id: UUID | None = None) -> list[dict]:
    sql = """
        SELECT id, asset_type, object_key, uri, sha256, bytes, mime_type,
               width, height, duration_seconds, metadata
        FROM media_assets
        WHERE video_source_id = :vid AND deleted_at IS NULL
    """
    params: dict = {"vid": video_id}
    if segment_id is not None:
        sql += " AND segment_id = :sid"
        params["sid"] = segment_id
    sql += " ORDER BY asset_type, object_key"
    return rows(conn, sql, params)


# ---------------------------------------------------------------------------
# endpoints
# ---------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def root() -> dict:
    return {
        "service": "LangLab Data API",
        "version": APP_VERSION,
        "docs": "/docs",
        "openapi": "/openapi.json",
        "health": "/health",
    }


@app.get("/health", response_model=HealthOut, tags=["system"])
def health(conn: Connection = Depends(get_conn)) -> HealthOut:
    started = time.perf_counter()
    try:
        database = one(conn, "SELECT current_database() AS name")
        tables = one(
            conn,
            """
            SELECT count(*) AS n FROM information_schema.tables
            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
              AND table_name <> 'alembic_version'
            """,
        )
        extensions = {
            row["extname"]: row["extversion"]
            for row in rows(conn, "SELECT extname, extversion FROM pg_extension ORDER BY extname")
        }
        return HealthOut(
            status="ok",
            database=database["name"],
            schema_version=SCHEMA_VERSION,
            tables=tables["n"],
            extensions=extensions,
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )
    except Exception as exc:  # pragma: no cover - depends on runtime DB state
        logger.exception("health check failed")
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get("/api/v1/videos", response_model=list[VideoSummary], tags=["catalog"])
def list_videos(
    platform: str | None = Query(default=None, description="platform slug, e.g. bilibili"),
    topic: str | None = Query(default=None, description="topic slug, e.g. sales"),
    selection_reason: str | None = Query(default=None, description="case-insensitive substring"),
    retention: str | None = Query(default=None, description="retention policy"),
    conn: Connection = Depends(get_conn),
) -> list[VideoSummary]:
    sql = """
        SELECT c.video_source_id AS id, c.platform, c.external_id, c.url, c.title, c.language,
               c.duration_seconds, c.license_status, c.retention_policy,
               c.availability_status, c.topics, c.selection_reason, v.channel_name,
               (SELECT count(*) FROM segments s
                 WHERE s.video_source_id = c.video_source_id AND s.deleted_at IS NULL) AS segment_count,
               (SELECT count(*) FROM media_assets ma
                 WHERE ma.video_source_id = c.video_source_id AND ma.deleted_at IS NULL) AS asset_count
        FROM v_video_catalog c
        JOIN video_sources v ON v.id = c.video_source_id
        WHERE v.deleted_at IS NULL
          AND (CAST(:platform AS text) IS NULL OR c.platform = CAST(:platform AS text))
          AND (CAST(:topic AS text) IS NULL OR CAST(:topic AS text) = ANY(c.topics))
          AND (CAST(:reason AS text) IS NULL OR c.selection_reason ILIKE '%' || CAST(:reason AS text) || '%')
          AND (CAST(:retention AS text) IS NULL OR c.retention_policy = CAST(:retention AS text))
        ORDER BY c.title
    """
    return [VideoSummary(**row) for row in rows(
        conn, sql, {"platform": platform, "topic": topic, "reason": selection_reason, "retention": retention}
    )]


@app.get("/api/v1/videos/{video_id}", response_model=VideoDetail, tags=["catalog"])
def get_video(video_id: UUID, conn: Connection = Depends(get_conn)) -> VideoDetail:
    video = require_one(
        conn,
        """
        SELECT c.video_source_id AS id, c.platform, c.external_id, c.url, c.title, c.language,
               c.duration_seconds, c.license_status, c.retention_policy,
               c.availability_status, c.topics, c.selection_reason, v.channel_name,
               v.description, v.channel_url, v.license_note, v.metadata,
               v.first_seen_at, v.last_checked_at,
               (SELECT count(*) FROM segments s
                 WHERE s.video_source_id = c.video_source_id AND s.deleted_at IS NULL) AS segment_count,
               (SELECT count(*) FROM media_assets ma
                 WHERE ma.video_source_id = c.video_source_id AND ma.deleted_at IS NULL) AS asset_count
        FROM v_video_catalog c
        JOIN video_sources v ON v.id = c.video_source_id
        WHERE c.video_source_id = :vid AND v.deleted_at IS NULL
        """,
        {"vid": video_id},
        "video",
    )
    topics = rows(
        conn,
        """
        SELECT t.slug, t.name_en, t.name_zh, vt.relevance
        FROM video_topics vt JOIN topics t ON t.id = vt.topic_id
        WHERE vt.video_source_id = :vid
        ORDER BY vt.relevance DESC, t.slug
        """,
        {"vid": video_id},
    )
    segments = rows(
        conn,
        """
        SELECT id, idx, title, summary, start_seconds, end_seconds, duration_seconds, status
        FROM segments WHERE video_source_id = :vid AND deleted_at IS NULL ORDER BY idx
        """,
        {"vid": video_id},
    )
    selection = one(
        conn,
        """
        SELECT reason, status, selected_at
        FROM content_selections
        WHERE video_source_id = :vid AND deleted_at IS NULL
        ORDER BY selected_at DESC LIMIT 1
        """,
        {"vid": video_id},
    )
    discovery = one(
        conn,
        """
        SELECT q.id, q.query_type, q.query_text, q.filters, q.created_at
        FROM discovery_queries q
        JOIN content_selections cs ON cs.query_id = q.id
        WHERE cs.video_source_id = :vid AND cs.deleted_at IS NULL
        ORDER BY cs.selected_at DESC LIMIT 1
        """,
        {"vid": video_id},
    )
    return VideoDetail(
        **video,
        topic_details=[TopicOut(**row) for row in topics],
        segments=[SegmentBrief(**row) for row in segments],
        assets=[AssetOut(**row) for row in asset_rows(conn, video_id)],
        selection=SelectionOut(**selection) if selection else None,
        discovery=DiscoveryOut(**discovery) if discovery else None,
    )


@app.get("/api/v1/segments/{segment_id}", response_model=SegmentDetail, tags=["corpus"])
def get_segment(segment_id: UUID, conn: Connection = Depends(get_conn)) -> SegmentDetail:
    segment = require_one(
        conn,
        """
        SELECT s.id, s.video_source_id, s.idx, s.title, s.summary, s.start_seconds,
               s.end_seconds, s.duration_seconds, s.status, s.metadata,
               v.title AS video_title, v.url AS video_url,
               vs.utterance_count, vs.word_occurrence_count, vs.distinct_word_count,
               vs.speaker_count, vs.pause_count
        FROM segments s
        JOIN video_sources v ON v.id = s.video_source_id
        JOIN v_segment_stats vs ON vs.segment_id = s.id
        WHERE s.id = :sid AND s.deleted_at IS NULL
        """,
        {"sid": segment_id},
        "segment",
    )
    speakers = rows(
        conn,
        """
        SELECT sp.id, sp.label, sp.display_name, sp.role, sp.color,
               count(wo.id) AS word_count
        FROM speakers sp
        LEFT JOIN word_occurrences wo
          ON wo.speaker_id = sp.id AND wo.segment_id = sp.segment_id
        WHERE sp.segment_id = :sid
        GROUP BY sp.id
        ORDER BY word_count DESC, sp.label
        """,
        {"sid": segment_id},
    )
    subtitles = rows(
        conn,
        """
        SELECT id, kind, format, language, version, cue_count, word_count,
               is_authoritative, source_path, content_sha256
        FROM subtitle_versions
        WHERE segment_id = :sid AND deleted_at IS NULL
        ORDER BY kind, format, version
        """,
        {"sid": segment_id},
    )
    stats = {
        "utterance_count": segment.pop("utterance_count"),
        "word_occurrence_count": segment.pop("word_occurrence_count"),
        "distinct_word_count": segment.pop("distinct_word_count"),
        "speaker_count": segment.pop("speaker_count"),
        "pause_count": segment.pop("pause_count"),
    }
    return SegmentDetail(
        **segment,
        stats=stats,
        speakers=[SpeakerOut(**row) for row in speakers],
        subtitle_versions=[SubtitleOut(**row) for row in subtitles],
        assets=[AssetOut(**row) for row in asset_rows(conn, segment["video_source_id"], segment_id)],
    )


@app.get("/api/v1/segments/{segment_id}/cues", response_model=CuePage, tags=["corpus"])
def get_cues(
    segment_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    conn: Connection = Depends(get_conn),
) -> CuePage:
    total = one(conn, "SELECT count(*) AS n FROM utterances WHERE segment_id = :sid", {"sid": segment_id})["n"]
    cue_rows = rows(
        conn,
        """
        SELECT u.id, u.idx, u.speaker_id, sp.display_name AS speaker,
               u.start_seconds, u.end_seconds, u.text, u.word_count,
               u.confidence_avg, u.is_uncertain
        FROM utterances u JOIN speakers sp ON sp.id = u.speaker_id
        WHERE u.segment_id = :sid
        ORDER BY u.idx
        LIMIT :limit OFFSET :offset
        """,
        {"sid": segment_id, "limit": limit, "offset": offset},
    )
    occurrence_rows = rows(
        conn,
        """
        SELECT wo.id, wo.utterance_id, wo.idx, wo.surface, wo.start_seconds, wo.end_seconds,
               wo.confidence, wo.is_uncertain, wo.correction_note, wo.uncertainty_note,
               w.id AS word_id, w.lemma, w.normalized, w.display_form
        FROM word_occurrences wo JOIN words w ON w.id = wo.word_id
        WHERE wo.segment_id = :sid
        ORDER BY wo.idx
        """,
        {"sid": segment_id},
    )
    words_by_utterance: dict[UUID, list[dict]] = {}
    for row in occurrence_rows:
        words_by_utterance.setdefault(row["utterance_id"], []).append(row)

    items = []
    for cue in cue_rows:
        cue_words = words_by_utterance.get(cue["id"], [])
        items.append(
            CueOut(
                **{k: v for k, v in cue.items() if k not in {"speaker_id"}},
                speaker_id=cue["speaker_id"],
                words=[
                    CueWordOut(
                        id=word["id"],
                        idx=word["idx"],
                        surface=word["surface"],
                        start_seconds=word["start_seconds"],
                        end_seconds=word["end_seconds"],
                        confidence=word["confidence"],
                        is_uncertain=word["is_uncertain"],
                        correction_note=word["correction_note"],
                        uncertainty_note=word["uncertainty_note"],
                        word=WordBrief(
                            id=word["word_id"],
                            lemma=word["lemma"],
                            normalized=word["normalized"],
                            display_form=word["display_form"],
                        ),
                    )
                    for word in cue_words
                ],
            )
        )
    return CuePage(segment_id=segment_id, total=total, limit=limit, offset=offset, items=items)


@app.get("/api/v1/words/{word_id}", response_model=WordDetail, tags=["language"])
def get_word(word_id: UUID, conn: Connection = Depends(get_conn)) -> WordDetail:
    word = require_one(
        conn,
        """
        SELECT w.id, w.language, w.lemma, w.normalized, w.display_form, w.part_of_speech,
               w.frequency, w.morphology, w.relations, w.metadata,
               (SELECT count(*) FROM word_occurrences wo WHERE wo.word_id = w.id) AS occurrence_count
        FROM words w WHERE w.id = :wid
        """,
        {"wid": word_id},
        "word",
    )
    senses = rows(
        conn,
        """
        SELECT id, sense_no, definition, definition_zh, example, source, review_status
        FROM word_senses WHERE word_id = :wid ORDER BY sense_no
        """,
        {"wid": word_id},
    )
    notes = rows(
        conn,
        """
        SELECT id, note_type, title, body, source, review_status, visibility
        FROM language_notes
        WHERE word_id = :wid AND deleted_at IS NULL
        ORDER BY note_type, created_at
        """,
        {"wid": word_id},
    )
    occurrences = rows(
        conn,
        """
        SELECT wo.id, wo.surface, wo.start_seconds, wo.end_seconds, wo.confidence,
               wo.is_uncertain, wo.correction_note, wo.uncertainty_note,
               s.id AS segment_id, s.idx AS segment_idx,
               v.id AS video_id, v.title AS video_title,
               u.id AS utterance_id, u.idx AS utterance_idx, u.text AS utterance_text,
               sp.display_name AS speaker
        FROM word_occurrences wo
        JOIN segments s ON s.id = wo.segment_id
        JOIN video_sources v ON v.id = s.video_source_id
        JOIN utterances u ON u.id = wo.utterance_id
        JOIN speakers sp ON sp.id = wo.speaker_id
        WHERE wo.word_id = :wid
        ORDER BY wo.start_seconds
        LIMIT 200
        """,
        {"wid": word_id},
    )
    return WordDetail(
        **word,
        senses=[SenseOut(**row) for row in senses],
        notes=[NoteOut(**row) for row in notes],
        occurrences=[OccurrenceOut(**row) for row in occurrences],
    )


@app.get("/api/v1/search", response_model=SearchPage, tags=["search"])
def search(
    q: str = Query(min_length=1, max_length=200, description="Postgres full-text query"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn: Connection = Depends(get_conn),
) -> SearchPage:
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="q must not be blank")
    sql = """
        WITH tsq AS (SELECT websearch_to_tsquery('english', :q) AS query)
        SELECT u.id AS utterance_id, u.segment_id, s.video_source_id AS video_id,
               v.title AS video_title, u.idx AS utterance_idx, u.start_seconds, u.end_seconds,
               sp.display_name AS speaker, u.text,
               ts_headline('english', u.text, tsq.query,
                           'StartSel=<mark>, StopSel=</mark>, MaxWords=35, MinWords=15') AS snippet,
               ts_rank_cd(u.text_tsv, tsq.query) AS rank,
               count(*) OVER() AS total
        FROM utterances u
        JOIN tsq ON u.text_tsv @@ tsq.query
        JOIN segments s ON s.id = u.segment_id
        JOIN video_sources v ON v.id = s.video_source_id
        JOIN speakers sp ON sp.id = u.speaker_id
        ORDER BY rank DESC, u.start_seconds
        LIMIT :limit OFFSET :offset
    """
    result = rows(conn, sql, {"q": query, "limit": limit, "offset": offset})
    total = result[0]["total"] if result else 0
    items = [{k: v for k, v in row.items() if k != "total"} for row in result]
    return SearchPage(query=query, total=total, limit=limit, offset=offset, items=[SearchItem(**row) for row in items])


@app.get("/api/v1/stats", response_model=StatsOut, tags=["system"])
def stats(conn: Connection = Depends(get_conn)) -> StatsOut:
    db = one(
        conn,
        "SELECT current_database() AS name, pg_database_size(current_database()) AS size",
    )
    counts = one(
        conn,
        """
        SELECT
          (SELECT count(*) FROM video_sources WHERE deleted_at IS NULL) AS videos,
          (SELECT count(*) FROM segments WHERE deleted_at IS NULL) AS segments,
          (SELECT count(*) FROM utterances) AS utterances,
          (SELECT count(*) FROM words) AS words,
          (SELECT count(*) FROM word_occurrences) AS word_occurrences,
          (SELECT count(DISTINCT word_id) FROM word_occurrences) AS distinct_segment_words,
          (SELECT count(*) FROM speakers) AS speakers,
          (SELECT count(*) FROM pauses) AS pauses,
          (SELECT count(*) FROM media_assets WHERE deleted_at IS NULL) AS media_assets,
          (SELECT COALESCE(sum(bytes), 0) FROM media_assets WHERE deleted_at IS NULL) AS media_asset_bytes,
          (SELECT count(*) FROM subtitle_versions WHERE deleted_at IS NULL) AS subtitle_versions,
          (SELECT count(*) FROM phrases) AS phrases,
          (SELECT count(*) FROM grammar_patterns) AS grammar_patterns,
          (SELECT count(*) FROM users WHERE deleted_at IS NULL) AS users,
          (SELECT count(*) FROM learning_goals WHERE deleted_at IS NULL) AS learning_goals,
          (SELECT count(*) FROM practice_sessions) AS practice_sessions,
          (SELECT count(*) FROM practice_events) AS practice_events,
          (SELECT count(*) FROM mastery_states) AS mastery_states,
          (SELECT count(*) FROM point_ledger) AS point_ledger_entries,
          (SELECT COALESCE(sum(delta), 0) FROM point_ledger) AS points_total,
          (SELECT count(*) FROM embeddings) AS embeddings
        """,
    )
    tables = one(
        conn,
        """
        SELECT count(*) AS n FROM information_schema.tables
        WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
          AND table_name <> 'alembic_version'
        """,
    )
    extensions = {
        row["extname"]: row["extversion"]
        for row in rows(conn, "SELECT extname, extversion FROM pg_extension ORDER BY extname")
    }
    return StatsOut(
        database=db["name"],
        schema_version=SCHEMA_VERSION,
        tables=tables["n"],
        extensions=extensions,
        db_size_bytes=db["size"],
        generated_at=datetime.now(UTC),
        **counts,
    )


@app.post("/api/v1/practice-sessions", response_model=PracticeSessionOut, status_code=201, tags=["practice"])
def create_practice_session(
    payload: PracticeSessionCreate,
    auth: AuthContext = Depends(require_csrf),
    conn: Connection = Depends(get_conn),
) -> PracticeSessionOut:
    user_id = auth.user_id
    if payload.segment_id is not None:
        require_one(
            conn,
            "SELECT id FROM segments WHERE id = :sid AND deleted_at IS NULL",
            {"sid": payload.segment_id},
            "segment",
        )
    row = one(
        conn,
        """
        INSERT INTO practice_sessions (user_id, segment_id, mode, details)
        VALUES (:uid, :sid, :mode, CAST(:details AS jsonb))
        RETURNING id, user_id, segment_id, mode, status, started_at
        """,
        {
            "uid": user_id,
            "sid": payload.segment_id,
            "mode": payload.mode,
            "details": json.dumps(payload.details, ensure_ascii=False),
        },
    )
    conn.commit()
    return PracticeSessionOut(**row)


@app.post(
    "/api/v1/practice-sessions/{session_id}/events",
    response_model=PracticeEventOut,
    status_code=201,
    tags=["practice"],
)
def create_practice_event(
    session_id: UUID,
    payload: PracticeEventCreate,
    auth: AuthContext = Depends(require_csrf),
    conn: Connection = Depends(get_conn),
) -> PracticeEventOut:
    user_id = auth.user_id
    session = one(
        conn,
        """
        SELECT id, status FROM practice_sessions
        WHERE id = :sid AND user_id = :uid
        """,
        {"sid": session_id, "uid": user_id},
    )
    if session is None:
        raise HTTPException(status_code=404, detail="practice session not found for current user")
    if session["status"] != "active":
        raise HTTPException(status_code=409, detail="practice session is not active")
    try:
        row = one(
            conn,
            """
            INSERT INTO practice_events
                (session_id, seq, event_type, word_id, word_occurrence_id,
                 phrase_id, grammar_pattern_id, prompt, response,
                 is_correct, score, latency_ms)
            VALUES
                (:sid, :seq, :event_type, :word_id, :word_occurrence_id,
                 :phrase_id, :grammar_pattern_id, CAST(:prompt AS jsonb), CAST(:response AS jsonb),
                 :is_correct, :score, :latency_ms)
            RETURNING id, session_id, seq, event_type, created_at
            """,
            {
                "sid": session_id,
                "seq": payload.seq,
                "event_type": payload.event_type,
                "word_id": payload.word_id,
                "word_occurrence_id": payload.word_occurrence_id,
                "phrase_id": payload.phrase_id,
                "grammar_pattern_id": payload.grammar_pattern_id,
                "prompt": json.dumps(payload.prompt, ensure_ascii=False),
                "response": json.dumps(payload.response, ensure_ascii=False),
                "is_correct": payload.is_correct,
                "score": payload.score,
                "latency_ms": payload.latency_ms,
            },
        )
        conn.commit()
    except IntegrityError as exc:
        conn.rollback()
        raise HTTPException(
            status_code=409,
            detail="event conflicts with an existing seq or references an unknown item",
        ) from exc
    return PracticeEventOut(**row)


ERROR_SCHEMA = {"$ref": "#/components/schemas/ErrorEnvelope"}
ERROR_RESPONSES = {
    413: "Request body exceeds the 1 MiB limit",
    429: "Rate limit exceeded",
    500: "Unhandled server error (details are not exposed)",
}
PROTECTED_OPERATIONS = {
    ("/api/v1/practice-sessions", "post"),
    ("/api/v1/practice-sessions/{session_id}/events", "post"),
    ("/api/v1/listening/alignments/{unit_id}", "patch"),
    ("/api/v1/auth/logout", "post"),
    ("/api/v1/auth/me", "get"),
    ("/api/v1/auth/me", "patch"),
    ("/api/v1/auth/identities/{identity_id}/primary", "post"),
    ("/api/v1/auth/identities/{identity_id}", "delete"),
}


def _error_response(description: str) -> dict:
    return {"description": description, "content": {"application/json": {"schema": ERROR_SCHEMA}}}


def custom_openapi() -> dict:
    """Document the actual error envelope instead of FastAPI's default 422 shape."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    components["ErrorDetail"] = {
        "type": "object",
        "title": "ErrorDetail",
        "required": ["code", "message", "request_id"],
        "properties": {
            "code": {"type": "string"},
            "message": {"type": "string"},
            "request_id": {"type": "string"},
            "details": {},
        },
    }
    components["ErrorEnvelope"] = {
        "type": "object",
        "title": "ErrorEnvelope",
        "required": ["error"],
        "properties": {"error": {"$ref": "#/components/schemas/ErrorDetail"}},
    }
    schema.setdefault("components", {})["securitySchemes"] = {
        "sessionCookie": {"type": "apiKey", "in": "cookie", "name": "langlab_session"},
        "csrfToken": {"type": "apiKey", "in": "header", "name": "X-CSRF-Token"},
    }
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            responses = operation.setdefault("responses", {})
            if "422" in responses:
                responses["422"] = {
                    "description": "Validation error",
                    "content": {"application/json": {"schema": ERROR_SCHEMA}},
                }
            for code, description in ERROR_RESPONSES.items():
                responses.setdefault(str(code), _error_response(description))
            if "{" in path:
                responses.setdefault("404", _error_response("Resource not found"))
            if path == "/api/v1/practice-sessions/{session_id}/events":
                responses.setdefault("409", _error_response("Event conflict"))
            if path.endswith("/player") or path.endswith("/events"):
                responses.setdefault("409", _error_response("State conflict"))
            if path == "/health":
                responses.setdefault("503", _error_response("Database unavailable"))
            if path == "/api/v1/auth/magic-link/verify":
                responses.setdefault("400", _error_response("Invalid or expired magic link"))
            if (path, method) in PROTECTED_OPERATIONS:
                responses.setdefault("401", _error_response("Authentication required"))
                if method in {"post", "put", "patch", "delete"}:
                    responses.setdefault("403", _error_response("CSRF token missing or invalid"))
                security = [{"sessionCookie": []}]
                if method in {"post", "put", "patch", "delete"}:
                    security[0]["csrfToken"] = []
                operation["security"] = security
            if path in {
                "/api/v1/auth/identities/{identity_id}/primary",
                "/api/v1/auth/identities/{identity_id}",
            }:
                responses.setdefault("409", _error_response("Identity state conflict"))
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run(
        "api.main:app",
        host=os.environ.get("API_HOST", "127.0.0.1"),
        port=int(os.environ.get("API_PORT", "8000")),
        reload=False,
    )
