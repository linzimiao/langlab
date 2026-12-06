"""Failure injection: the API should fail closed, sanitised and without hanging."""

from __future__ import annotations

import pytest
from api import main as api_main
from api.db import get_conn
from api.security import SecurityMiddleware, install_error_handlers
from api.settings import Settings
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.api


@pytest.fixture
def broken_dependency():
    def broken_conn():
        class BrokenConnection:
            def execute(self, *args, **kwargs):
                raise RuntimeError("password=super-secret host=10.0.0.1")

        yield BrokenConnection()

    api_main.app.dependency_overrides[get_conn] = broken_conn
    try:
        yield
    finally:
        api_main.app.dependency_overrides.clear()


def test_database_unavailable_returns_sanitized_500(client, broken_dependency):
    response = client.get("/api/v1/videos")
    assert response.status_code == 500
    body = response.json()["error"]
    assert body["code"] == "internal_error"
    assert body["message"] == "internal server error"
    assert body["request_id"] == response.headers["x-request-id"]
    assert "secret" not in response.text
    assert "10.0.0.1" not in response.text


def test_health_database_unavailable_returns_503(client, broken_dependency):
    response = client.get("/health")
    assert response.status_code == 503
    body = response.json()["error"]
    assert body["code"] == "service_unavailable"
    assert body["message"] == "database unavailable"
    assert "secret" not in response.text


def test_invalid_json_returns_validation_envelope(client):
    response = client.post(
        "/api/v1/practice-sessions",
        content=b'{"mode": "dictation",',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["details"]


def test_oversized_payload_returns_413(client):
    response = client.post(
        "/api/v1/practice-sessions",
        content=b"{" + b" " * 1_100_000,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_rate_limit_returns_429_with_retry_after():
    limited = FastAPI()
    settings = Settings(
        database_url="postgresql+psycopg:///langlab",
        env="test",
        cors_origins=(),
        rate_limit_per_minute=1,
        max_request_bytes=1024,
        enable_demo_writes=False,
        log_level="INFO",
    )
    limited.add_middleware(SecurityMiddleware, settings=settings)
    install_error_handlers(limited)

    @limited.get("/ping")
    def ping() -> dict:
        return {"ok": True}

    client = TestClient(limited)
    assert client.get("/ping").status_code == 200
    blocked = client.get("/ping")
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"].isdigit()
    assert blocked.json()["error"]["code"] == "rate_limited"


def test_sql_injection_text_is_not_executed(client):
    payload = "' OR 1=1; DROP TABLE utterances; --"
    response = client.get("/api/v1/search", params={"q": payload})
    assert response.status_code == 200
    body = response.json()
    assert body["query"] == payload
    assert body["total"] == 0
    assert client.get("/api/v1/stats").status_code == 200


def test_unknown_path_has_error_envelope(client):
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
