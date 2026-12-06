"""Database connection helpers for the langlab API."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Connection

from .settings import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)


def get_conn() -> Iterator[Connection]:
    with engine.connect() as conn:
        yield conn
