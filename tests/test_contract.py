"""Contract tests: real API responses must match the published OpenAPI schema."""

from __future__ import annotations

import json

import pytest
from api.main import app
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate as validate_openapi
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

pytestmark = pytest.mark.api

DOC = app.openapi()
REGISTRY = Registry().with_resource(
    "urn:langlab:openapi",
    Resource.from_contents(DOC, default_specification=DRAFT202012),
)


def absolutize(node):
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str) and node["$ref"].startswith("#/"):
            node = {**node, "$ref": "urn:langlab:openapi" + node["$ref"]}
        return {key: absolutize(value) for key, value in node.items()}
    if isinstance(node, list):
        return [absolutize(item) for item in node]
    return node


def response_schema(path: str, method: str, status: int) -> dict:
    schema = DOC["paths"][path][method]["responses"][str(status)]["content"]["application/json"]["schema"]
    return absolutize(schema)


def assert_matches(path: str, method: str, status: int, body: dict) -> None:
    validator = Draft202012Validator(response_schema(path, method, status), registry=REGISTRY)
    errors = sorted(validator.iter_errors(body), key=lambda item: list(item.path))
    assert not errors, "; ".join(error.message for error in errors[:3])


def test_openapi_document_is_valid():
    validate_openapi(DOC)
    assert len(DOC["paths"]) == 106
    assert "ErrorEnvelope" in DOC["components"]["schemas"]
    assert "ErrorDetail" in DOC["components"]["schemas"]


def test_every_operation_documents_error_envelope():
    for path, operations in DOC["paths"].items():
        for method, operation in operations.items():
            if method not in {"get", "post"}:
                continue
            responses = operation["responses"]
            for code in ("413", "429", "500"):
                assert code in responses, f"{method.upper()} {path} misses {code}"
                schema = responses[code]["content"]["application/json"]["schema"]
                assert schema["$ref"].endswith("/ErrorEnvelope")


def test_success_payloads_match_contract(client, seed_ids):
    health = client.get("/health")
    assert health.status_code == 200
    assert_matches("/health", "get", 200, health.json())

    videos = client.get("/api/v1/videos")
    assert videos.status_code == 200
    videos_body = videos.json()
    assert_matches("/api/v1/videos", "get", 200, videos_body)
    video_id = videos_body[0]["id"]
    detail = client.get(f"/api/v1/videos/{video_id}")
    assert detail.status_code == 200
    assert_matches("/api/v1/videos/{video_id}", "get", 200, detail.json())

    segment = client.get(f"/api/v1/segments/{seed_ids['segment_id']}")
    assert segment.status_code == 200
    assert_matches("/api/v1/segments/{segment_id}", "get", 200, segment.json())

    cues = client.get(f"/api/v1/segments/{seed_ids['segment_id']}/cues", params={"limit": 3})
    assert cues.status_code == 200
    assert_matches("/api/v1/segments/{segment_id}/cues", "get", 200, cues.json())

    search = client.get("/api/v1/search", params={"q": "welcome"})
    assert search.status_code == 200
    assert_matches("/api/v1/search", "get", 200, search.json())

    stats = client.get("/api/v1/stats")
    assert stats.status_code == 200
    assert_matches("/api/v1/stats", "get", 200, stats.json())


def test_error_payloads_match_envelope(client):
    missing = client.get("/api/v1/videos/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404
    assert_matches("/api/v1/videos/{video_id}", "get", 404, missing.json())

    invalid = client.get("/api/v1/segments/not-a-uuid")
    assert invalid.status_code == 422
    assert_matches("/api/v1/segments/{segment_id}", "get", 422, invalid.json())

    huge = client.post(
        "/api/v1/practice-sessions",
        content=b"{" + b" " * 1_100_000,
        headers={"content-type": "application/json"},
    )
    assert huge.status_code == 413
    assert_matches("/api/v1/practice-sessions", "post", 413, huge.json())


def test_openapi_json_file_is_current():
    saved = json.loads(open("api/openapi.json", encoding="utf-8").read())
    assert saved == DOC, "api/openapi.json is stale; regenerate from app.openapi()"
