"""Shared fixtures: real PostgreSQL database + API client.

The test database is ``TEST_DATABASE_URL`` (default ``langlab_test``). If it is
empty it is created, migrated and seeded automatically, so ``pytest`` works on
a clean checkout without a manual setup step. Existing data is never dropped.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg
import pytest
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEST_URL = "postgresql:///langlab_test"
TEST_URL = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_URL)
PLAIN_URL = TEST_URL.replace("postgresql+psycopg://", "postgresql://", 1)
SA_URL = PLAIN_URL.replace("postgresql://", "postgresql+psycopg://", 1)

os.environ["DATABASE_URL"] = SA_URL
os.environ.setdefault("LANG_LAB_ENV", "test")


def _conn_kwargs() -> dict:
    parsed = urlparse(PLAIN_URL)
    kwargs = {
        "dbname": (parsed.path or "/langlab_test").lstrip("/"),
        "user": parsed.username,
        "password": parsed.password,
        "host": parsed.hostname,
        "port": parsed.port,
    }
    return {key: value for key, value in kwargs.items() if value is not None}


def _ensure_database() -> None:
    kwargs = _conn_kwargs()
    dbname = kwargs["dbname"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", dbname):
        raise RuntimeError(f"unsafe test database name: {dbname!r}")
    try:
        with psycopg.connect(PLAIN_URL, connect_timeout=5):
            return
    except psycopg.OperationalError as exc:
        if exc.sqlstate != "3D000":  # invalid_catalog_name
            raise
    maintenance = dict(kwargs)
    maintenance["dbname"] = "postgres"
    maintenance["autocommit"] = True
    with psycopg.connect(**maintenance) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')


def _seeded() -> bool:
    try:
        with psycopg.connect(PLAIN_URL, connect_timeout=5) as conn:
            count = conn.execute("SELECT count(*) FROM utterances").fetchone()[0]
            return count == 66
    except psycopg.errors.UndefinedTable:
        return False


def _prepare_database() -> None:
    _ensure_database()
    if _seeded():
        return
    schema = (ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(PLAIN_URL, autocommit=True) as conn:
        conn.execute(schema)
    env = dict(os.environ)
    env["DATABASE_URL"] = PLAIN_URL
    env.setdefault("LANG_LAB_MEDIA_ROOT", "/tmp/langlab-media-unavailable")
    result = subprocess.run(
        [sys.executable, str(ROOT / "db" / "seed_seg01.py")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"seed failed:\n{result.stdout}\n{result.stderr}")


@pytest.fixture(scope="session", autouse=True)
def prepared_database() -> None:
    _prepare_database()


@pytest.fixture(scope="session")
def engine():
    engine = create_engine(SA_URL, pool_pre_ping=True, future=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def conn(engine):
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture()
def client():
    from api.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def seed_ids(engine) -> dict:
    with engine.connect() as connection:
        row = connection.execute(
            text(
                """
                SELECT v.id AS video_id, s.id AS segment_id, w.id AS word_id,
                       wo.id AS occurrence_id, u.id AS utterance_id, sp.id AS speaker_id
                FROM video_sources v
                JOIN segments s ON s.video_source_id = v.id
                JOIN utterances u ON u.segment_id = s.id
                JOIN word_occurrences wo ON wo.utterance_id = u.id
                JOIN words w ON w.id = wo.word_id
                JOIN speakers sp ON sp.id = wo.speaker_id
                ORDER BY wo.idx
                LIMIT 1
                """
            )
        ).mappings().one()
    return {key: str(value) for key, value in dict(row).items()}
