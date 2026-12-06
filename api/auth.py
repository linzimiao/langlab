"""Email magic-link authentication, sessions, CSRF and identity management.

Design summary (see docs/adr/0008-auth-identity-model.md):

* ``users.id`` is the immutable ownership key. Email/phone/OIDC identities and
  credentials are mutable bindings in ``user_identities`` / ``user_credentials``.
* Login uses a 32-byte random token stored only as SHA-256. Tokens are valid for
  15 minutes and consumed atomically.
* The browser receives an HttpOnly session cookie plus a readable CSRF cookie;
  unsafe methods must echo the CSRF value in ``X-CSRF-Token``.
* Protected resources always derive ``user_id`` from the session, never from a
  request body.
"""

from __future__ import annotations

import hmac
import html
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Lock
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.engine import Connection

from .auth_schemas import (
    AuthUserOut,
    IdentityOut,
    MagicLinkAccepted,
    MagicLinkRequest,
    MeOut,
    MessageOut,
    ProfileUpdate,
)
from .auth_utils import new_opaque_token, normalize_email, sha256_hex, utcnow
from .db import get_conn
from .email import build_email_adapter
from .security import RateLimiter
from .settings import settings

logger = logging.getLogger("langlab.auth")

SESSION_COOKIE = "langlab_session"
CSRF_COOKIE = "langlab_csrf"
SESSION_HEADER = "x-csrf-token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}

email_adapter = build_email_adapter(settings)
_email_limiter = RateLimiter(settings.magic_link_per_email_per_hour, window_seconds=3600)
_ip_limiter = RateLimiter(settings.magic_link_per_ip_per_hour, window_seconds=3600)
_limiter_lock = Lock()


def reset_auth_rate_limits() -> None:
    """Test helper; production restarts are the real reset boundary."""
    global _email_limiter, _ip_limiter
    with _limiter_lock:
        _email_limiter = RateLimiter(settings.magic_link_per_email_per_hour, window_seconds=3600)
        _ip_limiter = RateLimiter(settings.magic_link_per_ip_per_hour, window_seconds=3600)


@dataclass(frozen=True)
class AuthContext:
    user_id: UUID
    session_id: UUID
    csrf_token_hash: str
    expires_at: datetime
    email: str | None
    display_name: str


router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
pages = APIRouter(tags=["pages"])


def _client_ip(request: Request) -> str:
    client = request.client
    return client.host if client else "unknown"


def _user_agent(request: Request) -> str:
    return request.headers.get("user-agent", "")[:300]


def _one(conn: Connection, sql: str, params: dict | None = None) -> dict | None:
    row = conn.execute(text(sql), params or {}).first()
    return dict(row._mapping) if row else None


def _all(conn: Connection, sql: str, params: dict | None = None) -> list[dict]:
    return [dict(row._mapping) for row in conn.execute(text(sql), params or {})]


def _audit(
    conn: Connection,
    event_type: str,
    request: Request,
    *,
    user_id: UUID | None = None,
    identity_id: UUID | None = None,
    session_id: UUID | None = None,
    metadata: dict | None = None,
) -> None:
    conn.execute(
        text(
            """
            INSERT INTO auth_events
                (user_id, identity_id, session_id, event_type, ip_address, user_agent, metadata)
            VALUES (:uid, :iid, :sid, :event_type, :ip, :ua, CAST(:metadata AS jsonb))
            """
        ),
        {
            "uid": user_id,
            "iid": identity_id,
            "sid": session_id,
            "event_type": event_type,
            "ip": _client_ip(request),
            "ua": _user_agent(request),
            "metadata": json.dumps(metadata or {}, ensure_ascii=False),
        },
    )


def _find_or_create_identity(conn: Connection, email: str) -> tuple[UUID, UUID] | None:
    existing = _one(
        conn,
        """
        SELECT i.id AS identity_id, i.user_id
        FROM user_identities i JOIN users u ON u.id = i.user_id
        WHERE i.identity_type = 'email' AND i.identifier = :email
          AND i.revoked_at IS NULL AND u.deleted_at IS NULL
        """,
        {"email": email},
    )
    if existing:
        return existing["user_id"], existing["identity_id"]

    user = _one(
        conn,
        "SELECT id FROM users WHERE email = :email AND deleted_at IS NULL",
        {"email": email},
    )
    if user is None:
        conn.execute(
            text(
                """
                INSERT INTO users (email, display_name)
                VALUES (:email, :display_name)
                ON CONFLICT (email) DO NOTHING
                """
            ),
            {"email": email, "display_name": (email.split("@", 1)[0] or "Learner")[:80]},
        )
        user = _one(
            conn,
            "SELECT id FROM users WHERE email = :email AND deleted_at IS NULL",
            {"email": email},
        )
    if user is None:
        return None

    has_identity = _one(
        conn,
        "SELECT 1 AS present FROM user_identities WHERE user_id = :uid AND revoked_at IS NULL LIMIT 1",
        {"uid": user["id"]},
    )
    conn.execute(
        text(
            """
            INSERT INTO user_identities (user_id, identity_type, identifier, is_primary)
            VALUES (:uid, 'email', :email, :primary)
            ON CONFLICT (identity_type, identifier) WHERE revoked_at IS NULL DO NOTHING
            """
        ),
        {"uid": user["id"], "email": email, "primary": has_identity is None},
    )
    identity = _one(
        conn,
        """
        SELECT id, user_id FROM user_identities
        WHERE identity_type = 'email' AND identifier = :email AND revoked_at IS NULL
        """,
        {"email": email},
    )
    if identity is None:
        return None
    return identity["user_id"], identity["id"]


def _primary_identity(conn: Connection, user_id: UUID, *, verified_only: bool = False) -> dict | None:
    sql = """
        SELECT id, identity_type, identifier, is_primary, verified_at
        FROM user_identities
        WHERE user_id = :uid AND revoked_at IS NULL
    """
    if verified_only:
        sql += " AND verified_at IS NOT NULL"
    sql += " ORDER BY is_primary DESC, created_at LIMIT 1"
    return _one(conn, sql, {"uid": user_id})


def _sync_primary_email(conn: Connection, user_id: UUID) -> None:
    primary = _one(
        conn,
        """
        SELECT identifier FROM user_identities
        WHERE user_id = :uid AND identity_type = 'email' AND is_primary AND revoked_at IS NULL
        """,
        {"uid": user_id},
    )
    conn.execute(
        text("UPDATE users SET email = :email WHERE id = :uid"),
        {"email": primary["identifier"] if primary else None, "uid": user_id},
    )


def _session_payload(conn: Connection, auth: AuthContext) -> MeOut:
    user = _one(
        conn,
        "SELECT id, email, display_name, role, created_at FROM users WHERE id = :uid AND deleted_at IS NULL",
        {"uid": auth.user_id},
    )
    if user is None:
        raise HTTPException(status_code=401, detail="authentication required")
    identities = _all(
        conn,
        """
        SELECT id, identity_type, identifier, display_name, is_primary,
               verified_at, last_used_at, created_at
        FROM user_identities
        WHERE user_id = :uid AND revoked_at IS NULL
        ORDER BY is_primary DESC, created_at
        """,
        {"uid": auth.user_id},
    )
    return MeOut(
        user=AuthUserOut(**user),
        identities=[IdentityOut(**item) for item in identities],
        session_expires_at=auth.expires_at,
    )


def load_auth(request: Request, conn: Connection) -> AuthContext | None:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        return None
    row = _one(
        conn,
        """
        SELECT s.id AS session_id, s.user_id, s.csrf_token_hash, s.expires_at,
               u.email, u.display_name
        FROM sessions s JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = :token_hash AND s.revoked_at IS NULL
          AND s.expires_at > now() AND u.deleted_at IS NULL
        """,
        {"token_hash": sha256_hex(raw)},
    )
    if row is None:
        return None
    return AuthContext(**row)


def require_auth(request: Request, conn: Connection = Depends(get_conn)) -> AuthContext:
    auth = load_auth(request, conn)
    if auth is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return auth


def require_csrf(request: Request, auth: AuthContext = Depends(require_auth)) -> AuthContext:
    if request.method in SAFE_METHODS:
        return auth
    supplied = request.headers.get(SESSION_HEADER, "")
    if not supplied or not hmac.compare_digest(sha256_hex(supplied), auth.csrf_token_hash):
        raise HTTPException(status_code=403, detail="csrf token missing or invalid")
    return auth


def _set_session_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    max_age = settings.session_ttl_days * 86_400
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=max_age,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=settings.cookie_secure)
    response.delete_cookie(CSRF_COOKIE, path="/", secure=settings.cookie_secure)


@router.post("/magic-link/request", response_model=MagicLinkAccepted, status_code=202)
def request_magic_link(
    payload: MagicLinkRequest,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> MagicLinkAccepted:
    email = normalize_email(payload.email)
    ip = _client_ip(request)
    email_allowed, email_retry = _email_limiter.allow(email)
    ip_allowed, ip_retry = _ip_limiter.allow(ip)
    if not (email_allowed and ip_allowed):
        _audit(
            conn,
            "rate_limited",
            request,
            metadata={"scope": "magic_link", "email_sha256": sha256_hex(email)[:16]},
        )
        conn.commit()
        retry = max(email_retry, ip_retry, 1)
        raise HTTPException(
            status_code=429,
            detail="too many magic link requests",
            headers={"Retry-After": str(retry)},
        )

    created = _find_or_create_identity(conn, email)
    if created is None:
        # Deleted/disabled account: keep the response indistinguishable.
        _audit(conn, "magic_link_requested", request, metadata={"delivered": False})
        conn.commit()
        return MagicLinkAccepted(message="如果该邮箱可用，登录链接已发送。")

    user_id, identity_id = created
    token = new_opaque_token()
    expires = utcnow() + timedelta(minutes=settings.magic_link_ttl_minutes)
    conn.execute(
        text(
            "UPDATE magic_link_tokens SET used_at = now() "
            "WHERE identity_id = :iid AND used_at IS NULL"
        ),
        {"iid": identity_id},
    )
    conn.execute(
        text(
            """
            INSERT INTO magic_link_tokens
                (user_id, identity_id, token_hash, requested_ip, user_agent, expires_at)
            VALUES (:uid, :iid, :token_hash, :ip, :ua, :expires_at)
            """
        ),
        {
            "uid": user_id,
            "iid": identity_id,
            "token_hash": sha256_hex(token),
            "ip": ip,
            "ua": _user_agent(request),
            "expires_at": expires,
        },
    )
    _audit(conn, "magic_link_requested", request, user_id=user_id, identity_id=identity_id)
    conn.commit()

    link = (
        f"{settings.app_base_url}/api/v1/auth/magic-link/verify"
        f"?token={quote(token, safe='')}"
    )
    try:
        email_adapter.send_magic_link(email, link, settings.magic_link_ttl_minutes)
    except Exception:
        logger.exception("magic-link delivery failed")
        _audit(conn, "email_delivery_failed", request, user_id=user_id, identity_id=identity_id)
        conn.commit()
    return MagicLinkAccepted(message="如果该邮箱可用，登录链接已发送。")


@router.get("/magic-link/verify", status_code=303)
def verify_magic_link(
    request: Request,
    token: str = Query(min_length=20, max_length=200),
    conn: Connection = Depends(get_conn),
) -> RedirectResponse:
    token_hash = sha256_hex(token)
    row = _one(
        conn,
        """
        SELECT t.id AS token_id, t.user_id, t.identity_id
        FROM magic_link_tokens t
        JOIN user_identities i ON i.id = t.identity_id
        JOIN users u ON u.id = t.user_id
        WHERE t.token_hash = :token_hash AND t.used_at IS NULL
          AND t.expires_at > now() AND i.revoked_at IS NULL AND u.deleted_at IS NULL
        """,
        {"token_hash": token_hash},
    )
    if row is None:
        _audit(conn, "magic_link_failed", request, metadata={"reason": "invalid_or_expired"})
        conn.commit()
        raise HTTPException(status_code=400, detail="invalid or expired magic link")

    consumed = conn.execute(
        text(
            """
            UPDATE magic_link_tokens SET used_at = now()
            WHERE id = :tid AND used_at IS NULL AND expires_at > now()
            RETURNING id
            """
        ),
        {"tid": row["token_id"]},
    ).first()
    if consumed is None:
        conn.rollback()
        _audit(conn, "magic_link_failed", request, metadata={"reason": "already_used"})
        conn.commit()
        raise HTTPException(status_code=400, detail="invalid or expired magic link")

    session_token = new_opaque_token()
    csrf_token = new_opaque_token()
    expires_at = utcnow() + timedelta(days=settings.session_ttl_days)
    session = conn.execute(
        text(
            """
            INSERT INTO sessions
                (user_id, token_hash, csrf_token_hash, ip_address, user_agent, expires_at)
            VALUES (:uid, :token_hash, :csrf_hash, :ip, :ua, :expires_at)
            RETURNING id
            """
        ),
        {
            "uid": row["user_id"],
            "token_hash": sha256_hex(session_token),
            "csrf_hash": sha256_hex(csrf_token),
            "ip": _client_ip(request),
            "ua": _user_agent(request),
            "expires_at": expires_at,
        },
    ).mappings().first()
    conn.execute(
        text(
            """
            UPDATE user_identities
            SET verified_at = COALESCE(verified_at, now()), last_used_at = now()
            WHERE id = :iid
            """
        ),
        {"iid": row["identity_id"]},
    )
    _audit(
        conn,
        "magic_link_verified",
        request,
        user_id=row["user_id"],
        identity_id=row["identity_id"],
        session_id=session["id"],
    )
    _audit(
        conn,
        "session_created",
        request,
        user_id=row["user_id"],
        identity_id=row["identity_id"],
        session_id=session["id"],
    )
    conn.commit()

    response = RedirectResponse(url="/account", status_code=303)
    _set_session_cookies(response, session_token, csrf_token)
    return response


@router.post("/logout", response_model=MessageOut)
def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_csrf),
    conn: Connection = Depends(get_conn),
) -> MessageOut:
    conn.execute(
        text("UPDATE sessions SET revoked_at = now() WHERE id = :sid AND revoked_at IS NULL"),
        {"sid": auth.session_id},
    )
    _audit(conn, "session_revoked", request, user_id=auth.user_id, session_id=auth.session_id)
    conn.commit()
    _clear_session_cookies(response)
    return MessageOut(status="ok", message="已退出登录。")


@router.get("/me", response_model=MeOut)
def me(
    auth: AuthContext = Depends(require_auth),
    conn: Connection = Depends(get_conn),
) -> MeOut:
    return _session_payload(conn, auth)


@router.patch("/me", response_model=MeOut)
def update_profile(
    payload: ProfileUpdate,
    request: Request,
    auth: AuthContext = Depends(require_csrf),
    conn: Connection = Depends(get_conn),
) -> MeOut:
    conn.execute(
        text("UPDATE users SET display_name = :name WHERE id = :uid"),
        {"name": payload.display_name, "uid": auth.user_id},
    )
    _audit(conn, "profile_updated", request, user_id=auth.user_id)
    conn.commit()
    refreshed = AuthContext(
        user_id=auth.user_id,
        session_id=auth.session_id,
        csrf_token_hash=auth.csrf_token_hash,
        expires_at=auth.expires_at,
        email=auth.email,
        display_name=payload.display_name,
    )
    return _session_payload(conn, refreshed)


@router.post("/identities/{identity_id}/primary", response_model=IdentityOut)
def set_primary_identity(
    identity_id: UUID,
    request: Request,
    auth: AuthContext = Depends(require_csrf),
    conn: Connection = Depends(get_conn),
) -> IdentityOut:
    conn.execute(text("SELECT id FROM users WHERE id = :uid FOR UPDATE"), {"uid": auth.user_id})
    identity = _one(
        conn,
        """
        SELECT id, identity_type, identifier, verified_at
        FROM user_identities
        WHERE id = :iid AND user_id = :uid AND revoked_at IS NULL
        """,
        {"iid": identity_id, "uid": auth.user_id},
    )
    if identity is None:
        raise HTTPException(status_code=404, detail="identity not found")
    if identity["verified_at"] is None:
        raise HTTPException(status_code=409, detail="cannot make an unverified identity primary")

    conn.execute(
        text(
            "UPDATE user_identities SET is_primary = false "
            "WHERE user_id = :uid AND is_primary AND revoked_at IS NULL"
        ),
        {"uid": auth.user_id},
    )
    conn.execute(
        text("UPDATE user_identities SET is_primary = true WHERE id = :iid"),
        {"iid": identity_id},
    )
    _sync_primary_email(conn, auth.user_id)
    _audit(
        conn,
        "primary_identity_changed",
        request,
        user_id=auth.user_id,
        identity_id=identity_id,
        metadata={"type": identity["identity_type"]},
    )
    conn.commit()
    updated = _one(
        conn,
        """
        SELECT id, identity_type, identifier, display_name, is_primary,
               verified_at, last_used_at, created_at
        FROM user_identities WHERE id = :iid
        """,
        {"iid": identity_id},
    )
    return IdentityOut(**updated)


@router.delete("/identities/{identity_id}", response_model=MessageOut)
def delete_identity(
    identity_id: UUID,
    request: Request,
    auth: AuthContext = Depends(require_csrf),
    conn: Connection = Depends(get_conn),
) -> MessageOut:
    conn.execute(text("SELECT id FROM users WHERE id = :uid FOR UPDATE"), {"uid": auth.user_id})
    identity = _one(
        conn,
        """
        SELECT id, identity_type, identifier, is_primary
        FROM user_identities
        WHERE id = :iid AND user_id = :uid AND revoked_at IS NULL
        """,
        {"iid": identity_id, "uid": auth.user_id},
    )
    if identity is None:
        raise HTTPException(status_code=404, detail="identity not found")

    methods = _one(
        conn,
        """
        SELECT
          (SELECT count(*) FROM user_identities
            WHERE user_id = :uid AND revoked_at IS NULL) AS identities,
          (SELECT count(*) FROM user_credentials
            WHERE user_id = :uid AND revoked_at IS NULL) AS credentials
        """,
        {"uid": auth.user_id},
    )
    if methods["identities"] + methods["credentials"] <= 1:
        raise HTTPException(status_code=409, detail="cannot remove the last login method")

    conn.execute(
        text(
            "UPDATE user_identities SET revoked_at = now(), is_primary = false, updated_at = now() "
            "WHERE id = :iid"
        ),
        {"iid": identity_id},
    )
    if identity["is_primary"]:
        next_identity = _primary_identity(conn, auth.user_id, verified_only=True)
        if next_identity is not None:
            conn.execute(
                text("UPDATE user_identities SET is_primary = true WHERE id = :iid"),
                {"iid": next_identity["id"]},
            )
    _sync_primary_email(conn, auth.user_id)
    _audit(
        conn,
        "identity_unlinked",
        request,
        user_id=auth.user_id,
        identity_id=identity_id,
        metadata={"type": identity["identity_type"], "identifier": identity["identifier"]},
    )
    conn.commit()
    return MessageOut(status="ok", message="已解绑该登录方式。")


@pages.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request, conn: Connection = Depends(get_conn)) -> HTMLResponse:
    if load_auth(request, conn) is not None:
        return RedirectResponse(url="/account", status_code=303)
    page = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; form-action 'self'; base-uri 'none'">
<link rel="icon" href="data:,">
<title>登录 · LangLab</title>
<style>
:root{color-scheme:light}body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f5f7fa;color:#17202a}
main{max-width:440px;margin:8vh auto;background:#fff;border:1px solid #dde3ea;border-radius:14px;padding:32px;box-shadow:0 10px 30px rgba(20,40,70,.06)}
h1{font-size:24px;margin:0 0 8px}p{line-height:1.65;color:#4a5766}label{display:block;font-weight:600;margin:22px 0 8px}
input{width:100%;box-sizing:border-box;padding:12px;border:1px solid #c7d0da;border-radius:8px;font-size:16px}
button{width:100%;margin-top:16px;padding:12px;border:0;border-radius:8px;background:#0f6b57;color:#fff;font-size:16px;font-weight:600;cursor:pointer}
button:disabled{opacity:.6;cursor:wait}#msg{min-height:24px;font-size:14px}#msg.error{color:#a33}#msg.ok{color:#0f6b57}
a{color:#0f6b57}</style>
</head>
<body><main>
<h1>登录 LangLab</h1>
<p>输入邮箱，我们会发送一封含一次性登录链接的邮件。链接 15 分钟内有效，仅可使用一次。</p>
<form id="login-form" novalidate>
<label for="email">邮箱</label>
<input id="email" name="email" type="email" autocomplete="email" required placeholder="you@example.com">
<button type="submit">发送登录链接</button>
</form>
<p id="msg" role="status" aria-live="polite"></p>
<p><a href="/">返回首页</a></p>
</main>
<script>
const form=document.getElementById('login-form'),msg=document.getElementById('msg'),button=form.querySelector('button');
form.addEventListener('submit',async(event)=>{
  event.preventDefault();msg.className='';msg.textContent='';button.disabled=true;
  try{
    const response=await fetch('/api/v1/auth/magic-link/request',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({email:document.getElementById('email').value})});
    if(response.status===202){msg.className='ok';msg.textContent='如果该邮箱可用，登录链接已发送。请检查收件箱（本地开发见 logs/magic_links.log）。';form.reset();}
    else if(response.status===429){msg.className='error';msg.textContent='请求过于频繁，请稍后再试。';}
    else{msg.className='error';msg.textContent='请求失败，请检查邮箱格式。';}
  }catch(_){msg.className='error';msg.textContent='网络错误，请稍后再试。';}
  finally{button.disabled=false;}
});
</script>
</body></html>"""
    response = HTMLResponse(page)
    response.headers["cache-control"] = "no-store"
    return response


@pages.get("/account", response_class=HTMLResponse, include_in_schema=False)
def account_page(request: Request, conn: Connection = Depends(get_conn)) -> HTMLResponse:
    auth = load_auth(request, conn)
    if auth is None:
        return RedirectResponse(url="/login", status_code=303)
    payload = _session_payload(conn, auth)
    can_unbind = len(payload.identities) > 1
    rows = []
    for identity in payload.identities:
        primary = (
            '<span class="badge">主身份</span>'
            if identity.is_primary
            else f'<button class="link" data-primary="{identity.id}">设为主身份</button>'
        )
        verified = "已验证" if identity.verified_at else "待验证"
        unbind = (
            f'<button class="danger" data-unbind="{identity.id}">解绑</button>'
            if can_unbind
            else '<button class="danger" disabled title="至少保留一种登录方式">不可解绑</button>'
        )
        rows.append(
            "<tr>"
            f"<td>{html.escape(identity.identity_type)}</td>"
            f"<td>{html.escape(identity.identifier)}</td>"
            f"<td>{verified}</td><td>{primary}</td>"
            f"<td>{unbind}</td>"
            "</tr>"
        )
    email = html.escape(payload.user.email or "—")
    display = html.escape(payload.user.display_name)
    expires = payload.session_expires_at.strftime("%Y-%m-%d %H:%M UTC")
    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; form-action 'self'; base-uri 'none'">
<link rel="icon" href="data:,">
<title>我的账号 · LangLab</title>
<style>
:root{{color-scheme:light}}body{{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f5f7fa;color:#17202a}}
main{{max-width:820px;margin:6vh auto;background:#fff;border:1px solid #dde3ea;border-radius:14px;padding:32px}}
h1{{font-size:24px;margin:0 0 6px}}h2{{font-size:18px;margin:28px 0 12px}}.muted{{color:#5d6b7a}}
table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{text-align:left;padding:10px;border-bottom:1px solid #e6ebf1}}
button{{border:0;border-radius:7px;padding:8px 12px;cursor:pointer;font-size:14px}}button.link{{background:#e7f2ee;color:#0f6b57}}button.danger{{background:#fbe9e7;color:#a33}}button:disabled{{opacity:.5;cursor:not-allowed}}
button.primary{{background:#0f6b57;color:#fff}}.badge{{display:inline-block;background:#e7f2ee;color:#0f6b57;border-radius:999px;padding:4px 9px;font-size:12px}}
.row{{display:flex;justify-content:space-between;align-items:center;gap:16px}}.msg{{min-height:22px;font-size:14px;color:#0f6b57}}.msg.error{{color:#a33}}
code{{background:#f3f5f8;padding:2px 6px;border-radius:5px}}</style>
</head>
<body><main>
<div class="row"><div><h1>我的账号</h1><p class="muted">{display} · {email}</p></div><button id="logout" class="primary">退出登录</button></div>
<h2>登录方式</h2>
<table><thead><tr><th>类型</th><th>标识</th><th>验证</th><th>主身份</th><th></th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p class="muted">至少保留一种登录方式；解绑不影响 <code>user_id</code> 与既有学习记录。会话到期：{expires}。</p>
<h2>账户说明</h2>
<p class="muted">当前为邀请内测前的本地版本。昵称、邮箱与 OIDC 绑定都可变更，但系统 <code>user_id</code> 不变。问题请联系项目负责人。</p>
<p class="msg" id="msg" role="status" aria-live="polite"></p>
<p><a href="/">返回首页</a></p>
</main>
<script>
function csrf(){{
  const parts=document.cookie.split(';').map(v=>v.trim());
  const found=parts.find(v=>v.startsWith('langlab_csrf='));
  return found?decodeURIComponent(found.slice('langlab_csrf='.length)):'';
}}
const msg=document.getElementById('msg');
async function call(method,url,body){{
  msg.className='msg';msg.textContent='';
  const response=await fetch(url,{{method,credentials:'same-origin',headers:{{'content-type':'application/json','x-csrf-token':csrf()}},body:body?JSON.stringify(body):undefined}});
  if(!response.ok){{
    const data=await response.json().catch(()=>({{}}));
    msg.className='msg error';msg.textContent=(data.error&&data.error.message)||'操作失败';return;
  }}
  window.location.reload();
}}
document.getElementById('logout').addEventListener('click',()=>call('POST','/api/v1/auth/logout'));
document.querySelectorAll('[data-primary]').forEach(button=>button.addEventListener('click',()=>call('POST',`/api/v1/auth/identities/${{button.dataset.primary}}/primary`)));
document.querySelectorAll('[data-unbind]').forEach(button=>button.addEventListener('click',()=>{{
  if(confirm('确认解绑该登录方式？')) call('DELETE',`/api/v1/auth/identities/${{button.dataset.unbind}}`);
}}));
</script>
</body></html>"""
    response = HTMLResponse(page)
    response.headers["cache-control"] = "no-store"
    return response
