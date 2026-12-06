"""Email magic-link authentication, sessions, CSRF and identity isolation."""

from __future__ import annotations

from dataclasses import replace
from urllib.parse import urlparse
from uuid import uuid4

import pytest
from api import auth as auth_module
from api.auth_utils import sha256_hex
from api.security import RateLimiter
from api.settings import settings
from fastapi import Response
from fastapi.testclient import TestClient
from sqlalchemy import text

pytestmark = pytest.mark.api


def _path(link: str) -> str:
    parsed = urlparse(link)
    return parsed.path + (f"?{parsed.query}" if parsed.query else "")


def _insert_identity(
    engine,
    user_id: str,
    identifier: str,
    *,
    identity_type: str = "email",
    verified: bool = True,
) -> str:
    with engine.begin() as connection:
        return str(
            connection.execute(
                text(
                    """
                    INSERT INTO user_identities
                        (user_id, identity_type, identifier, verified_at)
                    VALUES (:uid, :kind, :identifier, CASE WHEN :verified THEN now() ELSE NULL END)
                    RETURNING id
                    """
                ),
                {
                    "uid": user_id,
                    "kind": identity_type,
                    "identifier": identifier,
                    "verified": verified,
                },
            ).scalar_one()
        )


def _delete_user(engine, user_id: str) -> None:
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})


def _user_id_for_email(engine, email: str) -> str | None:
    with engine.connect() as connection:
        value = connection.execute(
            text("SELECT id FROM users WHERE email = :email"),
            {"email": email},
        ).scalar_one_or_none()
    return str(value) if value else None


def test_magic_link_flow_cookie_flags_and_one_time_use(auth_login, client):
    login = auth_login()
    headers = {header.lower(): header for header in login["set_cookie"]}
    session_cookie = next(value for key, value in headers.items() if key.startswith("langlab_session="))
    csrf_cookie = next(value for key, value in headers.items() if key.startswith("langlab_csrf="))

    assert "httponly" in session_cookie.lower()
    assert "samesite=lax" in session_cookie.lower()
    assert "path=/" in session_cookie.lower()
    assert "secure" not in session_cookie.lower()
    assert "httponly" not in csrf_cookie.lower()
    assert "samesite=lax" in csrf_cookie.lower()
    assert login["token"] and len(login["token"]) >= 40

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["user"]["email"] == login["email"]
    assert body["user"]["id"] == login["user_id"]
    assert len(body["identities"]) == 1
    identity = body["identities"][0]
    assert identity["identity_type"] == "email"
    assert identity["is_primary"] is True
    assert identity["verified_at"] is not None

    account = client.get("/account")
    assert account.status_code == 200
    assert login["email"] in account.text
    assert "登录方式" in account.text

    redirect = client.get("/login", follow_redirects=False)
    assert redirect.status_code == 303
    assert redirect.headers["location"] == "/account"

    from api.main import app

    with TestClient(app) as fresh:
        reused = fresh.get(_path(login["link"]), follow_redirects=False)
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "bad_request"


def test_magic_link_tokens_are_hashed_and_expire(client, engine, magic_link):
    email = f"expiry-{uuid4().hex}@example.test"
    requested = client.post("/api/v1/auth/magic-link/request", json={"email": email})
    assert requested.status_code == 202
    link, token = magic_link(email)
    assert "token=" in link

    with engine.begin() as connection:
        row = connection.execute(
            text(
                """
                SELECT t.token_hash, t.used_at, t.created_at, t.expires_at
                FROM magic_link_tokens t
                JOIN users u ON u.id = t.user_id
                WHERE u.email = :email
                ORDER BY t.created_at DESC
                LIMIT 1
                """
            ),
            {"email": email},
        ).mappings().one()
        assert row["token_hash"] == sha256_hex(token)
        assert row["token_hash"] != token
        assert row["used_at"] is None
        assert (row["expires_at"] - row["created_at"]).total_seconds() == pytest.approx(15 * 60, abs=2)
        connection.execute(
            text(
                """
                UPDATE magic_link_tokens
                SET created_at = now() - interval '2 hours',
                    expires_at = now() - interval '1 minute'
                WHERE token_hash = :token_hash
                """
            ),
            {"token_hash": row["token_hash"]},
        )

    try:
        expired = client.get(_path(link), follow_redirects=False)
        assert expired.status_code == 400
        assert expired.json()["error"]["message"] == "invalid or expired magic link"

        invalid = client.get(
            "/api/v1/auth/magic-link/verify",
            params={"token": "x" * 43},
            follow_redirects=False,
        )
        assert invalid.status_code == 400
    finally:
        user_id = _user_id_for_email(engine, email)
        if user_id:
            _delete_user(engine, user_id)


def test_anti_enumeration_rate_limit_and_email_normalization(client, engine, magic_link, monkeypatch):
    email = f"enum-{uuid4().hex}@example.test"
    first = client.post("/api/v1/auth/magic-link/request", json={"email": email})
    second = client.post("/api/v1/auth/magic-link/request", json={"email": email})
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert "accepted" == first.json()["status"]
    assert email not in first.json()["message"]

    normalized = f"  Mixed.{uuid4().hex}@Example.Test.  "
    expected = normalized.strip().lower().rstrip(".")
    mixed = client.post("/api/v1/auth/magic-link/request", json={"email": normalized})
    assert mixed.status_code == 202
    assert magic_link(expected)
    invalid = client.post("/api/v1/auth/magic-link/request", json={"email": "not-an-email"})
    assert invalid.status_code == 422

    rate_email = f"limit-{uuid4().hex}@example.test"
    monkeypatch.setattr(auth_module, "_email_limiter", RateLimiter(2, window_seconds=3600))
    monkeypatch.setattr(auth_module, "_ip_limiter", RateLimiter(100, window_seconds=3600))
    try:
        allowed = [
            client.post("/api/v1/auth/magic-link/request", json={"email": rate_email}).status_code
            for _ in range(2)
        ]
        assert allowed == [202, 202]
        limited = client.post("/api/v1/auth/magic-link/request", json={"email": rate_email})
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "rate_limited"
        assert int(limited.headers["retry-after"]) >= 1
    finally:
        for address in (email, expected, rate_email):
            user_id = _user_id_for_email(engine, address)
            if user_id:
                _delete_user(engine, user_id)


def test_csrf_logout_and_unauthenticated_contract(client, auth_login, engine):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post("/api/v1/auth/logout", json={}).status_code == 401
    unauthenticated = client.post("/api/v1/practice-sessions", json={"mode": "dictation"})
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "unauthorized"

    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}
    missing = client.post("/api/v1/practice-sessions", json={"mode": "dictation"})
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "forbidden"
    wrong = client.post(
        "/api/v1/practice-sessions",
        json={"mode": "dictation"},
        headers={"x-csrf-token": "wrong"},
    )
    assert wrong.status_code == 403

    created = client.post(
        "/api/v1/practice-sessions",
        json={"mode": "dictation"},
        headers=headers,
    )
    assert created.status_code == 201
    assert created.json()["user_id"] == login["user_id"]

    logout = client.post("/api/v1/auth/logout", headers=headers)
    assert logout.status_code == 200
    assert any("Max-Age=0" in header for header in logout.headers.get_list("set-cookie"))
    assert client.get("/api/v1/auth/me").status_code == 401

    with engine.connect() as connection:
        revoked = connection.execute(
            text(
                """
                SELECT revoked_at FROM sessions
                WHERE user_id = :uid ORDER BY created_at DESC LIMIT 1
                """
            ),
            {"uid": login["user_id"]},
        ).scalar_one()
    assert revoked is not None


def test_profile_primary_identity_and_verification_rules(auth_login, client, engine):
    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}

    updated = client.patch(
        "/api/v1/auth/me",
        json={"display_name": "  新昵称  "},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["user"]["display_name"] == "新昵称"

    unverified = _insert_identity(
        engine,
        login["user_id"],
        f"unverified-{uuid4().hex}@example.test",
        verified=False,
    )
    cannot = client.post(f"/api/v1/auth/identities/{unverified}/primary", headers=headers)
    assert cannot.status_code == 409

    alias = f"alias-{uuid4().hex}@example.test"
    verified = _insert_identity(engine, login["user_id"], alias)
    primary = client.post(f"/api/v1/auth/identities/{verified}/primary", headers=headers)
    assert primary.status_code == 200
    assert primary.json()["is_primary"] is True

    me = client.get("/api/v1/auth/me").json()
    assert me["user"]["email"] == alias
    assert sum(1 for item in me["identities"] if item["is_primary"]) == 1
    assert next(item for item in me["identities"] if item["is_primary"])["id"] == verified


def test_rebind_preserves_user_id_history_and_audit(auth_login, client, engine, seed_ids):
    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}
    original_identity = login["me"]["identities"][0]["id"]

    created = client.post(
        "/api/v1/practice-sessions",
        json={"mode": "dictation", "segment_id": seed_ids["segment_id"]},
        headers=headers,
    )
    assert created.status_code == 201
    practice_id = created.json()["id"]

    alias = f"rebind-{uuid4().hex}@example.test"
    alias_id = _insert_identity(engine, login["user_id"], alias)
    promoted = client.post(f"/api/v1/auth/identities/{alias_id}/primary", headers=headers)
    assert promoted.status_code == 200

    unbound = client.delete(f"/api/v1/auth/identities/{original_identity}", headers=headers)
    assert unbound.status_code == 200

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    payload = me.json()
    assert payload["user"]["id"] == login["user_id"]
    assert payload["user"]["email"] == alias
    assert [item["id"] for item in payload["identities"]] == [alias_id]

    with engine.connect() as connection:
        practice_user = connection.execute(
            text("SELECT user_id FROM practice_sessions WHERE id = :sid"),
            {"sid": practice_id},
        ).scalar_one()
        audit = connection.execute(
            text(
                """
                SELECT event_type, metadata FROM auth_events
                WHERE user_id = :uid AND event_type = 'identity_unlinked'
                ORDER BY created_at DESC LIMIT 1
                """
            ),
            {"uid": login["user_id"]},
        ).mappings().one()
    assert str(practice_user) == login["user_id"]
    assert audit["event_type"] == "identity_unlinked"
    assert audit["metadata"]["identifier"] == login["email"]


def test_last_login_method_forbidden_and_primary_email_mirror(auth_login, client, engine):
    login = auth_login()
    headers = {"x-csrf-token": login["csrf"]}
    original_identity = login["me"]["identities"][0]["id"]
    sole = client.delete(f"/api/v1/auth/identities/{original_identity}", headers=headers)
    assert sole.status_code == 409

    phone = f"+8613{uuid4().int % 10**9:09d}"
    phone_id = _insert_identity(engine, login["user_id"], phone, identity_type="phone")
    promoted = client.post(f"/api/v1/auth/identities/{phone_id}/primary", headers=headers)
    assert promoted.status_code == 200
    assert client.get("/api/v1/auth/me").json()["user"]["email"] is None

    removed_email = client.delete(f"/api/v1/auth/identities/{original_identity}", headers=headers)
    assert removed_email.status_code == 200
    last = client.delete(f"/api/v1/auth/identities/{phone_id}", headers=headers)
    assert last.status_code == 409
    assert last.json()["error"]["code"] == "conflict"


def test_user_a_and_b_are_isolated(auth_login):
    from api.main import app

    alice = auth_login()
    with TestClient(app) as bob_client:
        bob = auth_login(test_client=bob_client)
        alice_session = alice["client"].post(
            "/api/v1/practice-sessions",
            json={"mode": "dictation"},
            headers={"x-csrf-token": alice["csrf"]},
        )
        assert alice_session.status_code == 201
        session_id = alice_session.json()["id"]

        crossed = bob["client"].post(
            f"/api/v1/practice-sessions/{session_id}/events",
            json={"seq": 1, "event_type": "hint"},
            headers={"x-csrf-token": bob["csrf"]},
        )
        assert crossed.status_code == 404

        stolen = bob["client"].post(
            f"/api/v1/auth/identities/{alice['me']['identities'][0]['id']}/primary",
            headers={"x-csrf-token": bob["csrf"]},
        )
        assert stolen.status_code == 404
        unbound = bob["client"].delete(
            f"/api/v1/auth/identities/{alice['me']['identities'][0]['id']}",
            headers={"x-csrf-token": bob["csrf"]},
        )
        assert unbound.status_code == 404

        assert bob["client"].get("/api/v1/auth/me").json()["user"]["id"] == bob["user_id"]
        assert alice["client"].get("/api/v1/auth/me").json()["user"]["id"] == alice["user_id"]
        assert alice["user_id"] != bob["user_id"]


def test_login_and_account_pages_anonymous(client):
    login_page = client.get("/login")
    assert login_page.status_code == 200
    assert "登录 LangLab" in login_page.text
    assert "logs/magic_links.log" in login_page.text

    account = client.get("/account", follow_redirects=False)
    assert account.status_code == 303
    assert account.headers["location"] == "/login"


def test_production_cookie_is_secure(monkeypatch):
    monkeypatch.setattr(auth_module, "settings", replace(settings, cookie_secure=True))
    response = Response()
    auth_module._set_session_cookies(response, "session-token", "csrf-token")
    cookies = response.headers.getlist("set-cookie")
    assert len(cookies) == 2
    assert all("Secure" in cookie for cookie in cookies)
