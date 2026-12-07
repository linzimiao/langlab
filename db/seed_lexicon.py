"""Psycopg helpers for stable lemma/form seeding.

The UUID derivation lives in ``api.platform.lexicon`` so migrations, seeds and
tests agree on identity.  This module only contains cursor-level SQL.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

from psycopg import Cursor

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.platform.lexicon import lemma_uuid, word_form_uuid, word_uuid  # noqa: E402


def _ensure_lemma(
    cur: Cursor,
    *,
    language: str,
    lemma: str,
    normalized: str,
    part_of_speech: str | None,
    frequency: int,
    metadata: dict[str, Any] | None,
    rule_set_version: str | None,
    model_version: str | None,
) -> UUID:
    cur.execute(
        """
        INSERT INTO core.lemmas
            (id, language, lemma, normalized, part_of_speech, frequency,
             metadata, rule_set_version, model_version)
        VALUES (%s, %s, %s, %s, %s, %s, CAST(%s AS jsonb), %s, %s)
        ON CONFLICT (language, normalized) DO UPDATE SET
            lemma = EXCLUDED.lemma,
            part_of_speech = COALESCE(EXCLUDED.part_of_speech, core.lemmas.part_of_speech),
            frequency = GREATEST(core.lemmas.frequency, EXCLUDED.frequency),
            metadata = core.lemmas.metadata || EXCLUDED.metadata,
            updated_at = now()
        RETURNING id
        """,
        (
            lemma_uuid(language, normalized),
            language,
            lemma,
            normalized,
            part_of_speech,
            frequency,
            json.dumps(metadata or {}, ensure_ascii=False),
            rule_set_version,
            model_version,
        ),
    )
    return cur.fetchone()[0]


def _ensure_word_form(
    cur: Cursor,
    *,
    lemma_id: UUID,
    language: str,
    form: str,
    normalized: str,
    frequency: int,
    metadata: dict[str, Any] | None,
    rule_set_version: str | None,
    model_version: str | None,
) -> UUID:
    cur.execute(
        """
        INSERT INTO core.word_forms
            (id, lemma_id, language, form, normalized, frequency,
             metadata, rule_set_version, model_version)
        VALUES (%s, %s, %s, %s, %s, %s, CAST(%s AS jsonb), %s, %s)
        ON CONFLICT (language, normalized) DO UPDATE SET
            form = EXCLUDED.form,
            frequency = GREATEST(core.word_forms.frequency, EXCLUDED.frequency),
            metadata = core.word_forms.metadata || EXCLUDED.metadata,
            updated_at = now()
        RETURNING id
        """,
        (
            word_form_uuid(language, normalized),
            lemma_id,
            language,
            form,
            normalized,
            frequency,
            json.dumps(metadata or {}, ensure_ascii=False),
            rule_set_version,
            model_version,
        ),
    )
    return cur.fetchone()[0]


def ensure_word(
    cur: Cursor,
    *,
    language: str,
    normalized: str,
    lemma: str,
    display_form: str | None,
    part_of_speech: str | None = None,
    frequency: int = 0,
    metadata: dict[str, Any] | None = None,
    rule_set_version: str | None = "seed-v1",
    model_version: str | None = None,
) -> tuple[UUID, UUID, UUID]:
    lemma_id = _ensure_lemma(
        cur,
        language=language,
        lemma=lemma,
        normalized=normalized,
        part_of_speech=part_of_speech,
        frequency=frequency,
        metadata=metadata,
        rule_set_version=rule_set_version,
        model_version=model_version,
    )
    form_id = _ensure_word_form(
        cur,
        lemma_id=lemma_id,
        language=language,
        form=display_form or lemma,
        normalized=normalized,
        frequency=frequency,
        metadata=metadata,
        rule_set_version=rule_set_version,
        model_version=model_version,
    )
    cur.execute(
        """
        INSERT INTO words
            (id, language, lemma, normalized, display_form, part_of_speech,
             frequency, morphology, relations, metadata, lemma_id, word_form_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, '{}'::jsonb, '{}'::jsonb,
                CAST(%s AS jsonb), %s, %s)
        ON CONFLICT (language, normalized) DO UPDATE SET
            lemma = EXCLUDED.lemma,
            display_form = COALESCE(EXCLUDED.display_form, words.display_form),
            part_of_speech = COALESCE(EXCLUDED.part_of_speech, words.part_of_speech),
            frequency = GREATEST(words.frequency, EXCLUDED.frequency),
            metadata = words.metadata || EXCLUDED.metadata,
            lemma_id = EXCLUDED.lemma_id,
            word_form_id = EXCLUDED.word_form_id,
            updated_at = now()
        RETURNING id
        """,
        (
            word_uuid(language, normalized),
            language,
            lemma,
            normalized,
            display_form,
            part_of_speech,
            frequency,
            json.dumps(metadata or {}, ensure_ascii=False),
            lemma_id,
            form_id,
        ),
    )
    return cur.fetchone()[0], lemma_id, form_id
