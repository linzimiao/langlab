#!/usr/bin/env python3
"""Create a structure version that carries the 剪映 AI Chinese translations.

The 657 subtitle cues were grouped onto the 208 study sentences by
``db/seed_full_ai_subtitles.py`` with ``choose_boundaries`` (DP nearest to the
v1 sentence boundaries).  This script does not re-align anything: it copies the
current structure version into a new content version, attaches the existing
``translation_zh`` for every sentence, and leaves the pointer untouched until
``--publish`` is called after verification.  The old version and its rows stay
in place.  All translations are machine output and stay unverified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

try:
    from seed_core import uid
except ModuleNotFoundError:  # imported as db.seed_full_translations from tests
    from db.seed_core import uid

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("LANG_LAB_SEED_DATA", ROOT / "data" / "seed"))
DSN = os.environ.get("DATABASE_URL", "postgresql:///langlab")
MATERIAL = UUID(os.environ.get("LANG_LAB_FULL_MATERIAL", "d9987643-59a9-5608-b225-c6f3aedf3378"))
VERSION_KEY = "full-translations-jianying-ai-v1"
SOURCE = "jianying_ai_subtitles"
SENTENCE_COUNT = 208


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

COLUMNS = (
    "segment_uid",
    "material_content_item_uuid",
    "parent_uid",
    "level",
    "ordinal",
    "stable_key",
    "path",
    "start_ms",
    "end_ms",
    "start_token_ordinal",
    "end_token_ordinal",
    "timing_source",
    "char_start",
    "char_end",
    "text_surface",
    "text_normalized",
    "label",
    "language",
    "anchor_status",
    "alignment_unit_id",
    "primary_token_id",
    "knowledge_entry_id",
    "definition_ref",
    "source",
    "model_version",
    "confidence",
    "review_status",
    "derived_from_id",
    "flags",
    "metadata",
)


def translations() -> dict[int, dict]:
    payload = json.loads((DATA / "full_master_alignment.json").read_text(encoding="utf-8"))
    rows = payload["sentences"]
    if len(rows) != SENTENCE_COUNT:
        raise SystemExit(f"expected {SENTENCE_COUNT} sentences, got {len(rows)}")
    result = {}
    for row in rows:
        text = (row.get("translation_zh") or "").strip()
        if not text:
            raise SystemExit(f"sentence {row['idx']} has no machine translation")
        result[int(row["idx"])] = {
            "translation_zh": text,
            "source_cues": int(row["source_cues"]),
        }
    if sorted(result) != list(range(1, SENTENCE_COUNT + 1)):
        raise SystemExit("sentence ordinals are not 1..208")
    return result


def current_version(cur) -> dict:
    row = cur.execute(
        """
        SELECT cv.id, cv.version_no, cv.status, cv.payload
        FROM core.content_versions cv
        JOIN core.published_pointers p
          ON p.content_version_id = cv.id
         AND p.content_item_uuid = cv.content_item_uuid
         AND p.kind = 'structure'
         AND p.language = 'en'
        WHERE cv.content_item_uuid = %s AND cv.kind = 'structure'
        """,
        (MATERIAL,),
    ).fetchone()
    if row is None:
        raise SystemExit("no published structure version for the full material")
    return row


def create(conn) -> dict:
    with conn.cursor(row_factory=dict_row) as cur:
        current = current_version(cur)
        new_id = uid("structure-version", f"{MATERIAL}:{VERSION_KEY}")
        existing = cur.execute(
            "SELECT id, status, version_no FROM core.content_versions WHERE id = %s",
            (new_id,),
        ).fetchone()
        if existing and existing["status"] == "published":
            raise SystemExit(f"{new_id} is already published; nothing to create")

        source_id = current["id"]
        if existing:
            parent = cur.execute(
                "SELECT parent_version_id FROM core.content_versions WHERE id = %s",
                (new_id,),
            ).fetchone()
            if parent and parent["parent_version_id"]:
                source_id = parent["parent_version_id"]
            cur.execute("DELETE FROM core.structure_segments WHERE content_version_id = %s", (new_id,))
        version_no = cur.execute(
            "SELECT coalesce(max(version_no), 0) + 1 AS next_version_no FROM core.content_versions "
            "WHERE content_item_uuid = %s AND kind = 'structure'",
            (MATERIAL,),
        ).fetchone()["next_version_no"]

        source_rows = cur.execute(
            "SELECT * FROM core.structure_segments WHERE content_version_id = %s ORDER BY path",
            (source_id,),
        ).fetchall()
        if not source_rows:
            raise SystemExit(f"source version {source_id} has no structure rows")
        sentence_rows = [row for row in source_rows if row["level"] == "sentence"]
        if len(sentence_rows) != SENTENCE_COUNT:
            raise SystemExit(f"source has {len(sentence_rows)} sentences, expected {SENTENCE_COUNT}")

        by_ordinal = translations()
        payload = dict(current["payload"] or {})
        payload["translations"] = {
            str(row["segment_uid"]): by_ordinal[int(row["ordinal"])]["translation_zh"]
            for row in sentence_rows
        }
        payload["translation_source"] = SOURCE
        payload["translation_verification"] = "unverified"
        payload["translation_count"] = SENTENCE_COUNT
        payload["translation_revision"] = VERSION_KEY

        cur.execute(
            """
            INSERT INTO core.content_versions
                (id, content_item_uuid, kind, version_no, status, parent_version_id,
                 payload, content_hash, published_at)
            VALUES (%s, %s, 'structure', %s, 'reviewed', %s, %s, %s, NULL)
            ON CONFLICT (id) DO UPDATE
            SET status = 'reviewed', payload = EXCLUDED.payload,
                content_hash = EXCLUDED.content_hash, published_at = NULL
            """,
            (
                new_id,
                MATERIAL,
                version_no,
                current["id"],
                Jsonb(payload),
                sha256_text(json.dumps(payload, sort_keys=True, ensure_ascii=False)),
            ),
        )

        id_map = {
            row["id"]: uid("structure-segment", f"{new_id}:{row['segment_uid']}")
            for row in source_rows
        }
        for row in source_rows:
            values = []
            metadata = dict(row["metadata"] or {})
            if row["level"] == "sentence":
                translation = by_ordinal[int(row["ordinal"])]
                metadata.update(
                    {
                        "translation_zh": translation["translation_zh"],
                        "translation_source": SOURCE,
                        "translation_verification": "unverified",
                        "machine_translated": True,
                        "source_cues": translation["source_cues"],
                        "translation_revision": VERSION_KEY,
                    }
                )
            for column in COLUMNS:
                value = row[column]
                if column == "parent_uid":
                    value = row["parent_uid"]
                elif column == "metadata":
                    value = Jsonb(metadata)
                elif column == "flags":
                    value = Jsonb(value or {})
                values.append(value)
            cur.execute(
                f"""
                INSERT INTO core.structure_segments
                    (id, content_version_id, parent_id, {", ".join(COLUMNS)})
                VALUES (%s, %s, %s, {", ".join(["%s"] * len(COLUMNS))})
                """,
                (
                    id_map[row["id"]],
                    new_id,
                    id_map[row["parent_id"]] if row["parent_id"] else None,
                    *values,
                ),
            )
        conn.commit()
        return {
            "versionId": str(new_id),
            "versionNo": version_no,
            "status": "reviewed",
            "parentVersionId": str(source_id),
            "nodes": len(source_rows),
            "sentences": len(sentence_rows),
            "translations": SENTENCE_COUNT,
            "pointer": str(current["id"]),
        }


def verify(cur, version_id: UUID) -> dict:
    row = cur.execute(
        """
        SELECT count(*) AS sentences,
               count(*) FILTER (
                 WHERE nullif(btrim(metadata->>'translation_zh'), '') IS NOT NULL
               ) AS translated,
               count(DISTINCT ordinal) FILTER (
                 WHERE nullif(btrim(metadata->>'translation_zh'), '') IS NOT NULL
               ) AS translated_ordinals
        FROM core.structure_segments
        WHERE content_version_id = %s AND level = 'sentence'
        """,
        (version_id,),
    ).fetchone()
    result = {
        "versionId": str(version_id),
        "sentences": row["sentences"],
        "translated": row["translated"],
        "translatedOrdinals": row["translated_ordinals"],
        "pass": row["sentences"] == SENTENCE_COUNT
        and row["translated"] == SENTENCE_COUNT
        and row["translated_ordinals"] == SENTENCE_COUNT,
    }
    if not result["pass"]:
        raise SystemExit(f"translation verification failed: {result}")
    return result


def publish(conn) -> dict:
    with conn.cursor(row_factory=dict_row) as cur:
        new_id = uid("structure-version", f"{MATERIAL}:{VERSION_KEY}")
        row = cur.execute(
            "SELECT id, status FROM core.content_versions WHERE id = %s AND content_item_uuid = %s",
            (new_id, MATERIAL),
        ).fetchone()
        if row is None:
            raise SystemExit("new version missing; run without --publish first")
        verified = verify(cur, new_id)
        current = current_version(cur)
        now = datetime.now(UTC).replace(microsecond=0)
        cur.execute(
            "UPDATE core.content_versions SET status = 'published', published_at = %s WHERE id = %s",
            (now, new_id),
        )
        cur.execute(
            """
            INSERT INTO core.published_pointers
                (content_item_uuid, kind, language, content_version_id, published_at)
            VALUES (%s, 'structure', 'en', %s, %s)
            ON CONFLICT (content_item_uuid, kind, language) DO UPDATE
            SET content_version_id = EXCLUDED.content_version_id,
                published_at = EXCLUDED.published_at
            """,
            (MATERIAL, new_id, now),
        )
        cur.execute(
            "UPDATE core.content_versions SET status = 'superseded' "
            "WHERE content_item_uuid = %s AND kind = 'structure' "
            "AND id <> %s AND status = 'published'",
            (MATERIAL, new_id),
        )
        conn.commit()
        return {
            "versionId": str(new_id),
            "previousVersionId": str(current["id"]),
            "pointer": str(new_id),
            "verified": verified,
            "oldVersionKept": True,
        }


def rollback(conn, version_id: UUID) -> dict:
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            "SELECT id, status FROM core.content_versions "
            "WHERE id = %s AND content_item_uuid = %s AND kind = 'structure'",
            (version_id, MATERIAL),
        ).fetchone()
        if row is None:
            raise SystemExit(f"version {version_id} not found")
        now = datetime.now(UTC).replace(microsecond=0)
        cur.execute(
            "UPDATE core.content_versions SET status = 'published', published_at = %s WHERE id = %s",
            (now, version_id),
        )
        cur.execute(
            """
            INSERT INTO core.published_pointers
                (content_item_uuid, kind, language, content_version_id, published_at)
            VALUES (%s, 'structure', 'en', %s, %s)
            ON CONFLICT (content_item_uuid, kind, language) DO UPDATE
            SET content_version_id = EXCLUDED.content_version_id,
                published_at = EXCLUDED.published_at
            """,
            (MATERIAL, version_id, now),
        )
        conn.commit()
        return {"pointer": str(version_id), "status": "published"}


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--rollback-to", type=UUID)
    parser.add_argument("--version-id", type=UUID)
    args = parser.parse_args()

    with psycopg.connect(DSN) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        if args.publish:
            result = publish(conn)
        elif args.verify:
            with conn.cursor(row_factory=dict_row) as cur:
                target = args.version_id or uid(
                    "structure-version", f"{MATERIAL}:{VERSION_KEY}"
                )
                exists = cur.execute(
                    "SELECT 1 FROM core.content_versions WHERE id = %s AND content_item_uuid = %s",
                    (target, MATERIAL),
                ).fetchone()
                if not exists:
                    target = current_version(cur)["id"]
                result = verify(cur, target)
        elif args.rollback_to:
            result = rollback(conn, args.rollback_to)
        else:
            result = create(conn)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
