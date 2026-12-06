"""Stage 7 language foundation: registry, fallback chains, settings and tags."""

from __future__ import annotations

import uuid

from sqlalchemy import text


def _anon() -> str:
    return str(uuid.uuid4())


def test_registry_declares_active_and_stub_packs(client):
    response = client.get("/api/v1/language/registry")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["default_language"] == "zh"
    assert body["fallback_order"] == ["exact", "base", "zh"]
    assert body["capabilities"] == [
        "phonology",
        "orthography",
        "morphology",
        "syntax",
        "prosody",
        "assessment",
        "ui_strings",
        "content_conventions",
    ]
    packs = {item["code"]: item for item in body["languages"]}
    assert set(packs) == {"en", "zh", "ja"}
    assert packs["en"]["status"] == "active"
    assert packs["zh"]["status"] == "active"
    assert packs["ja"]["status"] == "stub"
    assert packs["ja"]["fallback"] == "zh"
    assert packs["ja"]["content_count"] == 0
    assert packs["ja"]["ui_key_count"] == 14
    assert packs["zh"]["is_default"] is True
    assert packs["en"]["capabilities"]["assessment"]["level"] == "full"
    assert packs["ja"]["capabilities"]["assessment"]["level"] == "stub"


def test_pack_resolution_uses_base_then_default_language(client):
    stub = client.get("/api/v1/language/packs/ja", params={"base_language": "zh"})
    assert stub.status_code == 200, stub.text
    body = stub.json()
    assert body["chain"] == ["ja", "zh"]
    assert body["resolved"]["assessment"]["declared_level"] == "stub"
    assert body["resolved"]["assessment"]["resolved_language"] == "zh"
    assert body["resolved"]["assessment"]["fallback"] is True

    english_base = client.get("/api/v1/language/packs/ja", params={"base_language": "en"})
    assert english_base.status_code == 200
    assert english_base.json()["resolved"]["phonology"]["resolved_language"] == "en"

    zh = client.get("/api/v1/language/packs/zh")
    assert zh.status_code == 200
    assert zh.json()["resolved"]["morphology"]["effective_level"] == "partial"
    assert zh.json()["resolved"]["ui_strings"]["resolved_language"] == "zh"

    assert client.get("/api/v1/language/packs/xx").status_code == 404


def test_ui_fallback_is_per_key_and_reports_missing_keys(client):
    response = client.get(
        "/api/v1/language/ui",
        params={
            "language": "ja",
            "base_language": "zh",
            "keys": "app.title,action.save,missing.everywhere",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["chain"] == ["ja", "zh"]
    assert body["status"] == "stub"
    assert body["key_sources"]["app.title"] == "ja"
    assert body["key_sources"]["action.save"] == "zh"
    assert body["messages"]["app.title"] == "LangLab 言語ラボ"
    assert body["messages"]["action.save"] == "保存"
    assert body["fallback_count"] == 1
    assert body["missing_keys"] == ["missing.everywhere"]
    assert body["key_count"] == 2

    english_base = client.get(
        "/api/v1/language/ui",
        params={"language": "ja", "base_language": "en", "keys": "action.save"},
    ).json()
    assert english_base["key_sources"]["action.save"] == "en"
    assert english_base["messages"]["action.save"] == "Save"

    unknown = client.get("/api/v1/language/ui", params={"language": "xx"})
    assert unknown.status_code == 422
    unknown_base = client.get(
        "/api/v1/language/ui", params={"language": "ja", "base_language": "xx"}
    )
    assert unknown_base.status_code == 422


def test_settings_defaults_are_zh_base_and_en_target(client):
    virtual = client.get("/api/v1/language/settings")
    assert virtual.status_code == 200
    body = virtual.json()
    assert body["owner_type"] == "default"
    assert body["persisted"] is False
    assert body["base_language"] == "zh"
    assert body["target_language"] == "en"
    assert [item["language"] for item in body["base_languages"]] == ["zh"]
    assert [item["language"] for item in body["target_languages"]] == ["en"]
    assert body["fallback_chain"] == ["zh"]

    anonymous_id = _anon()
    persisted = client.get(
        "/api/v1/language/settings", params={"anonymous_id": anonymous_id}
    )
    assert persisted.status_code == 200
    body = persisted.json()
    assert body["owner_type"] == "anonymous"
    assert body["persisted"] is True
    assert body["base_languages"][0]["proficiency"] == "native"


def test_multi_base_settings_and_switch_event(client, engine):
    anonymous_id = _anon()
    first = client.get("/api/v1/language/settings", params={"anonymous_id": anonymous_id})
    assert first.status_code == 200

    response = client.put(
        "/api/v1/language/settings",
        json={
            "anonymous_id": anonymous_id,
            "ui_language": "en",
            "base_languages": [
                {"language": "zh", "proficiency": "native", "is_primary": True},
                {"language": "en", "proficiency": "advanced"},
            ],
            "target_languages": [
                {"language": "en", "proficiency": "intermediate", "is_primary": True},
                {"language": "ja", "proficiency": "beginner"},
            ],
            "explanation_language": "zh",
            "content_language": "en",
            "client_event_id": "settings-event-0001",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["base_language"] == "zh"
    assert [item["language"] for item in body["base_languages"]] == ["zh", "en"]
    assert body["base_languages"][1]["proficiency"] == "advanced"
    assert {item["language"] for item in body["target_languages"]} == {"en", "ja"}
    assert body["target_language"] == "en"
    assert any("ja is a stub pack" in warning for warning in body["warnings"])

    switched = client.post(
        "/api/v1/language/switch",
        json={
            "anonymous_id": anonymous_id,
            "role": "base",
            "language": "en",
            "client_event_id": "switch-event-0001",
        },
    )
    assert switched.status_code == 200, switched.text
    body = switched.json()
    assert body["base_language"] == "en"
    assert body["explanation_language"] == "en"
    assert body["ui_language"] == "en"
    assert body["fallback_chain"] == ["en", "zh"]

    target = client.post(
        "/api/v1/language/switch",
        json={
            "anonymous_id": anonymous_id,
            "role": "target",
            "language": "ja",
            "client_event_id": "switch-event-0002",
        },
    )
    assert target.status_code == 200
    assert target.json()["target_language"] == "ja"
    assert target.json()["content_language"] == "ja"
    assert any("No content is tagged ja" in warning for warning in target.json()["warnings"])

    with engine.connect() as connection:
        events = connection.execute(
            text(
                """
                SELECT event_type, language, payload
                FROM language.events
                WHERE anonymous_id = :aid
                ORDER BY created_at
                """
            ),
            {"aid": anonymous_id},
        ).mappings().all()
    event_types = [row["event_type"] for row in events]
    assert event_types.count("language_switch") == 3
    assert event_types.count("settings_update") == 0
    roles = {
        row["payload"].get("role")
        for row in events
        if row["event_type"] == "language_switch" and row["payload"].get("role")
    }
    assert roles == {"base", "target"}

    duplicate = client.post(
        "/api/v1/language/switch",
        json={
            "anonymous_id": anonymous_id,
            "role": "target",
            "language": "ja",
            "client_event_id": "switch-event-0002",
        },
    )
    assert duplicate.status_code == 200
    with engine.connect() as connection:
        count = connection.execute(
            text(
                """
                SELECT count(*) FROM language.events
                WHERE anonymous_id = :aid AND client_event_id = 'switch-event-0002'
                """
            ),
            {"aid": anonymous_id},
        ).scalar_one()
    assert count == 1


def test_invalid_repertoire_is_rejected(client):
    anonymous_id = _anon()
    client.get("/api/v1/language/settings", params={"anonymous_id": anonymous_id})
    no_owner = client.put(
        "/api/v1/language/settings",
        json={"ui_language": "en"},
    )
    assert no_owner.status_code == 422
    unknown = client.put(
        "/api/v1/language/settings",
        json={"anonymous_id": anonymous_id, "base_languages": [{"language": "xx"}]},
    )
    assert unknown.status_code == 422
    empty = client.put(
        "/api/v1/language/settings",
        json={"anonymous_id": anonymous_id, "base_languages": []},
    )
    assert empty.status_code == 422
    duplicate = client.put(
        "/api/v1/language/settings",
        json={
            "anonymous_id": anonymous_id,
            "base_languages": [
                {"language": "zh", "is_primary": True},
                {"language": "zh"},
            ],
        },
    )
    assert duplicate.status_code == 422
    two_primaries = client.put(
        "/api/v1/language/settings",
        json={
            "anonymous_id": anonymous_id,
            "base_languages": [
                {"language": "zh", "is_primary": True},
                {"language": "en", "is_primary": True},
            ],
        },
    )
    assert two_primaries.status_code == 422


def test_content_tags_filter_lists_and_unified_endpoint(client):
    english = client.get("/api/v1/language/content", params={"language": "en"})
    assert english.status_code == 200
    body = english.json()
    assert body["total"] >= 290
    assert body["counts"]["lexeme"] == 275
    assert body["counts"]["reading_document"] == 1
    assert body["counts"]["writing_prompt"] >= 1
    assert body["items"][0]["title"]

    chinese = client.get("/api/v1/language/content", params={"language": "zh"})
    assert chinese.status_code == 200
    assert chinese.json()["total"] == 0
    assert chinese.json()["items"] == []

    typed = client.get(
        "/api/v1/language/content",
        params={"language": "en", "content_type": "reading_document"},
    )
    assert typed.status_code == 200
    assert typed.json()["total"] == 1
    assert typed.json()["items"][0]["content_type"] == "reading_document"

    reading_en = client.get("/api/v1/reading/documents", params={"language": "en"})
    assert reading_en.status_code == 200
    assert len(reading_en.json()) == 1
    assert client.get("/api/v1/reading/documents", params={"language": "zh"}).json() == []

    listening_en = client.get("/api/v1/listening/segments", params={"language": "en"})
    assert listening_en.status_code == 200
    assert len(listening_en.json()) == 1
    assert client.get("/api/v1/listening/segments", params={"language": "zh"}).json() == []

    writing_en = client.get("/api/v1/writing/prompts", params={"language": "en", "limit": 100})
    assert writing_en.status_code == 200
    assert len(writing_en.json()) >= 1
    assert client.get("/api/v1/writing/prompts", params={"language": "zh"}).json() == []


def test_assessment_adapters_are_declarations_only(client):
    response = client.get("/api/v1/language/adapters")
    assert response.status_code == 200
    adapters = {item["adapter_key"]: item for item in response.json()}
    assert adapters["rule-baseline-en"]["status"] == "active"
    assert adapters["rule-baseline-zh"]["status"] == "stub"
    assert adapters["noop-ja"]["status"] == "stub"
    assert adapters["noop-ja"]["capabilities"] == []
    japanese = client.get("/api/v1/language/adapters", params={"language": "ja"})
    assert [item["adapter_key"] for item in japanese.json()] == ["noop-ja"]


def test_missing_key_report_is_idempotent(client, engine):
    anonymous_id = _anon()
    payload = {
        "key": "page.unknown.title",
        "language": "ja",
        "base_language": "zh",
        "surface": "language-settings",
        "anonymous_id": anonymous_id,
        "client_event_id": "missing-key-0001",
    }
    first = client.post("/api/v1/language/ui/missing", json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["recorded"] is True
    second = client.post("/api/v1/language/ui/missing", json=payload)
    assert second.status_code == 201
    assert second.json()["recorded"] is False
    anonymous = client.post(
        "/api/v1/language/ui/missing",
        json={**payload, "anonymous_id": None, "client_event_id": "missing-key-0002"},
    )
    assert anonymous.status_code == 201
    assert anonymous.json()["recorded"] is False
    with engine.connect() as connection:
        count = connection.execute(
            text(
                """
                SELECT count(*) FROM language.events
                WHERE anonymous_id = :aid AND event_type = 'missing_key'
                """
            ),
            {"aid": anonymous_id},
        ).scalar_one()
    assert count == 1


def test_authenticated_settings_require_csrf(client, auth_login):
    login = auth_login()
    settings = login["client"].get("/api/v1/language/settings")
    assert settings.status_code == 200
    assert settings.json()["owner_type"] == "user"
    assert settings.json()["base_language"] == "zh"
    denied = login["client"].put(
        "/api/v1/language/settings",
        json={"ui_language": "en"},
    )
    assert denied.status_code == 403
    allowed = login["client"].put(
        "/api/v1/language/settings",
        json={"ui_language": "en"},
        headers={"x-csrf-token": login["csrf"]},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["ui_language"] == "en"
