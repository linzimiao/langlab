"""Environment-driven settings for the LangLab API.

v0.1 intentionally uses a small dataclass instead of pydantic-settings: the
surface is tiny and one less dependency keeps the runtime honest.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def normalize_database_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def _int(name: str, default: int) -> int:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    env: str
    cors_origins: tuple[str, ...]
    rate_limit_per_minute: int
    max_request_bytes: int
    enable_demo_writes: bool
    log_level: str

    @classmethod
    def from_env(cls) -> Settings:
        origins = tuple(
            origin.strip()
            for origin in os.environ.get("CORS_ORIGINS", "").split(",")
            if origin.strip()
        )
        return cls(
            database_url=normalize_database_url(
                os.environ.get("DATABASE_URL", "postgresql+psycopg:///langlab")
            ),
            env=os.environ.get("LANG_LAB_ENV", "local"),
            cors_origins=origins,
            rate_limit_per_minute=_int("RATE_LIMIT_PER_MINUTE", 120),
            max_request_bytes=_int("MAX_REQUEST_BYTES", 1_048_576),
            enable_demo_writes=_bool("ENABLE_DEMO_WRITES", True),
            log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        )


settings = Settings.from_env()
