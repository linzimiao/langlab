"""HTTP surface of the speaking domain (phase 2 skeleton)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Connection

from ...db import get_conn
from ..common import capability
from . import service
from .schemas import SpeakingPromptOut

router = APIRouter(tags=["speaking"])

CAPABILITIES = capability(
    "speaking",
    status="skeleton",
    maturity="read-only",
    tables=["speaking.sessions", "core.pronunciation_events"],
    endpoints=["GET /api/v1/speaking/prompts"],
    features=[
        "shadowing prompts reuse verified sentence anchors",
        "pronunciation events schema ready for an ASR/scoring engine",
    ],
    next_steps=[
        "browser recording upload",
        "pronunciation scoring adapter and feedback rendering",
        "shadowing session lifecycle",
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
