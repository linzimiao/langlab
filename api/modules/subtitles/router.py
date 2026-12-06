"""Subtitles module HTTP surface.

The subtitle renderer is a support module: it depends on transcript.source,
language.pack and event.sink ports, never on the listening router.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.engine import Connection

from ...db import get_conn
from ...domains.common import enforce_csrf_if_authenticated, optional_auth
from ...platform.events import ActivityEventBatchIn, ActivityEventBatchOut
from ...platform.modules import ModuleContext
from ...research import service as research_service
from . import service
from .schemas import RenderDocument, RenderMode, RenderRequest


def build_router(context: ModuleContext) -> APIRouter:
    router = APIRouter(tags=["subtitles"])
    transcript = context.port("transcript.source")
    events = context.port("event.sink")

    @router.get("/api/v1/subtitles/capabilities")
    def subtitles_capabilities() -> dict:
        return service.capabilities()

    @router.post("/api/v1/subtitles/render", response_model=RenderDocument)
    def render_subtitles(payload: RenderRequest, conn: Connection = Depends(get_conn)) -> RenderDocument:
        return service.render(conn, payload, transcript)

    @router.get("/api/v1/subtitles/documents/by-source", response_model=RenderDocument)
    def render_by_source(
        source_module: str = Query(default="listening"),
        source_id: UUID = Query(...),
        mode: RenderMode = Query(default="faithful"),
        layers: str | None = Query(default=None, description="comma-separated layer ids"),
        conn: Connection = Depends(get_conn),
    ) -> RenderDocument:
        if source_module != "listening":
            from fastapi import HTTPException

            raise HTTPException(status_code=422, detail="only listening is supported in stage 2")
        parsed = [item.strip() for item in layers.split(",") if item.strip()] if layers else None
        request = RenderRequest(source_module="listening", source_id=source_id, mode=mode, layers=parsed)
        return service.render(conn, request, transcript)

    @router.post("/api/v1/subtitles/events", response_model=ActivityEventBatchOut, status_code=201)
    def ingest_subtitle_events(
        payload: ActivityEventBatchIn,
        request: Request,
        conn: Connection = Depends(get_conn),
    ) -> ActivityEventBatchOut:
        auth = optional_auth(request, conn)
        enforce_csrf_if_authenticated(request, auth)
        subject = research_service.resolve_subject(
            conn, auth, payload.anonymous_id, create=True
        )
        return events.append(
            conn,
            "subtitles",
            payload,
            research_id=subject["research_id"] if subject else None,
        )

    return router
