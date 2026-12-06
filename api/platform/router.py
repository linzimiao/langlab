"""Platform endpoints: module manifest and language packs."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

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

    return router
