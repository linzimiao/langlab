"""Persistent contextual hint state for the shared study shell.

API surface (mounted by the platform router):

    GET /api/v1/hints/state?module_id=&content_item_id=&anonymous_id=
    PUT /api/v1/hints/state

The frontend decides which short hint to show from local learning signals
(first visit, replay count, score, inactivity, error).  Only the durable part
is stored here: whether a hint was seen, dismissed or acted on, plus the
cooldown that prevents the same card from repeating too soon.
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

HintModule = Literal["listening", "reading", "speaking", "writing"]
HintStatus = Literal["seen", "dismissed", "acted"]


class HintStateIn(BaseModel):
    anonymous_id: UUID | None = None
    module_id: HintModule
    content_item_id: str = Field(min_length=1, max_length=120)
    hint_key: str = Field(min_length=2, max_length=60, pattern=r"^[a-z][a-z0-9_]+$")
    version: str = Field(default="v1", min_length=1, max_length=40)
    status: HintStatus
    cooldown_seconds: int = Field(default=0, ge=0, le=86_400)


class HintStateOut(BaseModel):
    module_id: HintModule
    content_item_id: str
    hint_key: str
    status: HintStatus
    version: str
    seen_count: int
    last_shown_at: datetime | None = None
    cooldown_until: datetime | None = None
    updated_at: datetime
    owner_type: Literal["user", "anonymous"]


class HintStateListOut(BaseModel):
    items: list[HintStateOut]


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


def list_states(
    conn: Connection,
    owner: _Owner,
    module_id: HintModule,
    content_item_id: str,
) -> HintStateListOut:
    condition, params = _where(owner)
    rows = conn.execute(
        text(
            "SELECT module_id, content_item_id, hint_key, status, version, "
            "seen_count, last_shown_at, cooldown_until, updated_at "
            f"FROM core.hint_states WHERE {condition} "
            "AND module_id = :module_id AND content_item_id = :content_item_id "
            "ORDER BY hint_key"
        ),
        {**params, "module_id": module_id, "content_item_id": content_item_id},
    ).mappings()
    return HintStateListOut(
        items=[HintStateOut(**row, owner_type=owner.kind) for row in rows]
    )


def put_state(conn: Connection, owner: _Owner, payload: HintStateIn) -> HintStateOut:
    condition, params = _where(owner)
    registry_id = content_item_uuid(
        conn, module=payload.module_id, kind="hint_content", source_id=payload.content_item_id
    )
    values = {
        **params,
        "module_id": payload.module_id,
        "content_item_id": payload.content_item_id,
        "hint_key": payload.hint_key,
        "version": payload.version,
        "status": payload.status,
        "cooldown_seconds": payload.cooldown_seconds,
        "content_item_uuid": registry_id,
    }
    row = conn.execute(
        text(
            "UPDATE core.hint_states SET "
            "content_item_uuid = :content_item_uuid, "
            "status = :status, version = :version, "
            "seen_count = seen_count + CASE WHEN :status = 'seen' THEN 1 ELSE 0 END, "
            "last_shown_at = CASE WHEN :status = 'seen' THEN now() ELSE last_shown_at END, "
            "cooldown_until = CASE WHEN :status = 'seen' "
            "THEN now() + (:cooldown_seconds * interval '1 second') ELSE NULL END, "
            "updated_at = now() "
            f"WHERE {condition} AND module_id = :module_id "
            "AND content_item_id = :content_item_id AND hint_key = :hint_key "
            "RETURNING module_id, content_item_id, hint_key, status, version, "
            "seen_count, last_shown_at, cooldown_until, updated_at"
        ),
        values,
    ).mappings().first()
    if row is None:
        row = conn.execute(
            text(
                "INSERT INTO core.hint_states "
                "(user_id, anonymous_id, module_id, content_item_id, content_item_uuid, "
                "hint_key, version, status, seen_count, last_shown_at, cooldown_until) "
                "VALUES (:user_id, :anonymous_id, :module_id, :content_item_id, "
                ":content_item_uuid, :hint_key, :version, :status, "
                "CASE WHEN :status = 'seen' THEN 1 ELSE 0 END, "
                "CASE WHEN :status = 'seen' THEN now() ELSE NULL END, "
                "CASE WHEN :status = 'seen' "
                "THEN now() + (:cooldown_seconds * interval '1 second') ELSE NULL END) "
                "RETURNING module_id, content_item_id, hint_key, status, version, "
                "seen_count, last_shown_at, cooldown_until, updated_at"
            ),
            {
                **values,
                "user_id": owner.user_id,
                "anonymous_id": owner.anonymous_id,
            },
        ).mappings().first()
    conn.commit()
    assert row is not None
    return HintStateOut(**row, owner_type=owner.kind)


def state_from_request(
    request: Request,
    conn: Connection,
    module_id: HintModule,
    content_item_id: str,
    anonymous_id: UUID | None,
) -> HintStateListOut:
    auth = optional_auth(request, conn)
    return list_states(conn, _owner(auth, anonymous_id), module_id, content_item_id)


def update_state(request: Request, conn: Connection, payload: HintStateIn) -> HintStateOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return put_state(conn, _owner(auth, payload.anonymous_id), payload)
