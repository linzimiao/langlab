"""Module registry, language packs and subtitle render contract."""

from __future__ import annotations

import uuid

import pytest
from api.platform.languages import LanguagePackRegistry
from api.platform.modules import (
    ModuleContext,
    ModuleKind,
    ModuleRegistry,
    ModuleSpec,
    ModuleStatus,
)
from fastapi import APIRouter
from sqlalchemy import text

pytestmark = pytest.mark.api


def _spec(module_id: str, **overrides) -> ModuleSpec:
    defaults = {
        "id": module_id,
        "version": "0.3.0",
        "kind": ModuleKind.LEARNING,
        "status": ModuleStatus.SKELETON,
        "api_prefix": f"/api/v1/{module_id}",
        "router_factory": lambda _context: APIRouter(),
    }
    defaults.update(overrides)
    return ModuleSpec(**defaults)


def test_modules_manifest_has_eight_modules(client):
    response = client.get("/api/v1/modules")
    assert response.status_code == 200
    body = response.json()
    assert body["contract_version"] == "1.0"
    assert [item["id"] for item in body["modules"]] == [
        "language",
        "listening",
        "speaking",
        "reading",
        "writing",
        "guidance",
        "subtitles",
        "research",
    ]
    language = next(item for item in body["modules"] if item["id"] == "language")
    assert language["kind"] == "support"
    assert language["capabilities_url"] == "/api/v1/language/capabilities"
    listening = next(item for item in body["modules"] if item["id"] == "listening")
    assert listening["status"] == "mvp"
    assert listening["enabled"] is True
    assert listening["capabilities_url"] == "/api/v1/listening/capabilities"
    speaking = next(item for item in body["modules"] if item["id"] == "speaking")
    assert speaking["status"] == "mvp"
    assert speaking["capabilities_url"] == "/api/v1/speaking/capabilities"
    guidance = next(item for item in body["modules"] if item["id"] == "guidance")
    assert guidance["status"] == "mvp"
    assert guidance["capabilities_url"] == "/api/v1/guidance/capabilities"
    research = next(item for item in body["modules"] if item["id"] == "research")
    assert research["version"] == "0.4.0"
    assert research["kind"] == "support"
    assert research["status"] == "mvp"
    assert research["capabilities_url"] == "/api/v1/research/capabilities"


def test_registry_disables_module_and_degrades_dependent():
    listening = _spec("listening", provides=frozenset({"transcript.source"}))
    subtitles = _spec(
        "subtitles",
        kind=ModuleKind.SUPPORT,
        requires=frozenset({"listening"}),
        requires_ports=frozenset({"transcript.source"}),
    )
    registry = ModuleRegistry([listening, subtitles], disabled={"listening"})
    context = ModuleContext(ports={"transcript.source": object()})
    mounted = registry.compose(_FakeApp(), context)
    assert mounted == []
    assert registry.degraded()["subtitles"] == ["listening"]
    manifest = registry.manifest(context)
    assert next(item for item in manifest["modules"] if item["id"] == "subtitles")["degraded"] is True


class _FakeApp:
    def __init__(self) -> None:
        self.routes = []

    def include_router(self, router) -> None:
        self.routes.append(router)


def test_language_pack_fallback_is_explicit():
    packs = LanguagePackRegistry()
    zh_prosody = packs.resolve("zh", "prosody")
    assert zh_prosody["supported"] is True
    assert zh_prosody["resolved_tag"] == "en"
    assert zh_prosody["fallback"] is True
    zh_ui = packs.resolve("zh", "ui_strings")
    assert zh_ui["resolved_tag"] == "zh"
    assert zh_ui["fallback"] is False
    assert packs.resolve("xx", "phonology")["resolved_tag"] == "en"
    with pytest.raises(ValueError):
        packs.resolve("xx", "unknown")


def test_language_endpoints(client):
    languages = client.get("/api/v1/languages")
    assert languages.status_code == 200
    assert [item["tag"] for item in languages.json()["languages"]] == ["en", "ja", "zh"]

    pack = client.get("/api/v1/languages/zh/pack")
    assert pack.status_code == 200
    body = pack.json()
    assert body["script"] == "Hans"
    assert body["resolved"]["ui_strings"]["resolved_tag"] == "zh"
    assert body["resolved"]["prosody"]["resolved_tag"] == "en"

    ui = client.get("/api/v1/languages/zh/ui")
    assert ui.status_code == 200
    assert ui.json()["messages"]["subtitle.layer.tone"] == "语调"
    assert client.get("/api/v1/languages/xx/pack").status_code == 404


def test_subtitle_render_document(client, seed_ids):
    response = client.post(
        "/api/v1/subtitles/render",
        json={"source_module": "listening", "source_id": seed_ids["segment_id"], "mode": "faithful"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["contract_version"] == "1.0.0"
    assert body["source_module"] == "listening"
    assert body["stats"]["tokens"] == 701
    assert body["stats"]["sentences"] == 66
    assert {layer["id"] for layer in body["layers"]} == {
        "tone",
        "stress",
        "pause",
        "filler",
        "repair",
        "linking",
        "syntax",
    }
    token = body["tokens"][0]
    assert token["anchor"]["alignment_unit_id"]
    assert token["start_ms"] < token["end_ms"]
    assert token["syntax_depth"] >= 1
    assert body["fold_groups"]
    assert any(group["leader_token_id"] for group in body["fold_groups"])
    assert any(token["tone"] in ("rise", "fall") for token in body["tokens"])
    assert any(token["linking"] != "none" for token in body["tokens"])
    assert any(token["pause_after_ms"] > 0 for token in body["tokens"])

    clean = client.post(
        "/api/v1/subtitles/render",
        json={"source_module": "listening", "source_id": seed_ids["segment_id"], "mode": "clean"},
    )
    assert clean.status_code == 200
    assert any(token["omitted"] for token in clean.json()["tokens"])


def test_subtitle_events_are_idempotent(client, engine):
    session_id = str(uuid.uuid4())
    anonymous_id = str(uuid.uuid4())
    event = {
        "client_event_id": f"test-{uuid.uuid4()}",
        "event_type": "subtitle_fold",
        "schema_version": "1.0",
        "experiment_id": "exp-reading-layers",
        "variant": "clean",
        "content_item_id": "reading:demo:clean",
        "annotation_id": "rd-s1-t01",
        "model_version": "rules-v1",
        "payload": {"group_id": "fg-1", "collapsed": True},
    }
    payload = {"session_id": session_id, "anonymous_id": anonymous_id, "events": [event]}
    first = client.post("/api/v1/subtitles/events", json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["accepted"] == 1
    second = client.post("/api/v1/subtitles/events", json=payload)
    assert second.status_code == 201
    assert second.json()["accepted"] == 0
    assert second.json()["duplicates"] == 1
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT schema_version, experiment_id, variant, content_item_id, "
                "annotation_id, model_version FROM core.activity_events "
                "WHERE module_id = 'subtitles' AND session_id = :sid"
            ),
            {"sid": session_id},
        ).one()
    assert tuple(row) == ("1.0", "exp-reading-layers", "clean", "reading:demo:clean", "rd-s1-t01", "rules-v1")
