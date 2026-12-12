"""Shared fixtures: real PostgreSQL database + API client.

The test database is ``TEST_DATABASE_URL`` (default ``langlab_test``). If it is
empty it is created, migrated and seeded automatically, so ``pytest`` works on
a clean checkout without a manual setup step. Existing data is never dropped.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEST_URL = "postgresql:///langlab_test"
TEST_URL = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_URL)
PLAIN_URL = TEST_URL.replace("postgresql+psycopg://", "postgresql://", 1)
SA_URL = PLAIN_URL.replace("postgresql://", "postgresql+psycopg://", 1)
MAGIC_LINK_LOG = Path("/tmp/langlab-test-magic-links.log")

os.environ["DATABASE_URL"] = SA_URL
os.environ.setdefault("LANG_LAB_ENV", "test")
os.environ.setdefault("EMAIL_ADAPTER", "console")
os.environ.setdefault("RESEARCH_PII_KEY", "test-research-pii-key")
os.environ.setdefault("MAGIC_LINK_LOG_PATH", str(MAGIC_LINK_LOG))
os.environ.setdefault("APP_BASE_URL", "http://testserver")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "100000")
os.environ.setdefault("MAGIC_LINK_PER_EMAIL_PER_HOUR", "1000")
os.environ.setdefault("MAGIC_LINK_PER_IP_PER_HOUR", "1000")
os.environ.setdefault("LANG_LAB_MEDIA_ROOT", "/tmp/langlab-media-unavailable")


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


def _current_revision() -> str | None:
    with psycopg.connect(PLAIN_URL, connect_timeout=5) as conn:
        try:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        except psycopg.errors.UndefinedTable:
            return None
    return row[0] if row else None


def _run_alembic(*args: str) -> None:
    env = dict(os.environ)
    env["DATABASE_URL"] = PLAIN_URL
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"alembic {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}")


def _migrate_database() -> None:
    if _current_revision() is None:
        _run_alembic("stamp", "0001_baseline")
    _run_alembic("upgrade", "head")


def _run_seed(script: str) -> None:
    env = dict(os.environ)
    env["DATABASE_URL"] = PLAIN_URL
    env.setdefault("LANG_LAB_MEDIA_ROOT", "/tmp/langlab-media-unavailable")
    result = subprocess.run(
        [sys.executable, str(ROOT / script)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"{script} failed:\n{result.stdout}\n{result.stderr}")


def _prepare_database() -> None:
    _ensure_database()
    if not _seeded():
        schema = (ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
        with psycopg.connect(PLAIN_URL, autocommit=True) as conn:
            conn.execute(schema)
        _run_seed("db/seed_seg01.py")
    _migrate_database()
    # Domain seeds need the 0003 schemas, so they run after migrations. Both are
    # idempotent and preserve human-verified alignment units.
    _run_seed("db/seed_listening.py")
    _run_seed("db/seed_domains.py")
    _run_seed("scripts/reading_pipeline.py")
    _run_seed("scripts/seed_guidance.py")
    _run_seed("scripts/seed_writing.py")
    _run_seed("scripts/seed_language.py")
    _run_seed("scripts/seed_workbench.py")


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


def _latest_magic_link(email: str) -> tuple[str, str]:
    from api.settings import settings

    path = Path(settings.magic_link_log_path)
    if not path.is_absolute():
        path = ROOT / path
    for line in reversed(path.read_text(encoding="utf-8").splitlines()):
        record = json.loads(line)
        if record.get("to") == email:
            link = record["link"]
            token = parse_qs(urlparse(link).query)["token"][0]
            return link, token
    raise AssertionError(f"no magic link logged for {email}")


@pytest.fixture()
def magic_link():
    return _latest_magic_link


@pytest.fixture()
def auth_login(client, engine):
    from api.auth import reset_auth_rate_limits

    reset_auth_rate_limits()
    created: set[str] = set()

    def login(email: str | None = None, *, test_client=None) -> dict:
        active_client = test_client or client
        address = email or f"auth-{uuid4().hex}@example.test"
        requested = active_client.post("/api/v1/auth/magic-link/request", json={"email": address})
        assert requested.status_code == 202, requested.text
        link, token = _latest_magic_link(address)
        parsed = urlparse(link)
        target = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        verified = active_client.get(target, follow_redirects=False)
        assert verified.status_code == 303, verified.text
        me = active_client.get("/api/v1/auth/me")
        assert me.status_code == 200, me.text
        payload = me.json()
        created.add(payload["user"]["id"])
        return {
            "client": active_client,
            "email": address,
            "link": link,
            "token": token,
            "user_id": payload["user"]["id"],
            "csrf": active_client.cookies.get("langlab_csrf"),
            "set_cookie": verified.headers.get_list("set-cookie"),
            "me": payload,
        }

    yield login
    if created:
        with engine.begin() as connection:
            for user_id in created:
                connection.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})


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
