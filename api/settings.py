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


def _research_pii_key(env: str) -> str:
    value = os.environ.get("RESEARCH_PII_KEY", "").strip()
    if value:
        return value
    if env == "local":
        return "local-dev-research-pii-key-not-for-production"
    raise RuntimeError(
        "RESEARCH_PII_KEY must be set when LANG_LAB_ENV is not 'local'"
    )


@dataclass(frozen=True)
class Settings:
    database_url: str
    env: str
    cors_origins: tuple[str, ...]
    rate_limit_per_minute: int
    max_request_bytes: int
    max_audio_bytes: int
    log_level: str
    app_base_url: str
    email_adapter: str
    magic_link_log_path: str
    smtp_host: str | None
    smtp_port: int
    smtp_username: str | None
    smtp_password: str | None
    smtp_from: str | None
    smtp_starttls: bool
    resend_api_key: str | None
    resend_from: str | None
    magic_link_ttl_minutes: int
    session_ttl_days: int
    magic_link_per_email_per_hour: int
    magic_link_per_ip_per_hour: int
    cookie_secure: bool
    research_pii_key: str
    research_export_dir: str
    research_consent_policy_version: str
    research_clock_skew_seconds: int

    @classmethod
    def from_env(cls) -> Settings:
        origins = tuple(
            origin.strip()
            for origin in os.environ.get("CORS_ORIGINS", "").split(",")
            if origin.strip()
        )
        env = os.environ.get("LANG_LAB_ENV", "local")
        return cls(
            database_url=normalize_database_url(
                os.environ.get("DATABASE_URL", "postgresql+psycopg:///langlab")
            ),
            env=env,
            cors_origins=origins,
            rate_limit_per_minute=_int("RATE_LIMIT_PER_MINUTE", 120),
            max_request_bytes=_int("MAX_REQUEST_BYTES", 1_048_576),
            max_audio_bytes=_int("MAX_AUDIO_BYTES", 10 * 1024 * 1024),
            log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
            app_base_url=os.environ.get("APP_BASE_URL", "http://127.0.0.1:8000").rstrip("/"),
            email_adapter=os.environ.get("EMAIL_ADAPTER", "console").strip().lower(),
            magic_link_log_path=os.environ.get("MAGIC_LINK_LOG_PATH", "logs/magic_links.log"),
            smtp_host=os.environ.get("SMTP_HOST") or None,
            smtp_port=_int("SMTP_PORT", 587),
            smtp_username=os.environ.get("SMTP_USERNAME") or None,
            smtp_password=os.environ.get("SMTP_PASSWORD") or None,
            smtp_from=os.environ.get("SMTP_FROM") or None,
            smtp_starttls=_bool("SMTP_STARTTLS", True),
            resend_api_key=os.environ.get("RESEND_API_KEY") or None,
            resend_from=os.environ.get("RESEND_FROM") or None,
            magic_link_ttl_minutes=_int("MAGIC_LINK_TTL_MINUTES", 15),
            session_ttl_days=_int("SESSION_TTL_DAYS", 7),
            magic_link_per_email_per_hour=_int("MAGIC_LINK_PER_EMAIL_PER_HOUR", 5),
            magic_link_per_ip_per_hour=_int("MAGIC_LINK_PER_IP_PER_HOUR", 20),
            cookie_secure=_bool("COOKIE_SECURE", env == "production"),
            research_pii_key=_research_pii_key(env),
            research_export_dir=os.environ.get("RESEARCH_EXPORT_DIR", "research_exports"),
            research_consent_policy_version=os.environ.get(
                "RESEARCH_CONSENT_POLICY_VERSION", "r0-1.0"
            ),
            research_clock_skew_seconds=_int("RESEARCH_CLOCK_SKEW_SECONDS", 300),
        )


settings = Settings.from_env()
