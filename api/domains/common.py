"""Small cross-domain HTTP helpers.

This module is intentionally narrower than a framework: optional authentication
for anonymous-first listening telemetry, CSRF enforcement when a session cookie
is present, and a shared capability envelope.
"""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy.engine import Connection

from ..auth import SESSION_HEADER, AuthContext, load_auth
from ..auth_utils import sha256_hex


def optional_auth(request: Request, conn: Connection) -> AuthContext | None:
    """Return the session user when present; anonymous requests get ``None``."""

    return load_auth(request, conn)


def enforce_csrf_if_authenticated(request: Request, auth: AuthContext | None) -> None:
    """Cookie-authenticated unsafe requests must echo the CSRF token.

    Anonymous listening events do not use cookies, so they have no CSRF surface;
    they are still protected by the global rate limit, body cap and schema
    validation.
    """

    if auth is None:
        return
    supplied = request.headers.get(SESSION_HEADER, "")
    if not supplied or not hmac.compare_digest(sha256_hex(supplied), auth.csrf_token_hash):
        raise HTTPException(status_code=403, detail="csrf token missing or invalid")


def capability(
    domain: str,
    *,
    status: str,
    maturity: str,
    tables: list[str],
    endpoints: list[str],
    features: list[str],
    next_steps: list[str],
) -> dict[str, Any]:
    return {
        "domain": domain,
        "status": status,
        "maturity": maturity,
        "tables": tables,
        "endpoints": endpoints,
        "features": features,
        "next_steps": next_steps,
    }


def media_url(uri: str, object_key: str, prefix: str = "/media/demo/seg01") -> str:
    """Map a local object-store URI to the demo static path.

    Production deployments should switch this to signed object-store URLs. For
    the local MVP the media directory is a copy of the registered Segment 01
    audio plus an explicitly temporary video preview.
    """

    if uri.startswith(("http://", "https://")):
        return uri
    name = object_key.rsplit("/", 1)[-1] or uri.rsplit("/", 1)[-1]
    return f"{prefix}/{name}"
