"""Stable lemma/form identity and write helpers for the lexical layer."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import text
from sqlalchemy.engine import Connection

LEXICON_NAMESPACE = UUID("0f4b6f6e-6f4e-5f4a-9d6b-2f3c8a7e1b90")


def lemma_uuid(language: str, normalized: str) -> UUID:
    return uuid5(LEXICON_NAMESPACE, f"lemma:{language}:{normalized}")


def word_form_uuid(language: str, normalized: str) -> UUID:
    return uuid5(LEXICON_NAMESPACE, f"form:{language}:{normalized}")


def word_uuid(language: str, normalized: str) -> UUID:
    return uuid5(LEXICON_NAMESPACE, f"word:{language}:{normalized}")


def ensure_lemma(
    conn: Connection,
    *,
    language: str,
    lemma: str,
    normalized: str,
    part_of_speech: str | None = None,
    frequency: int = 0,
    metadata: dict[str, Any] | None = None,
    rule_set_version: str | None = None,
    model_version: str | None = None,
) -> UUID:
    row = conn.execute(
        text(
            """
            INSERT INTO core.lemmas
                (id, language, lemma, normalized, part_of_speech, frequency,
                 metadata, rule_set_version, model_version)
            VALUES
                (:id, :language, :lemma, :normalized, :part_of_speech, :frequency,
                 CAST(:metadata AS jsonb), :rule_set_version, :model_version)
            ON CONFLICT (language, normalized) DO UPDATE SET
                lemma = EXCLUDED.lemma,
                part_of_speech = COALESCE(EXCLUDED.part_of_speech, core.lemmas.part_of_speech),
                frequency = GREATEST(core.lemmas.frequency, EXCLUDED.frequency),
                metadata = core.lemmas.metadata || EXCLUDED.metadata,
                updated_at = now()
            RETURNING id
            """
        ),
        {
            "id": lemma_uuid(language, normalized),
            "language": language,
            "lemma": lemma,
            "normalized": normalized,
            "part_of_speech": part_of_speech,
            "frequency": frequency,
            "metadata": json.dumps(metadata or {}, ensure_ascii=False),
            "rule_set_version": rule_set_version,
            "model_version": model_version,
        },
    ).scalar_one()
    return row


def ensure_word_form(
    conn: Connection,
    *,
    lemma_id: UUID,
    language: str,
    form: str,
    normalized: str,
    features: dict[str, Any] | None = None,
    frequency: int = 0,
    metadata: dict[str, Any] | None = None,
    rule_set_version: str | None = None,
    model_version: str | None = None,
) -> UUID:
    row = conn.execute(
        text(
            """
            INSERT INTO core.word_forms
                (id, lemma_id, language, form, normalized, features, frequency,
                 metadata, rule_set_version, model_version)
            VALUES
                (:id, :lemma_id, :language, :form, :normalized, CAST(:features AS jsonb),
                 :frequency, CAST(:metadata AS jsonb), :rule_set_version, :model_version)
            ON CONFLICT (language, normalized) DO UPDATE SET
                form = EXCLUDED.form,
                frequency = GREATEST(core.word_forms.frequency, EXCLUDED.frequency),
                features = core.word_forms.features || EXCLUDED.features,
                metadata = core.word_forms.metadata || EXCLUDED.metadata,
                updated_at = now()
            RETURNING id
            """
        ),
        {
            "id": word_form_uuid(language, normalized),
            "lemma_id": lemma_id,
            "language": language,
            "form": form,
            "normalized": normalized,
            "features": json.dumps(features or {}, ensure_ascii=False),
            "frequency": frequency,
            "metadata": json.dumps(metadata or {}, ensure_ascii=False),
            "rule_set_version": rule_set_version,
            "model_version": model_version,
        },
    ).scalar_one()
    return row


def ensure_word(
    conn: Connection,
    *,
    language: str,
    normalized: str,
    lemma: str,
    display_form: str | None,
    part_of_speech: str | None = None,
    frequency: int = 0,
    metadata: dict[str, Any] | None = None,
    rule_set_version: str | None = None,
    model_version: str | None = None,
) -> tuple[UUID, UUID, UUID]:
    lemma_id = ensure_lemma(
        conn,
        language=language,
        lemma=lemma,
        normalized=normalized,
        part_of_speech=part_of_speech,
        frequency=frequency,
        metadata=metadata,
        rule_set_version=rule_set_version,
        model_version=model_version,
    )
    form_id = ensure_word_form(
        conn,
        lemma_id=lemma_id,
        language=language,
        form=display_form or lemma,
        normalized=normalized,
        frequency=frequency,
        metadata=metadata,
        rule_set_version=rule_set_version,
        model_version=model_version,
    )
    row = conn.execute(
        text(
            """
            INSERT INTO words
                (id, language, lemma, normalized, display_form, part_of_speech,
                 frequency, morphology, relations, metadata, lemma_id, word_form_id)
            VALUES
                (:id, :language, :lemma, :normalized, :display_form, :part_of_speech,
                 :frequency, '{}'::jsonb, '{}'::jsonb, CAST(:metadata AS jsonb),
                 :lemma_id, :word_form_id)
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
            """
        ),
        {
            "id": word_uuid(language, normalized),
            "language": language,
            "lemma": lemma,
            "normalized": normalized,
            "display_form": display_form,
            "part_of_speech": part_of_speech,
            "frequency": frequency,
            "metadata": json.dumps(metadata or {}, ensure_ascii=False),
            "lemma_id": lemma_id,
            "word_form_id": form_id,
        },
    ).scalar_one()
    return row, lemma_id, form_id
