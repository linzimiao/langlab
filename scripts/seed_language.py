#!/usr/bin/env python3
"""Seed the language foundation data.

The JSON file ``data/language/packs_seed.json`` is the source of truth for the
registry, UI messages and assessment adapter declarations.  Existing content is
tagged ``en`` out of band in ``language.content_tags`` because the phase-2
public tables must not change.  Reruns are idempotent.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.settings import settings  # noqa: E402

SEED_PATH = ROOT / "data" / "language" / "packs_seed.json"

CONTENT_SOURCES = (
    ("material", "SELECT id::text AS content_id, COALESCE(language, 'en') AS language FROM core.materials"),
    ("segment", "SELECT id::text AS content_id, 'en' AS language FROM segments"),
    ("lexeme", "SELECT id::text AS content_id, COALESCE(language, 'en') AS language FROM core.lexemes"),
    ("phrase", "SELECT id::text AS content_id, COALESCE(language, 'en') AS language FROM core.phrases"),
    ("transcript", "SELECT id::text AS content_id, COALESCE(language, 'en') AS language FROM core.transcripts"),
    (
        "reading_document",
        "SELECT id::text AS content_id, COALESCE(language, 'en') AS language FROM reading.documents",
    ),
    ("writing_prompt", "SELECT id::text AS content_id, 'en' AS language FROM writing.prompts"),
    (
        "speaking_segment",
        "SELECT id::text AS content_id, COALESCE(language_tag, 'en') AS language "
        "FROM speaking.segments",
    ),
)


def _upsert_registry(conn, packs: list[dict]) -> None:
    # Insert without fallback first so self-references are satisfied in any order.
    for pack in packs:
        conn.execute(
            text(
                """
                INSERT INTO language.registry
                    (code, name, native_name, script, direction, version, status,
                     fallback, capabilities, metadata)
                VALUES
                    (:code, :name, :native_name, :script, :direction, :version, :status,
                     NULL, CAST(:capabilities AS jsonb), CAST(:metadata AS jsonb))
                ON CONFLICT (code) DO UPDATE SET
                    name = EXCLUDED.name,
                    native_name = EXCLUDED.native_name,
                    script = EXCLUDED.script,
                    direction = EXCLUDED.direction,
                    version = EXCLUDED.version,
                    status = EXCLUDED.status,
                    capabilities = EXCLUDED.capabilities,
                    metadata = EXCLUDED.metadata
                """
            ),
            {
                "code": pack["code"],
                "name": pack["name"],
                "native_name": pack["native_name"],
                "script": pack.get("script", "Latn"),
                "direction": pack.get("direction", "ltr"),
                "version": pack["version"],
                "status": pack["status"],
                "capabilities": json.dumps(pack["capabilities"], ensure_ascii=False),
                "metadata": json.dumps(
                    {
                        "ui_version": pack.get("ui_version"),
                        "fallback_declared": pack.get("fallback"),
                    },
                    ensure_ascii=False,
                ),
            },
        )
    for pack in packs:
        conn.execute(
            text("UPDATE language.registry SET fallback = :fallback WHERE code = :code"),
            {"fallback": pack.get("fallback"), "code": pack["code"]},
        )


def _upsert_messages(conn, language: str, version: str, messages: dict[str, str]) -> None:
    for key, value in messages.items():
        conn.execute(
            text(
                """
                INSERT INTO language.ui_messages (language, version, key, value, status, source)
                VALUES (:language, :version, :key, :value, 'active', 'seed')
                ON CONFLICT (language, version, key) DO UPDATE SET
                    value = EXCLUDED.value,
                    status = 'active',
                    source = 'seed'
                """
            ),
            {"language": language, "version": version, "key": key, "value": value},
        )
    conn.execute(
        text(
            """
            UPDATE language.ui_messages
            SET status = 'deprecated'
            WHERE language = :language AND version = :version AND source = 'seed'
              AND NOT (key = ANY(CAST(:keys AS text[])))
            """
        ),
        {"language": language, "version": version, "keys": list(messages)},
    )


def _upsert_adapters(conn, adapters: list[dict]) -> None:
    for adapter in adapters:
        conn.execute(
            text(
                """
                INSERT INTO language.assessment_adapters
                    (language, adapter_key, version, status, capabilities, config)
                VALUES
                    (:language, :key, :version, :status, :capabilities,
                     CAST(:config AS jsonb))
                ON CONFLICT (language, adapter_key) DO UPDATE SET
                    version = EXCLUDED.version,
                    status = EXCLUDED.status,
                    capabilities = EXCLUDED.capabilities,
                    config = EXCLUDED.config
                """
            ),
            {
                "language": adapter["language"],
                "key": adapter["key"],
                "version": adapter["version"],
                "status": adapter["status"],
                "capabilities": adapter.get("capabilities", []),
                "config": json.dumps(
                    {"description": adapter.get("description", "")}, ensure_ascii=False
                ),
            },
        )


def _tag_content(conn) -> int:
    conn.execute(text("DELETE FROM language.content_tags WHERE source = 'seed'"))
    tagged = 0
    for content_type, sql in CONTENT_SOURCES:
        rows = conn.execute(text(sql)).mappings()
        for row in rows:
            conn.execute(
                text(
                    """
                    INSERT INTO language.content_tags
                        (content_type, content_id, language, is_primary, source)
                    VALUES (:content_type, :content_id, :language, true, 'seed')
                    ON CONFLICT (content_type, content_id, language) DO UPDATE SET
                        is_primary = true,
                        source = 'seed'
                    """
                ),
                {
                    "content_type": content_type,
                    "content_id": row["content_id"],
                    "language": row["language"],
                },
            )
            tagged += 1
    return tagged


def main() -> None:
    payload = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    packs = payload["packs"]
    engine = create_engine(settings.database_url, future=True)
    with engine.begin() as conn:
        _upsert_registry(conn, packs)
        ui_total = 0
        for pack in packs:
            messages = payload["ui_messages"].get(pack["code"], {})
            _upsert_messages(conn, pack["code"], pack["ui_version"], messages)
            ui_total += len(messages)
        _upsert_adapters(conn, payload.get("assessment_adapters", []))
        tagged = _tag_content(conn)
        registry = conn.execute(text("SELECT count(*) FROM language.registry")).scalar_one()
        adapters = conn.execute(
            text("SELECT count(*) FROM language.assessment_adapters")
        ).scalar_one()
    print(
        f"language seed: {registry} packs, {ui_total} UI messages, "
        f"{adapters} adapters, {tagged} content tags"
    )


if __name__ == "__main__":
    main()
