"""Writing studio MVP: tasks, learned items, drafts, metrics, feedback and events."""

from __future__ import annotations

import uuid

import pytest
from api.domains.writing import metrics
from db.seed_media_manifest import asset_present
from sqlalchemy import text

pytestmark = pytest.mark.api


@pytest.fixture()
def cleanup_writing(engine):
    session_ids: list[str] = []
    prompt_ids: list[str] = []
    yield session_ids, prompt_ids
    with engine.begin() as connection:
        if session_ids:
            for table in ("writing.revisions", "writing.attempts", "writing.events"):
                connection.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER USER"))
            try:
                connection.execute(
                    text("DELETE FROM writing.sessions WHERE id = ANY(CAST(:ids AS uuid[]))"),
                    {"ids": session_ids},
                )
            finally:
                for table in ("writing.revisions", "writing.attempts", "writing.events"):
                    connection.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER USER"))
        if prompt_ids:
            connection.execute(
                text("DELETE FROM writing.prompts WHERE id = ANY(CAST(:ids AS uuid[]))"),
                {"ids": prompt_ids},
            )


def _prompt(client, genre: str, difficulty: str) -> dict:
    response = client.get(
        "/api/v1/writing/prompts",
        params={"genre": genre, "difficulty": difficulty, "limit": 100},
    )
    assert response.status_code == 200, response.text
    prompts = response.json()
    assert prompts, f"missing seeded prompt {genre}/{difficulty}"
    return prompts[0]


def _create_session(client, prompt_id: str) -> dict:
    response = client.post(
        "/api/v1/writing/sessions",
        json={
            "prompt_id": prompt_id,
            "anonymous_id": str(uuid.uuid4()),
            "client_session_id": f"writing-{uuid.uuid4().hex}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _save(client, session_id: str, content: str) -> dict:
    response = client.put(
        f"/api/v1/writing/sessions/{session_id}/draft",
        json={"content": content},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_capabilities_and_seeded_prompts(client):
    response = client.get("/api/v1/writing/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["domain"] == "writing"
    assert body["status"] == "mvp"
    assert set(body["tables"]) == {
        "writing.prompts",
        "writing.sessions",
        "writing.drafts",
        "writing.revisions",
        "writing.attempts",
        "writing.feedback",
        "writing.item_usage",
        "writing.events",
    }
    assert any("prompts/generate" in endpoint for endpoint in body["endpoints"])
    assert any("evaluate" in endpoint for endpoint in body["endpoints"])

    response = client.get("/api/v1/writing/prompts", params={"limit": 100})
    assert response.status_code == 200
    prompts = response.json()
    assert len(prompts) >= 10
    seeded = next(
        item
        for item in prompts
        if item["genre"] == "work" and item["difficulty"] == "paragraph"
    )
    assert "【任务】" in seeded["instructions_zh"]
    assert "不评判语法正确性" in seeded["instructions_zh"]
    assert len(seeded["target_items"]) == 3
    assert seeded["rubric"]["not_graded"] == ["grammar_correctness", "teacher_score"]
    legacy = next(item for item in prompts if item["genre"] == "retell" and item["difficulty"] is None)
    assert {item["name"] for item in legacy["rubric"]["criteria"]} == {
        "内容完整度",
        "语言准确度",
        "组织连贯",
    }


def test_generate_prompt_from_goal_interests_and_learned_content(client, cleanup_writing):
    session_ids, prompt_ids = cleanup_writing
    response = client.post(
        "/api/v1/writing/prompts/generate",
        json={
            "genre": "work",
            "difficulty": "paragraph",
            "goal": "向同事说明销售数据问题",
            "interests": ["销售", "职业成长"],
            "level": "B1",
        },
    )
    assert response.status_code == 201, response.text
    prompt = response.json()
    prompt_ids.append(prompt["id"])
    assert prompt["source"] == "rule"
    assert prompt["generator_version"] == "writing-rules-v1"
    assert prompt["difficulty"] == "paragraph"
    assert "工作场景" in prompt["title"]
    assert len(prompt["target_items"]) == 5
    assert all(item["text"] for item in prompt["target_items"])
    assert "【已学表达】" in prompt["instructions_zh"]
    assert "60–120 词" in prompt["instructions_zh"]
    assert prompt["rubric"]["word_range"] == [60, 120]
    assert prompt["metadata"]["interest_keywords"]
    assert any(item["source_module"] == "reading" for item in prompt["target_items"])

    listed = client.get(
        "/api/v1/writing/prompts",
        params={"genre": "work", "limit": 100},
    ).json()
    assert prompt["id"] in {item["id"] for item in listed}


@pytest.mark.skipif(
    not asset_present("wav"),
    reason=(
        "external media-lab wav asset absent; db/seed_seg01.py skipped the audio "
        "asset, so the speaking practice payload used here is unavailable"
    ),
)
def test_learned_item_workbench_covers_three_modules(client):
    segment_id = client.get("/api/v1/listening/segments").json()[0]["id"]
    practice = client.get(
        f"/api/v1/speaking/segments/{segment_id}/practice",
        params={"level": "sentence"},
    )
    assert practice.status_code == 200, practice.text
    response = client.get("/api/v1/writing/items", params={"limit": 150})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == len(body["items"])
    assert body["total"] >= 20
    modules = {item["source_module"] for item in body["items"]}
    assert modules == {"listening", "reading", "speaking"}
    types = {item["item_type"] for item in body["items"]}
    assert types == {"word", "chunk", "sentence"}
    with_anchor = next(item for item in body["items"] if item["start_ms"] is not None)
    assert with_anchor["anchor"]["id"] == with_anchor["anchor_id"]
    assert with_anchor["source_title"]

    reading = client.get("/api/v1/writing/items", params={"module": "reading", "limit": 40}).json()
    assert reading["items"]
    assert {item["source_module"] for item in reading["items"]} == {"reading"}

    search = client.get("/api/v1/writing/items", params={"q": "courage", "limit": 50}).json()
    assert search["items"]
    assert any("courage" in item["text"].lower() for item in search["items"])


def test_draft_revision_metrics_feedback_and_trend(client, cleanup_writing):
    session_ids, _ = cleanup_writing
    prompt = _prompt(client, "work", "paragraph")
    panel = _create_session(client, prompt["id"])
    session_id = panel["session"]["id"]
    session_ids.append(session_id)
    assert panel["draft"]["version"] == 1
    assert panel["draft"]["content"] == ""
    assert len(panel["prompt"]["target_items"]) == 3

    first_text = (
        "Last week our team met a B2B sales coach. He has worked with Fortune 500 companies "
        "and helped us improve our sales process. 我们下周要复盘这次培训。"
    )
    saved = _save(client, session_id, first_text)
    assert saved["revision"]["version"] == 1
    assert saved["revision"]["diff"]["change_ratio"] == 1.0
    first_metrics = saved["metrics"]
    assert first_metrics["metric_version"] == "writing-metrics-1.0"
    assert first_metrics["native_ratio"] > 0
    assert first_metrics["target_coverage"] == 1.0
    assert first_metrics["explanations"]
    assert any(check["code"] == "native_ratio_high" for check in first_metrics["checks"])

    evaluated = client.post(
        f"/api/v1/writing/sessions/{session_id}/evaluate",
        json={},
    )
    assert evaluated.status_code == 201, evaluated.text
    result = evaluated.json()
    assert result["attempt"]["target_coverage"] == 1.0
    assert 1 <= len(result["feedback"]) <= 2
    codes = {item["code"] for item in result["feedback"]}
    assert "native_ratio_high" in codes
    feedback = result["feedback"][0]
    assert feedback["suggestion"]
    assert feedback["status"] == "active"

    accepted = client.patch(
        f"/api/v1/writing/feedback/{feedback['id']}",
        json={"action": "accept"},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"

    second_text = (
        "Last week our team met a B2B sales coach. He has worked with Fortune 500 companies "
        "and helped us improve our sales process. Next week we will review the training together."
    )
    saved_second = _save(client, session_id, second_text)
    assert saved_second["revision"]["version"] == 2
    assert saved_second["metrics"]["native_ratio"] == 0
    second_eval = client.post(
        f"/api/v1/writing/sessions/{session_id}/evaluate",
        json={},
    )
    assert second_eval.status_code == 201, second_eval.text
    assert second_eval.json()["attempt"]["target_coverage"] == 1.0

    revisions = client.get(f"/api/v1/writing/sessions/{session_id}/revisions").json()
    assert [item["version"] for item in revisions] == [2, 1]
    refreshed = client.get(f"/api/v1/writing/sessions/{session_id}").json()
    assert len(refreshed["attempts"]) == 2
    assert len(refreshed["trend"]) == 2
    assert refreshed["trend"][1]["native_ratio"] < refreshed["trend"][0]["native_ratio"]
    assert len(refreshed["feedback"]) >= 2
    assert any(item["status"] == "accepted" for item in refreshed["feedback"])


def test_item_usage_reuse_rate_and_coverage(client, cleanup_writing):
    session_ids, _ = cleanup_writing
    prompt = _prompt(client, "topic_response", "word")
    panel = _create_session(client, prompt["id"])
    session_id = panel["session"]["id"]
    session_ids.append(session_id)

    items = client.get("/api/v1/writing/items", params={"q": "courage", "limit": 20}).json()
    item = next(entry for entry in items["items"] if entry["item_type"] == "word")
    payload = {
        "source_module": item["source_module"],
        "content_item_id": item["content_item_id"],
        "anchor_id": item["anchor_id"],
        "item_type": item["item_type"],
        "text": item["text"],
    }
    first = client.post(f"/api/v1/writing/sessions/{session_id}/items", json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["item"]["count"] == 1
    second = client.post(f"/api/v1/writing/sessions/{session_id}/items", json=payload)
    assert second.status_code == 201, second.text
    assert second.json()["item"]["count"] == 2

    _save(client, session_id, "Courage is important in sales, and boldness comes second.")
    evaluated = client.post(f"/api/v1/writing/sessions/{session_id}/evaluate", json={})
    assert evaluated.status_code == 201, evaluated.text
    assert evaluated.json()["usage"]["inserted_items"] == 1
    assert evaluated.json()["usage"]["used_items"] == 1
    assert evaluated.json()["usage"]["reuse_rate"] == 1.0

    usage = client.get(f"/api/v1/writing/sessions/{session_id}/items").json()
    assert usage["summary"]["inserted_items"] == 1
    assert usage["summary"]["used_items"] == 1
    assert usage["summary"]["by_module"][item["source_module"]]["used"] == 1
    assert any(target["present"] for target in usage["summary"]["targets"])


def test_writing_events_are_idempotent(client, engine, cleanup_writing):
    session_ids, _ = cleanup_writing
    prompt = _prompt(client, "retell", "paragraph")
    panel = _create_session(client, prompt["id"])
    session_id = panel["session"]["id"]
    session_ids.append(session_id)
    source = client.get("/api/v1/writing/items", params={"module": "reading", "limit": 1}).json()["items"][0]
    events = [
        {
            "client_event_id": f"evt-{uuid.uuid4().hex}",
            "event_type": "metric_view",
            "metric_version": "writing-metrics-1.0",
            "payload": {"panel": "metrics"},
        },
        {
            "client_event_id": f"evt-{uuid.uuid4().hex}",
            "event_type": "source_jump",
            "content_item_id": source["content_item_id"],
            "annotation_id": source["anchor_id"],
            "metric_version": "writing-metrics-1.0",
            "payload": {"target": "reading"},
        },
    ]
    first = client.post(
        f"/api/v1/writing/sessions/{session_id}/events",
        json={"events": events},
    )
    assert first.status_code == 201, first.text
    assert first.json()["accepted"] == 2
    duplicate = client.post(
        f"/api/v1/writing/sessions/{session_id}/events",
        json={"events": events},
    )
    assert duplicate.status_code == 201, duplicate.text
    assert duplicate.json()["accepted"] == 0
    assert duplicate.json()["duplicates"] == 2

    with engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT event_type, module_id, content_item_id, annotation_id, prompt_id,
                       draft_id, metric_version
                FROM writing.events WHERE session_id = CAST(:sid AS uuid)
                ORDER BY seq
                """
            ),
            {"sid": session_id},
        ).mappings().all()
    assert len(rows) == 3  # session_open + two ingested events
    source_jump = next(row for row in rows if row["event_type"] == "source_jump")
    assert source_jump["module_id"] == "writing"
    assert source_jump["content_item_id"] == source["content_item_id"]
    assert source_jump["annotation_id"] == source["anchor_id"]
    assert str(source_jump["prompt_id"]) == prompt["id"]
    assert str(source_jump["draft_id"]) is None or source_jump["draft_id"] is None
    assert source_jump["metric_version"] == "writing-metrics-1.0"


def test_session_idempotency_and_validation(client, cleanup_writing):
    session_ids, _ = cleanup_writing
    prompt = _prompt(client, "personal_narrative", "short")
    anonymous_id = str(uuid.uuid4())
    payload = {
        "prompt_id": prompt["id"],
        "anonymous_id": anonymous_id,
        "client_session_id": f"idem-{uuid.uuid4().hex}",
    }
    first = client.post("/api/v1/writing/sessions", json=payload)
    assert first.status_code == 201, first.text
    second = client.post("/api/v1/writing/sessions", json=payload)
    assert second.status_code == 201, second.text
    assert second.json()["session"]["id"] == first.json()["session"]["id"]
    session_id = first.json()["session"]["id"]
    session_ids.append(session_id)

    assert client.get(f"/api/v1/writing/sessions/{uuid.uuid4()}").status_code == 404
    empty_eval = client.post(f"/api/v1/writing/sessions/{session_id}/evaluate", json={})
    assert empty_eval.status_code == 422
    assert client.patch(
        f"/api/v1/writing/feedback/{uuid.uuid4()}", json={"action": "dismiss"}
    ).status_code == 404
    bad_module = client.get("/api/v1/writing/items", params={"module": "math"})
    assert bad_module.status_code == 422
    missing_prompt = client.post(
        "/api/v1/writing/sessions",
        json={"prompt_id": str(uuid.uuid4()), "anonymous_id": str(uuid.uuid4())},
    )
    assert missing_prompt.status_code == 404


def test_metrics_are_deterministic_and_explainable():
    text_value = "I think it is good. It is good. 这是一个测试。"
    targets = [{"text": "good", "example": "good"}]
    first = metrics.compute_metrics(text_value, targets)
    second = metrics.compute_metrics(text_value, targets)
    assert first == second
    assert first["word_count"] == 8
    assert first["cjk_chars"] > 0
    assert first["native_ratio"] > 0
    assert first["ttr"] == 0.625
    assert first["target_coverage"] == 1.0
    assert {item["metric"] for item in first["explanations"]} >= {
        "native_ratio", "ttr", "msttr", "avg_sentence_length", "target_coverage",
        "repetition", "spelling",
    }
    diff = metrics.diff_content("I like this task.", "I really like this new task.")
    assert diff["added_words"] > 0
    assert "new" in diff["added"]
    feedback = metrics.build_feedback(text_value, first, targets)
    assert 1 <= len(feedback) <= 2
    assert all(item["suggestion"] for item in feedback)
