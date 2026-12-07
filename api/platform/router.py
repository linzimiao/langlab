"""Platform endpoints: module manifest and language packs."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.engine import Connection

from ..db import get_conn
from . import hints, onboarding
from .languages import language_packs
from .modules import ModuleContext, ModuleRegistry

router = APIRouter(tags=["platform"])


def build_platform_router(registry: ModuleRegistry, context: ModuleContext) -> APIRouter:
    @router.get("/api/v1/modules")
    def list_modules() -> dict:
        return registry.manifest(context)

    @router.get("/api/v1/modules/{module_id}")
    def get_module(module_id: str) -> dict:
        manifest = registry.manifest(context)
        module = next((item for item in manifest["modules"] if item["id"] == module_id), None)
        if module is None:
            raise HTTPException(status_code=404, detail="module not found")
        return module

    @router.get("/api/v1/languages")
    def list_languages() -> dict:
        return {"languages": language_packs.list_languages()}

    @router.get("/api/v1/languages/{tag}/pack")
    def get_language_pack(tag: str) -> dict:
        pack = language_packs.manifest(tag)
        if pack is None:
            raise HTTPException(status_code=404, detail="language pack not found")
        return pack

    @router.get("/api/v1/languages/{tag}/ui")
    def get_language_ui(tag: str) -> dict:
        if language_packs.get(tag) is None:
            raise HTTPException(status_code=404, detail="language pack not found")
        return {"tag": tag, "messages": dict(language_packs.messages(tag))}

    @router.get(
        "/api/v1/onboarding/state",
        response_model=onboarding.OnboardingStateOut,
    )
    def get_onboarding_state(
        request: Request,
        module_id: onboarding.OnboardingModule = Query(),
        content_item_id: str = Query(min_length=1, max_length=120),
        anonymous_id: UUID | None = Query(default=None),
        conn: Connection = Depends(get_conn),
    ) -> onboarding.OnboardingStateOut:
        return onboarding.state_from_request(
            request, conn, module_id, content_item_id, anonymous_id
        )

    @router.put(
        "/api/v1/onboarding/state",
        response_model=onboarding.OnboardingStateOut,
    )
    def put_onboarding_state(
        payload: onboarding.OnboardingStateIn,
        request: Request,
        conn: Connection = Depends(get_conn),
    ) -> onboarding.OnboardingStateOut:
        return onboarding.update_state(request, conn, payload)

    @router.get(
        "/api/v1/hints/state",
        response_model=hints.HintStateListOut,
    )
    def get_hint_states(
        request: Request,
        module_id: hints.HintModule = Query(),
        content_item_id: str = Query(min_length=1, max_length=120),
        anonymous_id: UUID | None = Query(default=None),
        conn: Connection = Depends(get_conn),
    ) -> hints.HintStateListOut:
        return hints.state_from_request(
            request, conn, module_id, content_item_id, anonymous_id
        )

    @router.put(
        "/api/v1/hints/state",
        response_model=hints.HintStateOut,
    )
    def put_hint_state(
        payload: hints.HintStateIn,
        request: Request,
        conn: Connection = Depends(get_conn),
    ) -> hints.HintStateOut:
        return hints.update_state(request, conn, payload)

    return router
