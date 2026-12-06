"""Read-only masked export and DuckDB baseline tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import psycopg
import pytest
from scripts.research_export import connect_readonly

pytestmark = pytest.mark.api

ROOT = Path(__file__).resolve().parents[1]


def _dsn() -> str:
    value = os.environ.get("TEST_DATABASE_URL", "postgresql:///langlab_test")
    return value.replace("postgresql+psycopg://", "postgresql://", 1)


def test_export_refuses_remote_database(monkeypatch):
    monkeypatch.delenv("RESEARCH_EXPORT_ALLOW_REMOTE", raising=False)
    with pytest.raises(SystemExit, match="non-loopback"):
        connect_readonly("postgresql://reader@10.20.30.40:5432/langlab")


def test_masked_export_duckdb_views_and_baseline(client, tmp_path):
    anonymous_id = str(uuid.uuid4())
    consent = client.post(
        "/api/v1/research/consent",
        json={
            "action": "opt_in",
            "anonymous_id": anonymous_id,
            "client_event_id": f"consent-{uuid.uuid4()}",
            "data_uses": ["learning_analytics", "research_exports"],
            "retention_days": 90,
            "contact_email": f"export-{uuid.uuid4().hex}@example.test",
        },
    ).json()
    research_id = consent["research_id"]
    effective_at = datetime.fromisoformat(consent["effective_at"])

    pre_consent_event_id = str(uuid.uuid4())
    with psycopg.connect(_dsn()) as pg:
        pg.execute(
            """
            INSERT INTO core.activity_events
                (id, schema_version, module_id, session_id, client_event_id,
                 event_type, payload, research_id, client_ts, created_at)
            VALUES
                (%s, '2.0', 'subtitles', %s, %s, 'subtitle_fold', '{}'::jsonb,
                 %s, %s, %s)
            """,
            (
                pre_consent_event_id,
                str(uuid.uuid4()),
                f"pre-consent-{uuid.uuid4()}",
                research_id,
                effective_at - timedelta(hours=1),
                effective_at - timedelta(hours=1),
            ),
        )
        pg.commit()

    session_id = str(uuid.uuid4())
    event = {
        "client_event_id": f"subtitle-{uuid.uuid4()}",
        "event_type": "subtitle_fold",
        "schema_version": "2.0",
        "client_ts": "2026-12-01T00:00:00Z",
    }
    ingested = client.post(
        "/api/v1/subtitles/events",
        json={
            "session_id": session_id,
            "anonymous_id": anonymous_id,
            "events": [event],
        },
    )
    assert ingested.status_code == 201, ingested.text

    assessment = client.post(
        "/api/v1/research/assessments",
        json={
            "anonymous_id": anonymous_id,
            "module": "speaking",
            "kind": "delayed",
            "instrument": "retention-check",
            "instrument_version": "1.0",
            "client_assessment_id": f"assessment-{uuid.uuid4()}",
        },
    )
    assert assessment.status_code == 201, assessment.text

    day = date.today().isoformat()
    out = tmp_path / "exports"
    command = [
        sys.executable,
        "scripts/research_export.py",
        "--database-url",
        _dsn(),
        "--start",
        day,
        "--end",
        day,
        "--out",
        str(out),
        "--record",
    ]
    completed = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert completed.returncode == 0, completed.stderr
    summary = json.loads(completed.stdout.strip().splitlines()[-1])
    assert summary["rows"]["events"] >= 1
    assert summary["rows"]["assessments"] >= 1

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["masked"] is True
    assert manifest["pii_included"] is False
    assert manifest["start"] == day
    assert "sha256" in manifest["datasets"]["events"]

    connection = duckdb.connect(str(out / "research.duckdb"), read_only=True)
    try:
        views = {
            row[0]
            for row in connection.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_type = 'VIEW'"
            ).fetchall()
        }
        assert {
            "events",
            "listening_events",
            "speaking_attempts",
            "assessments",
            "outcomes",
            "metric_snapshots",
            "consent_summary",
        } <= views
        dictionary = connection.execute(
            "SELECT dataset FROM data_dictionary ORDER BY dataset"
        ).fetchall()
        assert len(dictionary) == 7
        exported_ids = {
            row[0] for row in connection.execute("SELECT DISTINCT research_id FROM events").fetchall()
        }
        assert research_id in exported_ids
        assert all(str(value).startswith("rs_") for value in exported_ids)
        exported_event_ids = {
            str(row[0]) for row in connection.execute("SELECT event_id FROM events").fetchall()
        }
        assert pre_consent_event_id not in exported_event_ids
        assert anonymous_id not in exported_ids
        columns = [
            row[0]
            for row in connection.execute("DESCRIBE events").fetchall()
        ]
        assert "research_id" in columns
        assert "anonymous_id" not in columns
        assert "user_id" not in columns
        assert "email" not in columns
        assessment_ids = {
            row[0]
            for row in connection.execute(
                "SELECT DISTINCT research_id FROM assessments"
            ).fetchall()
        }
        assert research_id in assessment_ids
    finally:
        connection.close()

    baseline = subprocess.run(
        [sys.executable, "scripts/research_baseline.py", "--exports", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert baseline.returncode == 0, baseline.stderr
    payload = json.loads((out / "baseline.json").read_text(encoding="utf-8"))
    assert payload["masked"] is True
    assert payload["pii_included"] is False
    assert payload["speaking"]["status"] in {"ok", "no_data"}
    assert payload["listening"]["status"] in {"ok", "no_data"}
    assert payload["window"] == {"start": day, "end": day}

    checksum_manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    tampered = out / "consent_summary.parquet"
    original = tampered.read_bytes()
    tampered.write_bytes(original + b"\x00")
    try:
        tampered_run = subprocess.run(
            [sys.executable, "scripts/research_baseline.py", "--exports", str(out)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    finally:
        tampered.write_bytes(original)
    assert tampered_run.returncode != 0
    assert "checksum mismatch" in tampered_run.stderr

    with __import__("psycopg").connect(_dsn()) as pg:
        recorded = pg.execute(
            "SELECT count(*) FROM research.data_exports WHERE export_key LIKE %s",
            (f"{day}_{day}_%",),
        ).fetchone()[0]
        assert recorded == 7
        pg.execute("DELETE FROM research.data_exports WHERE export_key LIKE %s", (f"{day}_{day}_%",))
        pg.commit()
    assert checksum_manifest["datasets"]["events"]["sha256"]
