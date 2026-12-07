"""Per-learner onboarding state for the shared study layout.

The guide is shown once per owner (session user or anonymous UUID), module and
content item.  This is deliberately separate from listening/reading/speaking/
writing business tables: it is a shell-level preference, not learning data.

API surface (mounted by the platform router):

    GET /api/v1/onboarding/state?module_id=&content_item_id=&anonymous_id=
    PUT /api/v1/onboarding/state
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import AuthContext
from ..domains.common import enforce_csrf_if_authenticated, optional_auth
from .content_registry import content_item_uuid

OnboardingModule = Literal["listening", "reading", "speaking", "writing"]
OnboardingStatus = Literal["completed", "skipped"]


class OnboardingStateIn(BaseModel):
    anonymous_id: UUID | None = None
    module_id: OnboardingModule
    content_item_id: str = Field(min_length=1, max_length=120)
    status: OnboardingStatus
    version: str = Field(default="v1", min_length=1, max_length=40)


class OnboardingStateOut(BaseModel):
    module_id: OnboardingModule
    content_item_id: str
    status: OnboardingStatus | None = None
    version: str | None = None
    owner_type: Literal["user", "anonymous"]
    updated_at: datetime | None = None


class _Owner(BaseModel):
    user_id: UUID | None = None
    anonymous_id: UUID | None = None

    @property
    def kind(self) -> Literal["user", "anonymous"]:
        return "user" if self.user_id else "anonymous"


def _owner(auth: AuthContext | None, anonymous_id: UUID | None) -> _Owner:
    if auth is not None:
        return _Owner(user_id=auth.user_id)
    if anonymous_id is not None:
        return _Owner(anonymous_id=anonymous_id)
    raise HTTPException(status_code=400, detail="anonymous_id or session required")


def _where(owner: _Owner) -> tuple[str, dict[str, UUID]]:
    if owner.user_id is not None:
        return "user_id = :owner_id", {"owner_id": owner.user_id}
    assert owner.anonymous_id is not None
    return "anonymous_id = :owner_id", {"owner_id": owner.anonymous_id}


def get_state(
    conn: Connection,
    owner: _Owner,
    module_id: OnboardingModule,
    content_item_id: str,
) -> OnboardingStateOut:
    condition, params = _where(owner)
    row = conn.execute(
        text(
            "SELECT module_id, content_item_id, status, version, updated_at "
            f"FROM core.onboarding_states WHERE {condition} "
            "AND module_id = :module_id AND content_item_id = :content_item_id"
        ),
        {
            **params,
            "module_id": module_id,
            "content_item_id": content_item_id,
        },
    ).mappings().first()
    if row is None:
        return OnboardingStateOut(
            module_id=module_id,
            content_item_id=content_item_id,
            owner_type=owner.kind,
        )
    return OnboardingStateOut(**row, owner_type=owner.kind)


def put_state(
    conn: Connection,
    owner: _Owner,
    payload: OnboardingStateIn,
) -> OnboardingStateOut:
    condition, params = _where(owner)
    registry_id = content_item_uuid(
        conn, module=payload.module_id, kind="onboarding_content", source_id=payload.content_item_id
    )
    row = conn.execute(
        text(
            "UPDATE core.onboarding_states "
            "SET content_item_uuid = :content_item_uuid, "
            "status = :status, version = :version, updated_at = now() "
            f"WHERE {condition} AND module_id = :module_id "
            "AND content_item_id = :content_item_id "
            "RETURNING module_id, content_item_id, status, version, updated_at"
        ),
        {
            **params,
            "module_id": payload.module_id,
            "content_item_id": payload.content_item_id,
            "content_item_uuid": registry_id,
            "status": payload.status,
            "version": payload.version,
        },
    ).mappings().first()
    if row is None:
        row = conn.execute(
            text(
                "INSERT INTO core.onboarding_states "
                "(user_id, anonymous_id, module_id, content_item_id, content_item_uuid, "
                "status, version) "
                "VALUES (:user_id, :anonymous_id, :module_id, :content_item_id, "
                ":content_item_uuid, :status, :version) "
                "RETURNING module_id, content_item_id, status, version, updated_at"
            ),
            {
                "user_id": owner.user_id,
                "anonymous_id": owner.anonymous_id,
                "module_id": payload.module_id,
                "content_item_id": payload.content_item_id,
                "content_item_uuid": registry_id,
                "status": payload.status,
                "version": payload.version,
            },
        ).mappings().first()
    conn.commit()
    assert row is not None
    return OnboardingStateOut(**row, owner_type=owner.kind)


def state_from_request(
    request: Request,
    conn: Connection,
    module_id: OnboardingModule,
    content_item_id: str,
    anonymous_id: UUID | None,
) -> OnboardingStateOut:
    auth = optional_auth(request, conn)
    return get_state(conn, _owner(auth, anonymous_id), module_id, content_item_id)


def update_state(request: Request, conn: Connection, payload: OnboardingStateIn) -> OnboardingStateOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return put_state(conn, _owner(auth, payload.anonymous_id), payload)
