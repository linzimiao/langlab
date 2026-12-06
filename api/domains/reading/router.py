"""HTTP surface of the reading domain (phase 2 skeleton)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Connection

from ...db import get_conn
from ..common import capability
from . import service
from .schemas import PassageOut

router = APIRouter(tags=["reading"])

CAPABILITIES = capability(
    "reading",
    status="skeleton",
    maturity="read-only",
    tables=["reading.passages", "reading.sessions"],
    endpoints=["GET /api/v1/reading/passages"],
    features=[
        "editorial passages can reuse a listening segment as source",
        "reading sessions table records WPM and comprehension",
    ],
    next_steps=[
        "passage authoring workflow with CEFR levels",
        "timed reading + comprehension checks",
    ],
)


@router.get("/api/v1/reading/capabilities")
def reading_capabilities() -> dict:
    return CAPABILITIES


@router.get("/api/v1/reading/passages", response_model=list[PassageOut])
def list_passages(
    limit: int = Query(default=20, ge=1, le=100),
    conn: Connection = Depends(get_conn),
) -> list[PassageOut]:
    return service.list_passages(conn, limit)
