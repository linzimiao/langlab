"""Resource-level ownership for anonymous-first module sessions.

Writing and guidance sessions are addressed by UUID but their owner is either a
logged-in ``user_id`` or an ``anonymous_id`` minted by the browser.  This module
keeps the proof of anonymous ownership on the client: a bounded, HttpOnly
cookie lists the anonymous IDs used by this browser.  API clients that do not
keep cookies may send ``X-Anonymous-Id`` or ``?anonymous_id=`` instead.

Every mismatch is reported as 404 so a caller cannot distinguish "not yours"
from "does not exist".
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, Request, Response

from ..auth import AuthContext
from ..settings import settings

ANONYMOUS_COOKIE = "langlab_anon"
ANONYMOUS_HEADER = "x-anonymous-id"
MAX_ANONYMOUS_IDS = 20
ANONYMOUS_COOKIE_MAX_AGE = 30 * 86_400


@dataclass(frozen=True)
class OwnerContext:
    user_id: UUID | None
    anonymous_ids: frozenset[str]


def _normalized(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(UUID(value))
    except ValueError:
        return None


def _cookie_ids(request: Request) -> list[str]:
    raw = request.cookies.get(ANONYMOUS_COOKIE, "")
    candidates = raw.split(",") if raw else []
    return [item for item in (_normalized(value.strip()) for value in candidates) if item]


def owner_from_request(request: Request, auth: AuthContext | None) -> OwnerContext:
    ids = _cookie_ids(request)
    header = _normalized(request.headers.get(ANONYMOUS_HEADER))
    query = _normalized(request.query_params.get("anonymous_id"))
    if header:
        ids.append(header)
    if query:
        ids.append(query)
    return OwnerContext(
        user_id=auth.user_id if auth else None,
        anonymous_ids=frozenset(ids[-MAX_ANONYMOUS_IDS:]),
    )


def require_session_owner(session: dict, owner: OwnerContext, *, detail: str) -> None:
    user_id = session.get("user_id")
    if user_id is not None:
        if owner.user_id is None or str(owner.user_id) != str(user_id):
            raise HTTPException(status_code=404, detail=detail)
        return
    anonymous_id = session.get("anonymous_id")
    if anonymous_id is None or str(anonymous_id) not in owner.anonymous_ids:
        raise HTTPException(status_code=404, detail=detail)


def remember_anonymous(response: Response, request: Request, anonymous_id: UUID | None) -> None:
    if anonymous_id is None:
        return
    value = str(anonymous_id)
    ids = [item for item in _cookie_ids(request) if item != value]
    ids.append(value)
    ids = ids[-MAX_ANONYMOUS_IDS:]
    response.set_cookie(
        ANONYMOUS_COOKIE,
        ",".join(ids),
        max_age=ANONYMOUS_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
