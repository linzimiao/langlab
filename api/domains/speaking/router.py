"""HTTP surface of the speaking domain.

Practice reads are anonymous; attempts are anonymous-first with an optional
magic-link session. Raw audio is uploaded only when the learner explicitly
chose ``retention=saved``.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy.engine import Connection

from ...db import get_conn
from ..common import capability, enforce_csrf_if_authenticated, optional_auth
from . import service
from .schemas import (
    AttemptActionIn,
    AttemptActionOut,
    AttemptHistoryOut,
    AttemptOut,
    AudioUploadOut,
    Direction,
    Level,
    PracticeOut,
    SpeakingAttemptIn,
    SpeakingEventBatchIn,
    SpeakingEventBatchOut,
    SpeakingPromptOut,
)

router = APIRouter(tags=["speaking"])

CAPABILITIES = capability(
    "speaking",
    status="mvp",
    maturity="scoring-baseline",
    tables=[
        "speaking.segments",
        "speaking.attempts",
        "speaking.attempt_scores",
        "speaking.feedback_items",
        "speaking.attempt_actions",
        "core.activity_events",
    ],
    endpoints=[
        "GET /api/v1/speaking/segments/{segment_id}/practice",
        "POST /api/v1/speaking/attempts",
        "GET /api/v1/speaking/attempts",
        "GET /api/v1/speaking/attempts/{attempt_id}",
        "POST /api/v1/speaking/attempts/{attempt_id}/actions",
        "POST /api/v1/speaking/attempts/{attempt_id}/audio",
        "POST /api/v1/speaking/events",
    ],
    features=[
        "any audio range as a forward or reverse imitation target",
        "browser-side acoustic features; raw audio stays local by default",
        "DTW-based segmental, prosody, fluency and completeness baseline",
        "confidence-aware score display and throttled one-point feedback",
        "self-assessment before the reference overlay, then retry/adopt/skip",
        "attempt history and idempotent research events",
    ],
    next_steps=[
        "forced-aligner phoneme timings and a calibrated ASR adapter",
        "per-learner baselines and longitudinal drift detection",
        "reviewer-curated verified targets and a larger calibration corpus",
    ],
)


@router.get("/api/v1/speaking/capabilities")
def speaking_capabilities() -> dict:
    return CAPABILITIES


@router.get("/api/v1/speaking/prompts", response_model=list[SpeakingPromptOut])
def list_prompts(
    limit: int = Query(default=20, ge=1, le=100),
    conn: Connection = Depends(get_conn),
) -> list[SpeakingPromptOut]:
    return service.list_prompts(conn, limit)


@router.get(
    "/api/v1/speaking/segments/{segment_id}/practice",
    response_model=PracticeOut,
)
def get_practice(
    segment_id: UUID,
    direction: Direction = Query(default="forward"),
    level: Level = Query(default="sentence"),
    target_unit_id: UUID | None = Query(default=None),
    conn: Connection = Depends(get_conn),
) -> PracticeOut:
    return service.get_practice(
        conn,
        segment_id=segment_id,
        direction=direction,
        level=level,
        target_unit_id=target_unit_id,
    )


@router.post("/api/v1/speaking/attempts", response_model=AttemptOut, status_code=201)
def create_attempt(
    payload: SpeakingAttemptIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> AttemptOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return AttemptOut.model_validate(service.create_attempt(conn, payload, auth))


@router.get("/api/v1/speaking/attempts", response_model=AttemptHistoryOut)
def attempt_history(
    request: Request,
    target_unit_id: UUID = Query(...),
    session_id: UUID | None = Query(default=None),
    anonymous_id: UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    conn: Connection = Depends(get_conn),
) -> AttemptHistoryOut:
    auth = optional_auth(request, conn)
    return AttemptHistoryOut.model_validate(
        service.attempt_history(
            conn,
            target_unit_id=target_unit_id,
            session_id=session_id,
            auth=auth,
            anonymous_id=anonymous_id,
            limit=limit,
        )
    )


@router.get("/api/v1/speaking/attempts/{attempt_id}", response_model=AttemptOut)
def get_attempt(
    attempt_id: UUID,
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    conn: Connection = Depends(get_conn),
) -> AttemptOut:
    auth = optional_auth(request, conn)
    return AttemptOut.model_validate(
        service.get_attempt(conn, attempt_id, auth, anonymous_id)
    )


@router.post(
    "/api/v1/speaking/attempts/{attempt_id}/actions",
    response_model=AttemptActionOut,
    status_code=201,
)
def create_action(
    attempt_id: UUID,
    payload: AttemptActionIn,
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    conn: Connection = Depends(get_conn),
) -> AttemptActionOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return AttemptActionOut.model_validate(
        service.create_action(conn, attempt_id, payload, auth, anonymous_id)
    )


@router.post(
    "/api/v1/speaking/attempts/{attempt_id}/audio",
    response_model=AudioUploadOut,
)
def upload_audio(
    attempt_id: UUID,
    request: Request,
    body: bytes = Body(..., media_type="application/octet-stream"),
    anonymous_id: UUID | None = Query(default=None),
    conn: Connection = Depends(get_conn),
) -> AudioUploadOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.save_audio(
        conn,
        attempt_id,
        body,
        request.headers.get("content-type", "application/octet-stream"),
        auth,
        anonymous_id,
    )


@router.post("/api/v1/speaking/events", response_model=SpeakingEventBatchOut, status_code=201)
def ingest_events(
    payload: SpeakingEventBatchIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> SpeakingEventBatchOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.ingest_events(conn, payload, auth)
