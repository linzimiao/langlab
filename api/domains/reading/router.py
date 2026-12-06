"""HTTP surface of the reading domain: documents, layers, folds, corrections."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ...auth import AuthContext
from ...db import get_conn
from ..common import capability, enforce_csrf_if_authenticated, optional_auth
from . import service
from .schemas import (
    ComparisonOut,
    CorrectionIn,
    CorrectionOut,
    DocumentDetailOut,
    DocumentSummaryOut,
    ParaphraseOut,
    PassageOut,
    ReadingEventBatchIn,
    ReadingEventBatchOut,
    ReadingFoldGroup,
    ReadingLayer,
    ReadingRender,
)

router = APIRouter(tags=["reading"])

CAPABILITIES = capability(
    "reading",
    status="mvp",
    maturity="demo-ready",
    tables=[
        "reading.documents",
        "reading.layers",
        "reading.sentences",
        "reading.tokens",
        "reading.fold_groups",
        "reading.fold_group_members",
        "reading.paraphrase_units",
        "reading.token_links",
        "reading.corrections",
        "reading.events",
    ],
    endpoints=[
        "GET /api/v1/reading/passages",
        "GET /api/v1/reading/documents",
        "GET /api/v1/reading/documents/{document_id}",
        "GET /api/v1/reading/documents/{document_id}/render",
        "GET /api/v1/reading/documents/{document_id}/fold-groups",
        "GET /api/v1/reading/documents/{document_id}/paraphrases",
        "GET /api/v1/reading/documents/{document_id}/comparison",
        "PATCH /api/v1/reading/documents/{document_id}/corrections",
        "POST /api/v1/reading/documents/{document_id}/events",
    ],
    features=[
        "deterministic faithful/clean/written layers generated from the listening alignment",
        "token-level anchors reuse core.alignment_units and the segment media",
        "fold trees for filler, self-repair, repetition, contraction, linking and syntax",
        "written layer paraphrases with gold/rule adapter seam for a future LLM adapter",
        "append-only corrections overlay without mutating generated layers",
        "idempotent reading telemetry with module_id=reading",
    ],
    next_steps=[
        "LLM paraphrase adapter behind the same deterministic persistence",
        "reading guidance and writing tasks built on the three layers",
        "multi-language support and reviewer workflow",
    ],
)


def _require_editor(request: Request, conn: Connection, auth: AuthContext) -> None:
    role = conn.execute(
        text("SELECT role FROM users WHERE id = :uid AND deleted_at IS NULL"),
        {"uid": auth.user_id},
    ).scalar_one_or_none()
    if role not in {"editor", "admin"}:
        raise HTTPException(status_code=403, detail="editor or admin role required")
    enforce_csrf_if_authenticated(request, auth)


@router.get("/api/v1/reading/capabilities")
def reading_capabilities() -> dict:
    return CAPABILITIES


@router.get("/api/v1/reading/passages", response_model=list[PassageOut])
def list_passages(
    limit: int = Query(default=20, ge=1, le=100),
    conn: Connection = Depends(get_conn),
) -> list[PassageOut]:
    return service.list_passages(conn, limit)


@router.get("/api/v1/reading/documents", response_model=list[DocumentSummaryOut])
def list_documents(
    limit: int = Query(default=20, ge=1, le=100),
    language: str | None = Query(default=None, min_length=2, max_length=20),
    conn: Connection = Depends(get_conn),
) -> list[DocumentSummaryOut]:
    return service.list_documents(conn, limit, language)


@router.get("/api/v1/reading/documents/{document_id}", response_model=DocumentDetailOut)
def get_document(
    document_id: UUID,
    conn: Connection = Depends(get_conn),
) -> DocumentDetailOut:
    return service.get_document(conn, document_id)


@router.get("/api/v1/reading/documents/{document_id}/render", response_model=ReadingRender)
def get_render(
    document_id: UUID,
    layer: ReadingLayer = Query(default="faithful"),
    conn: Connection = Depends(get_conn),
) -> ReadingRender:
    return service.get_render(conn, document_id, layer)


@router.get(
    "/api/v1/reading/documents/{document_id}/fold-groups",
    response_model=list[ReadingFoldGroup],
)
def list_fold_groups(
    document_id: UUID,
    conn: Connection = Depends(get_conn),
) -> list[ReadingFoldGroup]:
    return service.list_fold_groups(conn, document_id)


@router.get(
    "/api/v1/reading/documents/{document_id}/paraphrases",
    response_model=list[ParaphraseOut],
)
def list_paraphrases(
    document_id: UUID,
    conn: Connection = Depends(get_conn),
) -> list[ParaphraseOut]:
    return service.list_paraphrases(conn, document_id)


@router.get(
    "/api/v1/reading/documents/{document_id}/comparison",
    response_model=ComparisonOut,
)
def get_comparison(
    document_id: UUID,
    conn: Connection = Depends(get_conn),
) -> ComparisonOut:
    return service.get_comparison(conn, document_id)


@router.patch(
    "/api/v1/reading/documents/{document_id}/corrections",
    response_model=CorrectionOut,
    status_code=201,
)
def apply_correction(
    document_id: UUID,
    payload: CorrectionIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> CorrectionOut:
    auth = optional_auth(request, conn)
    if auth is None:
        raise HTTPException(status_code=401, detail="authentication required")
    _require_editor(request, conn, auth)
    return service.apply_correction(conn, document_id, payload, auth)


@router.post(
    "/api/v1/reading/documents/{document_id}/events",
    response_model=ReadingEventBatchOut,
    status_code=201,
)
def ingest_events(
    document_id: UUID,
    payload: ReadingEventBatchIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> ReadingEventBatchOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.ingest_events(conn, document_id, payload, auth)
