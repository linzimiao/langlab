"""Four-domain skeleton contracts: capabilities and minimal read endpoints."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.api

DOMAINS = ("listening", "speaking", "reading", "writing")


@pytest.mark.parametrize("domain", DOMAINS)
def test_capability_envelope(client, domain):
    response = client.get(f"/api/v1/{domain}/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["domain"] == domain
    assert body["status"] in {"mvp", "skeleton"}
    assert body["tables"] and all("." in table for table in body["tables"])
    assert body["endpoints"]
    assert body["features"]
    assert body["next_steps"]


def test_speaking_prompts_reuse_sentence_anchors(client, seed_ids):
    response = client.get("/api/v1/speaking/prompts", params={"limit": 5})
    assert response.status_code == 200
    prompts = response.json()
    assert len(prompts) == 5
    first = prompts[0]
    assert first["segment_id"] == seed_ids["segment_id"]
    assert first["end_seconds"] > first["start_seconds"]
    assert first["text"]


def test_reading_passage_is_derived_from_segment_01(client, seed_ids):
    response = client.get("/api/v1/reading/passages")
    assert response.status_code == 200
    passages = response.json()
    assert len(passages) == 1
    passage = passages[0]
    assert passage["segment_id"] == seed_ids["segment_id"]
    assert passage["level"] == "B1"
    assert passage["body"].count("\n") == 65  # 66 utterances joined by newlines
    assert passage["source"] == "derived"


def test_writing_prompt_has_rubric(client, seed_ids):
    response = client.get("/api/v1/writing/prompts", params={"limit": 100})
    assert response.status_code == 200
    prompts = response.json()
    assert len(prompts) >= 2
    prompt = next(item for item in prompts if item["genre"] == "retell" and item["difficulty"] is None)
    assert prompt["source_segment_id"] == seed_ids["segment_id"]
    assert prompt["genre"] == "retell"
    assert {criterion["name"] for criterion in prompt["rubric"]["criteria"]} == {
        "内容完整度",
        "语言准确度",
        "组织连贯",
    }
