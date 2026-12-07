"""HTTP surface of the guidance domain (stage 5 MVP)."""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.engine import Connection

from ...db import get_conn
from ..common import capability, enforce_csrf_if_authenticated, optional_auth
from ..ownership import owner_from_request, remember_anonymous, require_session_owner
from . import service
from .schemas import (
    FeedbackIn,
    FeedbackOut,
    GuidanceEventBatchIn,
    GuidanceEventBatchOut,
    GuidanceLanguage,
    HintEvaluateIn,
    HintEvaluateOut,
    HintListOut,
    HintOut,
    HintPatchIn,
    KnowledgeEntryOut,
    KnowledgeListOut,
    KnowledgeType,
    MessageExchangeOut,
    MessageIn,
    MessageOut,
    SessionCreate,
    SessionOut,
    SessionPanelOut,
    SessionPatch,
)

router = APIRouter(tags=["guidance"])

CAPABILITIES = capability(
    "guidance",
    status="mvp",
    maturity="demo-ready",
    tables=[
        "guidance.sessions",
        "guidance.messages",
        "guidance.hints",
        "guidance.knowledge_entries",
        "guidance.evidence_links",
        "guidance.feedback",
        "guidance.events",
    ],
    endpoints=[
        "GET /api/v1/guidance/knowledge",
        "GET /api/v1/guidance/knowledge/{entry_id}",
        "POST /api/v1/guidance/sessions",
        "GET /api/v1/guidance/sessions/{session_id}",
        "PATCH /api/v1/guidance/sessions/{session_id}",
        "GET /api/v1/guidance/sessions/{session_id}/messages",
        "POST /api/v1/guidance/sessions/{session_id}/messages",
        "GET /api/v1/guidance/sessions/{session_id}/hints",
        "POST /api/v1/guidance/sessions/{session_id}/hints/evaluate",
        "PATCH /api/v1/guidance/hints/{hint_id}",
        "POST /api/v1/guidance/sessions/{session_id}/feedback",
        "POST /api/v1/guidance/sessions/{session_id}/events",
    ],
    features=[
        "frozen context snapshots for listening, reading and speaking anchors",
        "global map, one anchor explanation and sourced deep-research cards",
        "rules-only composition in Chinese/English without a cloud LLM",
        "rate-limited proactive hints with accept/later/ignore/dismiss and adoption telemetry",
        "seeded 28-entry knowledge base with sources and explicit confidence",
        "append-only guidance events with module/content/anchor/trigger/confidence",
    ],
    next_steps=[
        "LLM adapter behind the same deterministic snapshot and persistence seam",
        "learner goal scheduler and cross-module review planning",
        "reviewer workflow for knowledge provenance and confidence upgrades",
    ],
)


@router.get("/api/v1/guidance/capabilities")
def guidance_capabilities() -> dict:
    return CAPABILITIES


@router.get("/api/v1/guidance/knowledge", response_model=KnowledgeListOut)
def list_knowledge(
    q: str | None = Query(default=None, max_length=160),
    type: KnowledgeType | None = Query(default=None),
    language: GuidanceLanguage = Query(default="zh"),
    limit: int = Query(default=50, ge=1, le=100),
    conn: Connection = Depends(get_conn),
) -> KnowledgeListOut:
    return service.list_knowledge(conn, q, type, language, limit)


@router.get("/api/v1/guidance/knowledge/{entry_id}", response_model=KnowledgeEntryOut)
def get_knowledge(
    entry_id: UUID,
    language: GuidanceLanguage = Query(default="zh"),
    conn: Connection = Depends(get_conn),
) -> KnowledgeEntryOut:
    return service.get_knowledge(conn, entry_id, language)


@router.post("/api/v1/guidance/sessions", response_model=SessionPanelOut, status_code=201)
def create_session(
    payload: SessionCreate,
    request: Request,
    response: Response,
    conn: Connection = Depends(get_conn),
) -> SessionPanelOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    anonymous_id = payload.anonymous_id
    if auth is None and anonymous_id is None:
        anonymous_id = uuid4()
    panel = service.create_session(conn, payload, auth, anonymous_id=anonymous_id)
    if auth is None:
        remember_anonymous(response, request, anonymous_id)
    return panel


@router.get("/api/v1/guidance/sessions/{session_id}", response_model=SessionPanelOut)
def get_session(
    session_id: UUID,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> SessionPanelOut:
    auth = optional_auth(request, conn)
    session = service.get_session(conn, session_id)
    require_session_owner(session, owner_from_request(request, auth), detail="guidance session not found")
    return service.session_panel(conn, session)


@router.patch("/api/v1/guidance/sessions/{session_id}", response_model=SessionOut)
def patch_session(
    session_id: UUID,
    payload: SessionPatch,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> SessionOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.patch_session(conn, session_id, payload, owner_from_request(request, auth))


@router.get("/api/v1/guidance/sessions/{session_id}/messages", response_model=list[MessageOut])
def list_messages(
    session_id: UUID,
    request: Request,
    limit: int = Query(default=100, ge=1, le=200),
    conn: Connection = Depends(get_conn),
) -> list[MessageOut]:
    auth = optional_auth(request, conn)
    return service.list_messages(
        conn, session_id, limit, owner_from_request(request, auth)
    )


@router.post(
    "/api/v1/guidance/sessions/{session_id}/messages",
    response_model=MessageExchangeOut,
    status_code=201,
)
def create_message(
    session_id: UUID,
    payload: MessageIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> MessageExchangeOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.create_message(conn, session_id, payload, owner_from_request(request, auth))


@router.get("/api/v1/guidance/sessions/{session_id}/hints", response_model=HintListOut)
def list_hints(
    session_id: UUID, request: Request, conn: Connection = Depends(get_conn)
) -> HintListOut:
    auth = optional_auth(request, conn)
    owner = owner_from_request(request, auth)
    return HintListOut(items=service.list_hints(conn, session_id, owner))


@router.post(
    "/api/v1/guidance/sessions/{session_id}/hints/evaluate",
    response_model=HintEvaluateOut,
    status_code=201,
)
def evaluate_hint(
    session_id: UUID,
    payload: HintEvaluateIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> HintEvaluateOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.evaluate_hint(conn, session_id, payload, owner_from_request(request, auth))


@router.patch("/api/v1/guidance/hints/{hint_id}", response_model=HintOut)
def patch_hint(
    hint_id: UUID,
    payload: HintPatchIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> HintOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.patch_hint(conn, hint_id, payload, owner_from_request(request, auth))


@router.post(
    "/api/v1/guidance/sessions/{session_id}/feedback",
    response_model=FeedbackOut,
    status_code=201,
)
def create_feedback(
    session_id: UUID,
    payload: FeedbackIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> FeedbackOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.create_feedback(conn, session_id, payload, owner_from_request(request, auth))


@router.post(
    "/api/v1/guidance/sessions/{session_id}/events",
    response_model=GuidanceEventBatchOut,
    status_code=201,
)
def ingest_events(
    session_id: UUID,
    payload: GuidanceEventBatchIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> GuidanceEventBatchOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.ingest_events(
        conn, session_id, payload, auth, owner_from_request(request, auth)
    )
