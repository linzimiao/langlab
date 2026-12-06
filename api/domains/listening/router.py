"""HTTP surface of the listening domain.

Routes only translate HTTP into service calls; every SQL statement lives in
``service.py``. Telemetry writes are anonymous-first: a session cookie is
optional, and an explicit ``anonymous_id`` is used for ownership checks when no
user is signed in.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.engine import Connection

from ...auth import AuthContext, require_csrf
from ...db import get_conn
from ..common import capability, enforce_csrf_if_authenticated, optional_auth
from . import service
from .schemas import (
    AlignmentPageOut,
    AlignmentPatchIn,
    AlignmentUnitOut,
    EventBatchIn,
    EventBatchOut,
    Level,
    ListeningSessionCreate,
    ListeningSessionOut,
    ListeningSessionSummaryOut,
    PlayerOut,
    PreviewOut,
    SegmentListItemOut,
)

router = APIRouter(tags=["listening"])

CAPABILITIES = capability(
    "listening",
    status="mvp",
    maturity="demo-ready",
    tables=[
        "core.alignment_units",
        "core.alignment_unit_words",
        "listening.sessions",
        "listening.events",
        "listening.previews",
        "listening.preview_views",
    ],
    endpoints=[
        "GET /api/v1/listening/segments",
        "GET /api/v1/listening/segments/{segment_id}/player",
        "GET /api/v1/listening/segments/{segment_id}/preview",
        "GET /api/v1/listening/segments/{segment_id}/alignments",
        "POST /api/v1/listening/sessions",
        "GET /api/v1/listening/sessions/{session_id}",
        "POST /api/v1/listening/sessions/{session_id}/events",
        "PATCH /api/v1/listening/sessions/{session_id}",
        "PATCH /api/v1/listening/alignments/{unit_id}",
    ],
    features=[
        "audio/video/subtitle three-way sync player payload",
        "0.25x-2.0x in 0.25 steps plus 3x/4x",
        "word/chunk/sentence/phenomenon label levels with seek and loop",
        "dual subtitles: standard form and spoken reduction",
        "comprehension preview with skip reasons",
        "append-only interaction telemetry with idempotent client event ids",
    ],
    next_steps=[
        "auto-generated alignment for new segments (forced alignment + LLM pass)",
        "reviewer UI for alignment corrections",
        "recommendation loop fed by session summaries",
    ],
)


@router.get("/api/v1/listening/capabilities")
def listening_capabilities() -> dict:
    return CAPABILITIES


@router.get("/api/v1/listening/segments", response_model=list[SegmentListItemOut])
def list_segments(
    language: str | None = Query(default=None, min_length=2, max_length=20),
    conn: Connection = Depends(get_conn),
) -> list[SegmentListItemOut]:
    return service.list_segments(conn, language)


@router.get("/api/v1/listening/segments/{segment_id}/player", response_model=PlayerOut)
def get_player(segment_id: UUID, conn: Connection = Depends(get_conn)) -> PlayerOut:
    return service.get_player(conn, segment_id)


@router.get("/api/v1/listening/segments/{segment_id}/preview", response_model=PreviewOut)
def get_preview(segment_id: UUID, conn: Connection = Depends(get_conn)) -> PreviewOut:
    return service.get_preview(conn, segment_id)


@router.get("/api/v1/listening/segments/{segment_id}/alignments", response_model=AlignmentPageOut)
def list_alignments(
    segment_id: UUID,
    level: Level = Query(default="sentence"),
    conn: Connection = Depends(get_conn),
) -> AlignmentPageOut:
    return service.list_alignments(conn, segment_id, level)


@router.post("/api/v1/listening/sessions", response_model=ListeningSessionOut, status_code=201)
def create_session(
    payload: ListeningSessionCreate,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> ListeningSessionOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.create_session(conn, payload, auth)


@router.get("/api/v1/listening/sessions/{session_id}", response_model=ListeningSessionSummaryOut)
def get_session(
    session_id: UUID,
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    conn: Connection = Depends(get_conn),
) -> ListeningSessionSummaryOut:
    auth = optional_auth(request, conn)
    return service.get_session(conn, session_id, auth, anonymous_id)


@router.post(
    "/api/v1/listening/sessions/{session_id}/events",
    response_model=EventBatchOut,
    status_code=201,
)
def ingest_events(
    session_id: UUID,
    payload: EventBatchIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> EventBatchOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.ingest_events(conn, session_id, payload, auth)


@router.patch("/api/v1/listening/sessions/{session_id}", response_model=ListeningSessionOut)
def end_session(
    session_id: UUID,
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    conn: Connection = Depends(get_conn),
) -> ListeningSessionOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.end_session(conn, session_id, auth, anonymous_id)


@router.patch("/api/v1/listening/alignments/{unit_id}", response_model=AlignmentUnitOut)
def patch_alignment(
    unit_id: UUID,
    payload: AlignmentPatchIn,
    auth: AuthContext = Depends(require_csrf),
    conn: Connection = Depends(get_conn),
) -> AlignmentUnitOut:
    return service.update_alignment(conn, unit_id, payload, auth)
