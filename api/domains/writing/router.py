"""HTTP surface of the writing studio MVP."""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.engine import Connection

from ...db import get_conn
from ..common import capability, enforce_csrf_if_authenticated, optional_auth
from ..ownership import owner_from_request, remember_anonymous, require_session_owner
from . import service
from .schemas import (
    DraftSaveIn,
    DraftSaveOut,
    EvaluateIn,
    EvaluateOut,
    FeedbackOut,
    FeedbackPatchIn,
    ItemUsageIn,
    ItemUsageRecordOut,
    LearnedItemListOut,
    PromptGenerateIn,
    RevisionOut,
    SourceModule,
    UsageListOut,
    WritingDifficulty,
    WritingEventBatchIn,
    WritingEventBatchOut,
    WritingGenre,
    WritingPromptOut,
    WritingSessionCreate,
    WritingSessionOut,
    WritingSessionPanelOut,
    WritingSessionPatch,
)

router = APIRouter(tags=["writing"])

CAPABILITIES = capability(
    "writing",
    status="mvp",
    maturity="demo-ready",
    tables=[
        "writing.prompts",
        "writing.sessions",
        "writing.drafts",
        "writing.revisions",
        "writing.attempts",
        "writing.feedback",
        "writing.item_usage",
        "writing.events",
    ],
    endpoints=[
        "GET /api/v1/writing/prompts",
        "POST /api/v1/writing/prompts/generate",
        "GET /api/v1/writing/items",
        "POST /api/v1/writing/sessions",
        "GET /api/v1/writing/sessions/{session_id}",
        "PATCH /api/v1/writing/sessions/{session_id}",
        "PUT /api/v1/writing/sessions/{session_id}/draft",
        "GET /api/v1/writing/sessions/{session_id}/revisions",
        "POST /api/v1/writing/sessions/{session_id}/evaluate",
        "GET /api/v1/writing/sessions/{session_id}/items",
        "POST /api/v1/writing/sessions/{session_id}/items",
        "POST /api/v1/writing/sessions/{session_id}/events",
        "PATCH /api/v1/writing/feedback/{feedback_id}",
    ],
    features=[
        "rule-generated tasks from learner goals, interests and learned content",
        "five genres and four difficulty levels with Chinese instructions",
        "cross-module learned-item workbench with source anchors for replay/review",
        "versioned drafts with immutable revision diffs and metric snapshots",
        "explainable writing metrics (native ratio, TTR/MSTTR, sentence length, coverage, spelling)",
        "at most two actionable rule-based suggestions with accept/dismiss tracking",
        "append-only writing events carrying prompt, draft, content and metric versions",
    ],
    next_steps=[
        "optional LLM rewriting suggestions behind the same rule explanations",
        "teacher review queue and rubric-based human scoring",
        "longitudinal goal and interest profile shared with guidance",
    ],
)


@router.get("/api/v1/writing/capabilities")
def writing_capabilities() -> dict:
    return CAPABILITIES


@router.get("/api/v1/writing/prompts", response_model=list[WritingPromptOut])
def list_prompts(
    genre: WritingGenre | None = Query(default=None),
    difficulty: WritingDifficulty | None = Query(default=None),
    language: str | None = Query(default=None, min_length=2, max_length=20),
    limit: int = Query(default=30, ge=1, le=100),
    conn: Connection = Depends(get_conn),
) -> list[WritingPromptOut]:
    return service.list_prompts(conn, genre, difficulty, limit, language)


@router.post("/api/v1/writing/prompts/generate", response_model=WritingPromptOut, status_code=201)
def generate_prompt(
    payload: PromptGenerateIn,
    conn: Connection = Depends(get_conn),
) -> WritingPromptOut:
    return service.generate_prompt(conn, payload)


@router.get("/api/v1/writing/items", response_model=LearnedItemListOut)
def list_learned_items(
    module: SourceModule | None = Query(default=None),
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=90, ge=1, le=300),
    conn: Connection = Depends(get_conn),
) -> LearnedItemListOut:
    return service.learned_items(conn, module, q, limit)


@router.post("/api/v1/writing/sessions", response_model=WritingSessionPanelOut, status_code=201)
def create_session(
    payload: WritingSessionCreate,
    request: Request,
    response: Response,
    conn: Connection = Depends(get_conn),
) -> WritingSessionPanelOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    anonymous_id = payload.anonymous_id
    if auth is None and anonymous_id is None:
        anonymous_id = uuid4()
    panel = service.create_session(conn, payload, auth, anonymous_id=anonymous_id)
    if auth is None:
        remember_anonymous(response, request, anonymous_id)
    return panel


@router.get("/api/v1/writing/sessions/{session_id}", response_model=WritingSessionPanelOut)
def get_session(
    session_id: UUID, request: Request, conn: Connection = Depends(get_conn)
) -> WritingSessionPanelOut:
    auth = optional_auth(request, conn)
    session = service.get_session(conn, session_id)
    require_session_owner(session, owner_from_request(request, auth), detail="writing session not found")
    return service.session_panel(conn, session)


@router.patch("/api/v1/writing/sessions/{session_id}", response_model=WritingSessionOut)
def patch_session(
    session_id: UUID,
    payload: WritingSessionPatch,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> WritingSessionOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.patch_session(conn, session_id, payload, owner_from_request(request, auth))


@router.put("/api/v1/writing/sessions/{session_id}/draft", response_model=DraftSaveOut)
def save_draft(
    session_id: UUID,
    payload: DraftSaveIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> DraftSaveOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.save_draft(conn, session_id, payload, owner_from_request(request, auth))


@router.get(
    "/api/v1/writing/sessions/{session_id}/revisions",
    response_model=list[RevisionOut],
)
def list_revisions(
    session_id: UUID,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> list[RevisionOut]:
    auth = optional_auth(request, conn)
    session = service.get_session(conn, session_id)
    require_session_owner(session, owner_from_request(request, auth), detail="writing session not found")
    panel = service.session_panel(conn, session)
    return panel.revisions


@router.post(
    "/api/v1/writing/sessions/{session_id}/evaluate",
    response_model=EvaluateOut,
    status_code=201,
)
def evaluate(
    session_id: UUID,
    payload: EvaluateIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> EvaluateOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.evaluate(conn, session_id, payload, owner_from_request(request, auth))


@router.get("/api/v1/writing/sessions/{session_id}/items", response_model=UsageListOut)
def list_item_usage(
    session_id: UUID,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> UsageListOut:
    auth = optional_auth(request, conn)
    return service.list_item_usage(conn, session_id, owner_from_request(request, auth))


@router.post(
    "/api/v1/writing/sessions/{session_id}/items",
    response_model=ItemUsageRecordOut,
    status_code=201,
)
def record_item_usage(
    session_id: UUID,
    payload: ItemUsageIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> ItemUsageRecordOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.record_item_usage(conn, session_id, payload, owner_from_request(request, auth))


@router.post(
    "/api/v1/writing/sessions/{session_id}/events",
    response_model=WritingEventBatchOut,
    status_code=201,
)
def ingest_events(
    session_id: UUID,
    payload: WritingEventBatchIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> WritingEventBatchOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.ingest_events(conn, session_id, payload, owner_from_request(request, auth))


@router.patch("/api/v1/writing/feedback/{feedback_id}", response_model=FeedbackOut)
def patch_feedback(
    feedback_id: UUID,
    payload: FeedbackPatchIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> FeedbackOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.patch_feedback(conn, feedback_id, payload, owner_from_request(request, auth))
