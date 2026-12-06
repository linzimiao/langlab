"""HTTP surface of the writing domain (phase 2 skeleton)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Connection

from ...db import get_conn
from ..common import capability
from . import service
from .schemas import WritingPromptOut

router = APIRouter(tags=["writing"])

CAPABILITIES = capability(
    "writing",
    status="skeleton",
    maturity="read-only",
    tables=["writing.prompts", "writing.submissions"],
    endpoints=["GET /api/v1/writing/prompts"],
    features=[
        "prompts carry a rubric and can point back to a source segment",
        "submissions table supports draft/submitted/reviewed states",
    ],
    next_steps=[
        "submission endpoint with word-count and rubric feedback",
        "LLM feedback adapter with human review queue",
    ],
)


@router.get("/api/v1/writing/capabilities")
def writing_capabilities() -> dict:
    return CAPABILITIES


@router.get("/api/v1/writing/prompts", response_model=list[WritingPromptOut])
def list_prompts(
    limit: int = Query(default=20, ge=1, le=100),
    conn: Connection = Depends(get_conn),
) -> list[WritingPromptOut]:
    return service.list_prompts(conn, limit)
