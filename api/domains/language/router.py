"""HTTP surface of the multi-language foundation."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.engine import Connection

from ...db import get_conn
from ..common import capability, enforce_csrf_if_authenticated, optional_auth
from . import service
from .schemas import (
    AssessmentAdapterOut,
    ContentType,
    LanguageContentOut,
    LanguagePackOut,
    LanguageRegistryOut,
    LanguageSettingsOut,
    LanguageSettingsUpdateIn,
    LanguageSwitchIn,
    MissingKeyIn,
    MissingKeyOut,
    UiResolveOut,
)

router = APIRouter(tags=["language"])

CAPABILITIES = capability(
    "language",
    status="mvp",
    maturity="structural",
    tables=[
        "language.registry",
        "language.learner_languages",
        "language.settings",
        "language.ui_messages",
        "language.content_tags",
        "language.assessment_adapters",
        "language.events",
    ],
    endpoints=[
        "GET /api/v1/language/registry",
        "GET /api/v1/language/packs/{code}",
        "GET /api/v1/language/ui",
        "GET /api/v1/language/settings",
        "PUT /api/v1/language/settings",
        "POST /api/v1/language/switch",
        "GET /api/v1/language/content",
        "GET /api/v1/language/adapters",
        "POST /api/v1/language/ui/missing",
    ],
    features=[
        "data-driven language packs with eight declared capabilities and active/stub status",
        "per-key fallback chain: exact language -> primary base -> default zh",
        "multi-base and multi-target learner repertoire with one primary per role",
        "versioned UI messages resolved from the database; no hard-coded zh/en branches",
        "out-of-band content language tags so the public 35-table schema stays untouched",
        "assessment adapter registry as an interface only; no model is trained",
        "append-only, idempotent language switch and missing-key events",
    ],
    next_steps=[
        "install real content packs for the stub language",
        "translate the remaining page-level strings into every active pack",
        "wire trained assessment adapters behind the existing registry",
    ],
)


@router.get("/api/v1/language/capabilities")
def language_capabilities() -> dict:
    return CAPABILITIES


@router.get("/api/v1/language/registry", response_model=LanguageRegistryOut)
def get_registry(conn: Connection = Depends(get_conn)) -> LanguageRegistryOut:
    return LanguageRegistryOut(**service.list_registry(conn))


@router.get("/api/v1/language/packs/{code}", response_model=LanguagePackOut)
def get_pack(
    code: str,
    base_language: str | None = Query(default=None, min_length=2, max_length=20),
    conn: Connection = Depends(get_conn),
) -> LanguagePackOut:
    return service.language_pack(conn, code, base_language)


@router.get("/api/v1/language/ui", response_model=UiResolveOut)
def resolve_ui(
    language: str = Query(default="zh", min_length=2, max_length=20),
    base_language: str | None = Query(default=None, min_length=2, max_length=20),
    keys: str | None = Query(default=None, max_length=4000),
    conn: Connection = Depends(get_conn),
) -> UiResolveOut:
    requested = [key.strip() for key in keys.split(",")] if keys else None
    return service.resolve_ui(conn, language, base_language, requested)


@router.get("/api/v1/language/settings", response_model=LanguageSettingsOut)
def get_settings(
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    conn: Connection = Depends(get_conn),
) -> LanguageSettingsOut:
    auth = optional_auth(request, conn)
    return service.settings_out(conn, service.resolve_owner(auth, anonymous_id))


@router.put("/api/v1/language/settings", response_model=LanguageSettingsOut)
def update_settings(
    payload: LanguageSettingsUpdateIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> LanguageSettingsOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.update_settings(conn, payload, auth)


@router.post("/api/v1/language/switch", response_model=LanguageSettingsOut)
def switch_language(
    payload: LanguageSwitchIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> LanguageSettingsOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.switch_language(conn, payload, auth)


@router.get("/api/v1/language/content", response_model=LanguageContentOut)
def list_content(
    language: str = Query(default="en", min_length=2, max_length=20),
    content_type: ContentType | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    conn: Connection = Depends(get_conn),
) -> LanguageContentOut:
    return service.list_content(conn, language, content_type, limit)


@router.get("/api/v1/language/adapters", response_model=list[AssessmentAdapterOut])
def list_adapters(
    language: str | None = Query(default=None, min_length=2, max_length=20),
    conn: Connection = Depends(get_conn),
) -> list[AssessmentAdapterOut]:
    return service.list_adapters(conn, language)


@router.post("/api/v1/language/ui/missing", response_model=MissingKeyOut, status_code=201)
def report_missing_key(
    payload: MissingKeyIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> MissingKeyOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.record_missing_key(conn, payload, auth)
