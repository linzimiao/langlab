"""Settings must fail fast instead of falling back to a public PII key."""

from __future__ import annotations

import pytest
from api.settings import Settings


def test_research_key_is_required_outside_local(monkeypatch):
    monkeypatch.setenv("LANG_LAB_ENV", "production")
    monkeypatch.delenv("RESEARCH_PII_KEY", raising=False)
    with pytest.raises(RuntimeError, match="RESEARCH_PII_KEY"):
        Settings.from_env()

    monkeypatch.setenv("LANG_LAB_ENV", "ci")
    with pytest.raises(RuntimeError, match="RESEARCH_PII_KEY"):
        Settings.from_env()


def test_blank_research_key_counts_as_missing(monkeypatch):
    monkeypatch.setenv("LANG_LAB_ENV", "production")
    monkeypatch.setenv("RESEARCH_PII_KEY", "   ")
    with pytest.raises(RuntimeError, match="RESEARCH_PII_KEY"):
        Settings.from_env()


def test_explicit_research_key_is_used(monkeypatch):
    monkeypatch.setenv("LANG_LAB_ENV", "production")
    monkeypatch.setenv("RESEARCH_PII_KEY", "operator-provided-secret")
    assert Settings.from_env().research_pii_key == "operator-provided-secret"


def test_local_development_keeps_a_local_default(monkeypatch):
    monkeypatch.setenv("LANG_LAB_ENV", "local")
    monkeypatch.delenv("RESEARCH_PII_KEY", raising=False)
    key = Settings.from_env().research_pii_key
    assert key == "local-dev-research-pii-key-not-for-production"
