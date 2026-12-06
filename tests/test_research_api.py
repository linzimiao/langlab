"""Research measurement foundation: consent, flags, dictionary, quality and admin."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from api.main import app
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

pytestmark = pytest.mark.api

RESEARCH_ID = re.compile(r"^rs_[0-9a-f]{32}$")


@pytest.fixture()
def subjects(engine):
    created: list[str] = []
    yield created
    if created:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "DELETE FROM research.subjects s WHERE s.research_id = ANY(:ids) "
                    "AND NOT EXISTS (SELECT 1 FROM research.consents c "
                    "WHERE c.subject_id = s.id)"
                ),
                {"ids": created},
            )


@pytest.fixture()
def admin(client, engine, auth_login):
    with TestClient(app) as admin_client:
        session = auth_login(test_client=admin_client)
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE users SET role = 'admin' WHERE id = :uid"),
                {"uid": session["user_id"]},
            )
        session["client"] = admin_client
        yield session


def _headers(session) -> dict:
    return {"x-csrf-token": session["csrf"]}


def _opt_in(client, subjects, *, email: str | None = None, data_uses=None) -> dict:
    anonymous_id = str(uuid.uuid4())
    payload = {
        "action": "opt_in",
        "anonymous_id": anonymous_id,
        "client_event_id": f"consent-{uuid.uuid4()}",
        "data_uses": data_uses or ["learning_analytics", "research_exports"],
        "retention_days": 180,
    }
    if email:
        payload["contact_email"] = email
    response = client.post("/api/v1/research/consent", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert RESEARCH_ID.match(body["research_id"])
    subjects.append(body["research_id"])
    body["anonymous_id"] = anonymous_id
    return body


def test_capabilities_and_metric_dictionary(client):
    capabilities = client.get("/api/v1/research/capabilities")
    assert capabilities.status_code == 200
    assert capabilities.json()["maturity"] == "measurement-foundation"

    response = client.get("/api/v1/research/metrics")
    assert response.status_code == 200
    metrics = {item["key"]: item for item in response.json()}
    assert len(metrics) == 12
    north_star = metrics["north_star.delayed_retention_gain_per_hour"]
    assert north_star["kind"] == "north_star"
    assert north_star["unit"] == "points_per_hour"
    assert north_star["denominator"] == "sum(study_hours)"
    assert "21–35" in north_star["window"]
    assert north_star["missing_policy"]
    assert north_star["sql"]
    assert {"listening.comprehension_gain", "speaking.similarity", "speaking.fluency",
            "reading.comprehension", "writing.quality", "guidance.helpfulness"} <= set(metrics)
    assert {"guardrail.exit_rate", "guardrail.cognitive_load", "guardrail.fairness_gap",
            "guardrail.privacy_complaints"} <= set(metrics)
    assert metrics["speaking.similarity"]["direction"] == "higher_better"
    assert metrics["guardrail.exit_rate"]["direction"] == "lower_better"


def test_consent_lifecycle_pii_vault_and_append_only(client, engine, subjects):
    anonymous_id = str(uuid.uuid4())
    initial = client.get("/api/v1/research/consent", params={"anonymous_id": anonymous_id})
    assert initial.status_code == 200
    assert initial.json()["status"] == "not_consented"
    assert initial.json()["research_id"] is None

    email = f"pii-{uuid.uuid4().hex}@example.test"
    opted_in = _opt_in(client, subjects, email=email)
    anonymous_id = opted_in["anonymous_id"]
    research_id = opted_in["research_id"]
    assert opted_in["status"] == "opted_in"
    assert opted_in["learning_unaffected"] is True
    assert opted_in["retention_days"] == 180
    assert opted_in["expires_at"] is not None
    assert opted_in["data_uses"] == ["learning_analytics", "research_exports"]

    fetched = client.get(
        "/api/v1/research/consent", params={"research_id": research_id}
    )
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "opted_in"

    with engine.connect() as connection:
        vault = connection.execute(
            text(
                "SELECT v.ciphertext FROM research.pii_vault v "
                "JOIN research.subjects s ON s.id = v.subject_id "
                "WHERE s.research_id = :rid AND v.field = 'email'"
            ),
            {"rid": research_id},
        ).scalar_one()
        actions = connection.execute(
            text(
                "SELECT count(*) FROM research.consents c "
                "JOIN research.subjects s ON s.id = c.subject_id "
                "WHERE s.research_id = :rid"
            ),
            {"rid": research_id},
        ).scalar_one()
    assert email not in bytes(vault).decode("ascii", errors="ignore")
    assert email.split("@")[0] not in bytes(vault).decode("ascii", errors="ignore")
    assert actions == 1

    retention = client.post(
        "/api/v1/research/consent",
        json={
            "action": "retention_update",
            "anonymous_id": anonymous_id,
            "retention_days": 90,
            "client_event_id": f"consent-{uuid.uuid4()}",
        },
    )
    assert retention.status_code == 200, retention.text
    assert retention.json()["status"] == "opted_in"
    assert retention.json()["retention_days"] == 90
    with engine.connect() as connection:
        consented_retention = connection.execute(
            text(
                "SELECT retention_days FROM research.consented_subjects "
                "WHERE research_id = :rid"
            ),
            {"rid": research_id},
        ).scalar_one()
    assert consented_retention == 90

    opt_out = client.post(
        "/api/v1/research/consent",
        json={
            "action": "opt_out",
            "anonymous_id": anonymous_id,
            "client_event_id": f"consent-{uuid.uuid4()}",
        },
    )
    assert opt_out.status_code == 200, opt_out.text
    assert opt_out.json()["status"] == "opted_out"
    assert opt_out.json()["data_uses"] == []
    assert opt_out.json()["learning_unaffected"] is True
    with engine.connect() as connection:
        opted_out_rows = connection.execute(
            text(
                "SELECT count(*) FROM research.consented_subjects "
                "WHERE research_id = :rid"
            ),
            {"rid": research_id},
        ).scalar_one()
    assert opted_out_rows == 0

    withdrawn = client.post(
        "/api/v1/research/consent",
        json={
            "action": "withdraw",
            "anonymous_id": anonymous_id,
            "client_event_id": f"consent-{uuid.uuid4()}",
        },
    )
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "withdrawn"

    duplicate = client.post(
        "/api/v1/research/consent",
        json={
            "action": "withdraw",
            "anonymous_id": anonymous_id,
            "client_event_id": withdrawn.json()["status"] + "-not-a-real-id",
        },
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "withdrawn"

    invalid = client.post(
        "/api/v1/research/consent",
        json={
            "action": "opt_in",
            "anonymous_id": anonymous_id,
            "client_event_id": f"consent-{uuid.uuid4()}",
            "data_uses": ["sell_data"],
        },
    )
    assert invalid.status_code == 422

    bad_email = client.post(
        "/api/v1/research/consent",
        json={
            "action": "opt_out",
            "anonymous_id": anonymous_id,
            "client_event_id": f"consent-{uuid.uuid4()}",
            "contact_email": "not-an-email",
        },
    )
    assert bad_email.status_code == 422

    with pytest.raises(DatabaseError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE research.consents SET action = 'opt_in' "
                    "WHERE subject_id = (SELECT id FROM research.subjects "
                    "WHERE research_id = :rid)"
                ),
                {"rid": research_id},
            )


def test_flags_assignment_and_exposure(client, engine, admin, subjects):
    anonymous_id = str(uuid.uuid4())
    before = client.get("/api/v1/research/flags", params={"anonymous_id": anonymous_id})
    assert before.status_code == 200
    assert before.json()["flags"]["speaking.reverse"]["enabled"] is True
    assert before.json()["flags"]["speaking.reverse"]["variant"] == "reverse_on"
    assert before.json()["flags"]["speaking.reverse"]["source"] == "flag"

    consented = _opt_in(client, subjects)
    anonymous_id = consented["anonymous_id"]
    research_id = consented["research_id"]

    draft_exposure = client.post(
        "/api/v1/research/exposures",
        json={
            "flag_key": "speaking.reverse",
            "anonymous_id": anonymous_id,
            "surface": "speaking.practice",
            "client_event_id": f"exposure-{uuid.uuid4()}",
        },
    )
    assert draft_exposure.status_code == 201
    assert draft_exposure.json()["recorded"] is False
    assert draft_exposure.json()["reason"] == "experiment_not_running"

    started = admin["client"].patch(
        "/api/v1/research/admin/experiments/exp-speaking-reverse",
        json={"status": "running"},
        headers=_headers(admin),
    )
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "running"
    assert started.json()["primary_metric"] == "speaking.similarity"
    assert {variant["key"] for variant in started.json()["variants"]} == {
        "control",
        "reverse_on",
    }

    try:
        flags = client.get("/api/v1/research/flags", params={"anonymous_id": anonymous_id})
        assert flags.status_code == 200
        resolved = flags.json()["flags"]["speaking.reverse"]
        assert resolved["source"] == "experiment"
        assert resolved["experiment_key"] == "exp-speaking-reverse"
        assert resolved["variant"] in {"control", "reverse_on"}
        again = client.get("/api/v1/research/flags", params={"anonymous_id": anonymous_id})
        assert again.json()["flags"]["speaking.reverse"]["variant"] == resolved["variant"]

        first = client.post(
            "/api/v1/research/exposures",
            json={
                "flag_key": "speaking.reverse",
                "anonymous_id": anonymous_id,
                "surface": "speaking.practice",
                "client_event_id": f"exposure-{uuid.uuid4()}",
            },
        )
        assert first.status_code == 201, first.text
        assert first.json()["recorded"] is True
        assert first.json()["variant"] == resolved["variant"]
        second = client.post(
            "/api/v1/research/exposures",
            json={
                "flag_key": "speaking.reverse",
                "anonymous_id": anonymous_id,
                "surface": "speaking.practice",
                "client_event_id": f"exposure-{uuid.uuid4()}",
            },
        )
        assert second.status_code == 201
        assert second.json()["recorded"] is True

        with engine.connect() as connection:
            exposures = connection.execute(
                text(
                    "SELECT count(*) FROM research.exposures x "
                    "JOIN research.experiments e ON e.id = x.experiment_id "
                    "WHERE x.research_id = :rid AND e.key = 'exp-speaking-reverse'"
                ),
                {"rid": research_id},
            ).scalar_one()
            assignments = connection.execute(
                text(
                    "SELECT count(*) FROM research.assignments "
                    "WHERE research_id = :rid"
                ),
                {"rid": research_id},
            ).scalar_one()
        assert exposures == 2
        assert assignments == 1
    finally:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE research.experiments SET status = 'draft', start_at = NULL, "
                    "end_at = NULL, stop_reason = NULL, traffic_fraction = 1 "
                    "WHERE key = 'exp-speaking-reverse'"
                )
            )

    with engine.connect() as connection:
        later = connection.execute(
            text(
                "SELECT status FROM research.experiments "
                "WHERE key = 'exp-speaking-reverse'"
            )
        ).scalar_one()
    assert later == "draft"


def test_assessments_outcomes_and_snapshots(client, admin, subjects):
    consented = _opt_in(client, subjects)
    anonymous_id = consented["anonymous_id"]
    research_id = consented["research_id"]

    assessment_payload = {
        "anonymous_id": anonymous_id,
        "module": "speaking",
        "kind": "pre",
        "instrument": "speaking-placement",
        "instrument_version": "1.0",
        "client_assessment_id": f"assessment-{uuid.uuid4()}",
    }
    created = client.post("/api/v1/research/assessments", json=assessment_payload)
    assert created.status_code == 201, created.text
    assessment = created.json()
    assert assessment["research_id"] == research_id
    assert assessment["status"] == "scheduled"
    duplicate = client.post("/api/v1/research/assessments", json=assessment_payload)
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == assessment["id"]

    completed_at = datetime.now(UTC) - timedelta(days=28)
    completed = client.patch(
        f"/api/v1/research/assessments/{assessment['id']}",
        params={"anonymous_id": anonymous_id},
        json={
            "status": "completed",
            "completed_at": completed_at.isoformat(),
            "score": 72,
            "max_score": 100,
            "responses": {"items": 24},
        },
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert completed.json()["completed_at"] is not None
    assert completed.json()["completed_at"].startswith(completed_at.date().isoformat())
    assert completed.json()["responses"] == {"items": 24}

    listed = client.get(
        "/api/v1/research/assessments", params={"anonymous_id": anonymous_id}
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [assessment["id"]]

    outcome = client.post(
        "/api/v1/research/outcomes",
        json={
            "anonymous_id": anonymous_id,
            "assessment_id": assessment["id"],
            "module": "speaking",
            "metric_key": "speaking.similarity",
            "value": 0.72,
            "unit": "score",
            "source": "assessment",
        },
    )
    assert outcome.status_code == 201, outcome.text
    assert outcome.json()["research_id"] == research_id
    assert outcome.json()["value"] == pytest.approx(0.72)

    invalid_metric = client.post(
        "/api/v1/research/outcomes",
        json={
            "anonymous_id": anonymous_id,
            "module": "speaking",
            "metric_key": "not.a.metric",
            "value": 1,
            "unit": "ratio",
        },
    )
    assert invalid_metric.status_code == 422

    snapshot = admin["client"].post(
        "/api/v1/research/admin/snapshots",
        json={
            "metric_key": "speaking.similarity",
            "period": "daily",
            "period_start": date.today().isoformat(),
            "value": 0.71,
            "numerator": 71,
            "denominator": 100,
            "sample_size": 12,
            "status": "ok",
            "dimensions": {"level": "sentence"},
        },
        headers=_headers(admin),
    )
    assert snapshot.status_code == 201, snapshot.text
    assert snapshot.json()["value"] == pytest.approx(0.71)

    computed = admin["client"].post(
        "/api/v1/research/admin/snapshots/compute",
        json={
            "period": "daily",
            "period_start": date.today().isoformat(),
            "metric_keys": ["platform.consent_rate", "speaking.similarity"],
        },
        headers=_headers(admin),
    )
    assert computed.status_code == 200, computed.text
    results = {row["metric_key"]: row for row in computed.json()}
    assert results["platform.consent_rate"]["status"] in {"ok", "insufficient_data"}
    assert results["speaking.similarity"]["status"] in {"ok", "insufficient_data"}

    stored = admin["client"].get(
        "/api/v1/research/admin/snapshots",
        params={"metric_key": "platform.consent_rate"},
    )
    assert stored.status_code == 200
    assert stored.json()


def test_event_schema_v2_and_daily_quality(client, engine, admin):
    anonymous_id = str(uuid.uuid4())
    session_id = str(uuid.uuid4())
    base_event = {
        "client_event_id": f"subtitle-{uuid.uuid4()}",
        "event_type": "subtitle_fold",
        "schema_version": "2.0",
        "client_ts": "2026-01-01T00:00:00Z",
        "payload": {"group_id": "fg-q", "collapsed": True},
    }
    rejected = client.post(
        "/api/v1/subtitles/events",
        json={
            "session_id": session_id,
            "anonymous_id": anonymous_id,
            "events": [{**base_event, "client_ts": None}],
        },
    )
    assert rejected.status_code == 422

    accepted = client.post(
        "/api/v1/subtitles/events",
        json={
            "session_id": session_id,
            "anonymous_id": anonymous_id,
            "events": [base_event],
        },
    )
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["accepted"] == 1
    duplicate = client.post(
        "/api/v1/subtitles/events",
        json={
            "session_id": session_id,
            "anonymous_id": anonymous_id,
            "events": [base_event],
        },
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["duplicates"] == 1

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT schema_version, client_ts, research_id FROM core.activity_events "
                "WHERE client_event_id = :cid"
            ),
            {"cid": base_event["client_event_id"]},
        ).one()
    assert row[0] == "2.0"
    assert row[1] is not None
    assert row[2] and RESEARCH_ID.match(row[2])

    run = admin["client"].post(
        "/api/v1/research/admin/quality/run",
        json={"day": date.today().isoformat()},
        headers=_headers(admin),
    )
    assert run.status_code == 200, run.text
    body = run.json()
    keys = {check["check_key"] for check in body["checks"]}
    assert {
        "events.volume",
        "events.missing_research_id",
        "events.missing_session",
        "events.invalid_schema",
        "events.clock_skew",
        "events.v2_missing_client_ts",
        "events.orphan_content",
        "events.orphan_annotation",
        "events.duplicate_attempts",
        "events.volume_outlier",
        "consent.policy_metadata",
        "consent.withdrawal_spike",
        "exports.missing_checksum",
    } <= keys
    clock_skew = next(check for check in body["checks"] if check["check_key"] == "events.clock_skew")
    assert clock_skew["observed"] >= 1
    v2_missing = next(
        check for check in body["checks"] if check["check_key"] == "events.v2_missing_client_ts"
    )
    assert v2_missing["observed"] == 0
    assert body["summary"]["by_status"]
    assert body["event_volume"]

    report = admin["client"].get("/api/v1/research/admin/quality", params={"days": 2})
    assert report.status_code == 200
    assert report.json()["days"] == 2


def test_admin_governance_overview_findings_and_no_pii(
    client, engine, admin, auth_login, subjects
):
    consented = _opt_in(client, subjects, email=f"dash-{uuid.uuid4().hex}@example.test")

    anonymous = client.get("/api/v1/research/admin/overview")
    assert anonymous.status_code == 401

    with TestClient(app) as learner_client:
        auth_login(test_client=learner_client)
        learner = learner_client.get("/api/v1/research/admin/overview")
        assert learner.status_code == 403

    overview = admin["client"].get(
        "/api/v1/research/admin/overview", params={"days": 30}
    )
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["days"] == 30
    assert {"generated_at", "event_volume", "module_usage", "quality", "consent",
            "exposures", "metrics", "experiments", "exports", "findings"} <= set(body)
    assert body["consent"]["opted_in"] >= 1
    assert body["consent"]["subjects"] >= 1
    assert isinstance(body["metrics"], list)
    assert all("metric_key" in metric for metric in body["metrics"])
    serialized = json.dumps(body)
    assert consented["research_id"] not in serialized
    assert "rs_" not in serialized
    assert "dash-" not in serialized
    assert "@example.test" not in serialized
    assert "user_id" not in json.dumps(body.get("consent", {}))

    finding_key = f"finding-{uuid.uuid4().hex[:12]}"
    created = admin["client"].post(
        "/api/v1/research/admin/findings",
        json={
            "finding_key": finding_key,
            "title": "Reverse practice shows no R0 harm",
            "conclusion": "Guardrails unchanged in the baseline window.",
            "effect_metric": "speaking.similarity",
            "sample_size": 24,
            "boundaries": "Descriptive R0 only.",
            "status": "draft",
        },
        headers=_headers(admin),
    )
    assert created.status_code == 201, created.text

    try:
        updated = admin["client"].patch(
            f"/api/v1/research/admin/findings/{finding_key}",
            json={"status": "published"},
            headers=_headers(admin),
        )
        assert updated.status_code == 200
        assert updated.json()["status"] == "published"
        listed = admin["client"].get(
            "/api/v1/research/admin/findings", params={"status": "published"}
        )
        assert any(item["finding_key"] == finding_key for item in listed.json())

        no_csrf = admin["client"].patch(
            "/api/v1/research/admin/flags/speaking.reverse",
            json={"enabled": False},
        )
        assert no_csrf.status_code == 403

        toggled = admin["client"].patch(
            "/api/v1/research/admin/flags/speaking.reverse",
            json={"enabled": False},
            headers=_headers(admin),
        )
        assert toggled.status_code == 200, toggled.text
        with engine.connect() as connection:
            enabled = connection.execute(
                text("SELECT enabled FROM research.feature_flags WHERE key = 'speaking.reverse'")
            ).scalar_one()
        assert enabled is False
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE research.feature_flags SET enabled = true WHERE key = 'speaking.reverse'")
            )
            connection.execute(
                text("DELETE FROM research.findings WHERE finding_key = :key"),
                {"key": finding_key},
            )

    restored = client.get(
        "/api/v1/research/flags", params={"anonymous_id": str(uuid.uuid4())}
    )
    assert restored.json()["flags"]["speaking.reverse"]["enabled"] is True


def test_retention_metadata_is_reported_not_enforced_by_learning(client, subjects):
    consented = _opt_in(client, subjects)
    before = client.get("/api/v1/speaking/capabilities")
    assert before.status_code == 200
    opt_out = client.post(
        "/api/v1/research/consent",
        json={
            "action": "opt_out",
            "anonymous_id": consented["anonymous_id"],
            "client_event_id": f"consent-{uuid.uuid4()}",
        },
    )
    assert opt_out.status_code == 200
    after = client.get("/api/v1/speaking/capabilities")
    assert after.status_code == 200
    assert before.json() == after.json()
    assert opt_out.json()["learning_unaffected"] is True
    assert opt_out.json()["status"] == "opted_out"
    assert opt_out.json()["data_uses"] == []
