"""Language registry, fallback resolution, learner settings and content tags.

The resolver is deliberately database-driven: a new language is installed by
inserting a registry row, UI messages and content tags.  Modules never branch
on a hard-coded language tag.  The fallback chain is per key:

    exact language -> primary base language -> default language (zh)

Missing keys are returned to the caller and can be reported explicitly, so a
stub pack degrades visibly instead of crashing the shell.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ...auth import AuthContext
from .schemas import (
    AssessmentAdapterOut,
    CapabilityClaim,
    CapabilityResolutionOut,
    ContentTagOut,
    LanguageContentOut,
    LanguageEntryOut,
    LanguagePackOut,
    LanguageSettingsOut,
    LanguageSettingsUpdateIn,
    LanguageSwitchIn,
    LearnerLanguageIn,
    LearnerLanguageOut,
    MissingKeyIn,
    MissingKeyOut,
    UiResolveOut,
)

DEFAULT_LANGUAGE = "zh"
CAPABILITIES = (
    "phonology",
    "orthography",
    "morphology",
    "syntax",
    "prosody",
    "assessment",
    "ui_strings",
    "content_conventions",
)
SUPPORTED_LEVELS = frozenset({"full", "partial", "minimal"})
CAPABILITY_LEVELS = frozenset({"full", "partial", "minimal", "stub", "none"})
PROFICIENCY_DEFAULTS = {"base": "native", "target": "intermediate"}
CONTENT_TITLE_SQL = {
    "material": "SELECT id::text AS content_id, title FROM core.materials",
    "segment": "SELECT id::text AS content_id, title FROM segments",
    "lexeme": "SELECT id::text AS content_id, display_form AS title FROM core.lexemes",
    "phrase": "SELECT id::text AS content_id, text AS title FROM core.phrases",
    "transcript": "SELECT id::text AS content_id, kind AS title FROM core.transcripts",
    "reading_document": "SELECT id::text AS content_id, title FROM reading.documents",
    "writing_prompt": "SELECT id::text AS content_id, title FROM writing.prompts",
    "speaking_segment": "SELECT id::text AS content_id, text AS title FROM speaking.segments",
}

REGISTRY_SELECT = """
    SELECT r.code, r.name, r.native_name, r.script, r.direction, r.version,
           r.status, r.fallback, r.capabilities, r.metadata,
           (SELECT count(*) FROM language.ui_messages m
             WHERE m.language = r.code AND m.status = 'active') AS ui_key_count,
           (SELECT count(*) FROM language.content_tags t
             WHERE t.language = r.code) AS content_count,
           (SELECT count(*) FROM language.assessment_adapters a
             WHERE a.language = r.code) AS adapter_count
    FROM language.registry r
"""
LEARNER_SELECT = """
    SELECT l.language, l.role, l.proficiency, l.is_primary, l.since,
           r.name, r.native_name, r.status
    FROM language.learner_languages l
    JOIN language.registry r ON r.code = l.language
"""
SETTINGS_FIELDS = (
    "ui_language",
    "base_language",
    "target_language",
    "explanation_language",
    "content_language",
)


@dataclass(frozen=True)
class Owner:
    user_id: UUID | None = None
    anonymous_id: UUID | None = None

    @property
    def owner_type(self) -> str:
        return "user" if self.user_id else "anonymous"

    @property
    def owner_key(self) -> str:
        ident = self.user_id or self.anonymous_id
        return f"{self.owner_type}:{ident}"


def resolve_owner(auth: AuthContext | None, anonymous_id: UUID | None) -> Owner | None:
    if auth is not None:
        return Owner(user_id=auth.user_id)
    if anonymous_id is not None:
        return Owner(anonymous_id=anonymous_id)
    return None


def _owner_condition(owner: Owner) -> tuple[str, dict[str, Any]]:
    if owner.user_id is not None:
        return "user_id = :owner_id", {"owner_id": owner.user_id}
    return "anonymous_id = :owner_id", {"owner_id": owner.anonymous_id}


def _rows(conn: Connection, sql: str, params: dict[str, Any] | None = None) -> list[dict]:
    return [dict(row) for row in conn.execute(text(sql), params or {}).mappings()]


def _json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return value


def _capabilities(raw: Any) -> dict[str, CapabilityClaim]:
    declared = _json(raw, {})
    parsed: dict[str, CapabilityClaim] = {}
    for capability in CAPABILITIES:
        value = declared.get(capability)
        if isinstance(value, str):
            value = {"level": value}
        value = dict(value or {})
        level = str(value.get("level") or "none")
        if level not in CAPABILITY_LEVELS:
            level = "stub"
        parsed[capability] = CapabilityClaim(
            level=level,
            notes=value.get("notes"),
            version=value.get("version"),
        )
    return parsed


def _entry_out(row: dict) -> LanguageEntryOut:
    return LanguageEntryOut(
        code=row["code"],
        name=row["name"],
        native_name=row["native_name"],
        script=row["script"],
        direction=row["direction"],
        version=row["version"],
        status=row["status"],
        fallback=row["fallback"],
        capabilities=_capabilities(row["capabilities"]),
        is_default=row["code"] == DEFAULT_LANGUAGE,
        ui_key_count=int(row["ui_key_count"]),
        content_count=int(row["content_count"]),
        adapter_count=int(row["adapter_count"]),
    )


def _entries(conn: Connection) -> dict[str, dict]:
    return {row["code"]: row for row in _rows(conn, REGISTRY_SELECT)}


def _require_language(entries: dict[str, dict], code: str) -> dict:
    row = entries.get(code)
    if row is None:
        raise HTTPException(status_code=422, detail=f"unknown language: {code}")
    return row


def resolve_chain(code: str, base_language: str | None) -> list[str]:
    ordered: list[str] = []
    for candidate in (code, base_language, DEFAULT_LANGUAGE):
        if candidate and candidate not in ordered:
            ordered.append(candidate)
    return ordered


def list_registry(conn: Connection) -> dict[str, Any]:
    entries = sorted(_entries(conn).values(), key=lambda row: row["code"])
    return {
        "default_language": DEFAULT_LANGUAGE,
        "fallback_order": ["exact", "base", DEFAULT_LANGUAGE],
        "capabilities": list(CAPABILITIES),
        "languages": [_entry_out(row) for row in entries],
    }


def language_pack(
    conn: Connection, code: str, base_language: str | None = None
) -> LanguagePackOut:
    entries = _entries(conn)
    row = entries.get(code)
    if row is None:
        raise HTTPException(status_code=404, detail=f"language pack not found: {code}")
    base = base_language or DEFAULT_LANGUAGE
    if base not in entries:
        raise HTTPException(status_code=422, detail=f"unknown base language: {base}")
    chain = resolve_chain(code, base)
    resolved: dict[str, CapabilityResolutionOut] = {}
    for capability in CAPABILITIES:
        declared = _capabilities(row["capabilities"])[capability]
        resolved_language = None
        effective_level = None
        version = None
        for candidate in chain:
            candidate_row = entries.get(candidate)
            if candidate_row is None:
                continue
            claim = _capabilities(candidate_row["capabilities"])[capability]
            if claim.level in SUPPORTED_LEVELS:
                resolved_language = candidate
                effective_level = claim.level
                version = candidate_row["version"]
                break
        resolved[capability] = CapabilityResolutionOut(
            capability=capability,
            declared_level=declared.level,
            resolved=resolved_language is not None,
            resolved_language=resolved_language,
            effective_level=effective_level,
            version=version,
            fallback=resolved_language is not None and resolved_language != code,
        )
    entry = _entry_out(row)
    return LanguagePackOut(
        **entry.model_dump(),
        chain=chain,
        resolved=resolved,
    )


def _messages_by_language(conn: Connection, codes: list[str]) -> dict[str, dict[str, str]]:
    if not codes:
        return {}
    rows = _rows(
        conn,
        """
        SELECT DISTINCT ON (language, key) language, key, value
        FROM language.ui_messages
        WHERE language = ANY(:codes) AND status = 'active'
        ORDER BY language, key, version DESC
        """,
        {"codes": codes},
    )
    grouped: dict[str, dict[str, str]] = {code: {} for code in codes}
    for row in rows:
        grouped.setdefault(row["language"], {})[row["key"]] = row["value"]
    return grouped


def resolve_ui(
    conn: Connection,
    language: str,
    base_language: str | None = None,
    keys: list[str] | None = None,
) -> UiResolveOut:
    entries = _entries(conn)
    row = _require_language(entries, language)
    base = base_language or DEFAULT_LANGUAGE
    if base not in entries:
        raise HTTPException(status_code=422, detail=f"unknown base language: {base}")
    chain = resolve_chain(language, base)
    grouped = _messages_by_language(conn, chain)
    messages: dict[str, str] = {}
    sources: dict[str, str] = {}
    for candidate in reversed(chain):
        for key, value in grouped.get(candidate, {}).items():
            messages[key] = value
            sources[key] = candidate
    requested = [key.strip() for key in (keys or []) if key.strip()]
    missing: list[str] = []
    if requested:
        wanted = set(requested)
        missing = [key for key in requested if key not in messages]
        messages = {key: value for key, value in messages.items() if key in wanted}
        sources = {key: value for key, value in sources.items() if key in wanted}
    fallback_count = sum(1 for source in sources.values() if source != language)
    return UiResolveOut(
        language=language,
        base_language=base,
        chain=chain,
        version=row["version"],
        status=row["status"],
        messages=messages,
        key_sources=sources,
        fallback_count=fallback_count,
        missing_keys=missing,
        key_count=len(messages),
    )


def _virtual_defaults() -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "ui_language": DEFAULT_LANGUAGE,
        "base_language": DEFAULT_LANGUAGE,
        "target_language": "en",
        "explanation_language": DEFAULT_LANGUAGE,
        "content_language": "en",
        "updated_at": None,
        "_rows": [
            {
                "language": DEFAULT_LANGUAGE,
                "name": "Chinese",
                "native_name": "中文",
                "status": "active",
                "role": "base",
                "proficiency": "native",
                "is_primary": True,
                "since": now,
            },
            {
                "language": "en",
                "name": "English",
                "native_name": "English",
                "status": "active",
                "role": "target",
                "proficiency": "intermediate",
                "is_primary": True,
                "since": now,
            },
        ],
    }


def _settings_row(conn: Connection, owner: Owner) -> dict | None:
    condition, params = _owner_condition(owner)
    row = conn.execute(
        text(f"SELECT * FROM language.settings WHERE {condition}"),
        params,
    ).mappings().first()
    return dict(row) if row else None


def _insert_default_learners(conn: Connection, owner: Owner) -> None:
    conn.execute(
        text(
            """
            INSERT INTO language.learner_languages
                (user_id, anonymous_id, language, role, proficiency, is_primary)
            VALUES
                (:user_id, :anonymous_id, :language, :role, :proficiency, true)
            """
        ),
        {
            "user_id": owner.user_id,
            "anonymous_id": owner.anonymous_id,
            "language": DEFAULT_LANGUAGE,
            "role": "base",
            "proficiency": "native",
        },
    )
    conn.execute(
        text(
            """
            INSERT INTO language.learner_languages
                (user_id, anonymous_id, language, role, proficiency, is_primary)
            VALUES
                (:user_id, :anonymous_id, 'en', 'target', 'intermediate', true)
            """
        ),
        {"user_id": owner.user_id, "anonymous_id": owner.anonymous_id},
    )


def ensure_settings(conn: Connection, owner: Owner | None) -> dict | None:
    """Return persisted settings, creating default zh/en repertoire lazily."""

    if owner is None:
        return None
    row = _settings_row(conn, owner)
    if row is not None:
        return row
    inserted = conn.execute(
        text(
            """
            INSERT INTO language.settings (user_id, anonymous_id)
            VALUES (:user_id, :anonymous_id)
            ON CONFLICT DO NOTHING
            RETURNING *
            """
        ),
        {"user_id": owner.user_id, "anonymous_id": owner.anonymous_id},
    ).mappings().first()
    if inserted is not None:
        _insert_default_learners(conn, owner)
        conn.commit()
        return dict(inserted)
    row = _settings_row(conn, owner)
    return row


def _learner_rows(conn: Connection, owner: Owner | None) -> list[dict]:
    if owner is None:
        return _virtual_defaults()["_rows"]
    condition, params = _owner_condition(owner)
    return _rows(
        conn,
        LEARNER_SELECT + f" WHERE l.{condition} ORDER BY l.role, l.is_primary DESC, l.since, l.language",
        params,
    )


def _learner_out(row: dict) -> LearnerLanguageOut:
    return LearnerLanguageOut(
        language=row["language"],
        name=row["name"],
        native_name=row["native_name"],
        role=row["role"],
        proficiency=row["proficiency"],
        is_primary=row["is_primary"],
        status=row["status"],
        since=row["since"],
    )


def _stub_warnings(conn: Connection, codes: set[str]) -> list[str]:
    if not codes:
        return []
    entries = _entries(conn)
    warnings = []
    for code in sorted(codes):
        row = entries.get(code)
        if row is not None and row["status"] == "stub":
            warnings.append(
                f"{code} is a stub pack ({row['version']}); unresolved strings fall back to "
                f"the base language or {DEFAULT_LANGUAGE}."
            )
    return warnings


def settings_out(conn: Connection, owner: Owner | None) -> LanguageSettingsOut:
    row = ensure_settings(conn, owner)
    defaults = _virtual_defaults()
    values = row or defaults
    learner_rows = _learner_rows(conn, owner)
    base_rows = [_learner_out(item) for item in learner_rows if item["role"] == "base"]
    target_rows = [_learner_out(item) for item in learner_rows if item["role"] == "target"]
    warnings = _stub_warnings(
        conn,
        {
            values["ui_language"],
            values["base_language"],
            values["target_language"],
            values["explanation_language"],
            values["content_language"],
        }
        | {item["language"] for item in learner_rows},
    )
    entries = _entries(conn)
    content_code = values["content_language"]
    content_row = entries.get(content_code)
    if content_row is not None and int(content_row["content_count"]) == 0:
        warnings.append(f"No content is tagged {content_code} yet.")
    return LanguageSettingsOut(
        owner_type=owner.owner_type if owner else "default",
        persisted=row is not None,
        ui_language=values["ui_language"],
        base_language=values["base_language"],
        target_language=values["target_language"],
        explanation_language=values["explanation_language"],
        content_language=values["content_language"],
        base_languages=base_rows,
        target_languages=target_rows,
        fallback_chain=resolve_chain(values["ui_language"], values["base_language"]),
        warnings=warnings,
        updated_at=values.get("updated_at"),
    )


def _existing_learners(conn: Connection, owner: Owner) -> dict[tuple[str, str], dict]:
    return {(row["role"], row["language"]): row for row in _learner_rows(conn, owner)}


def _normalize_repertoire(
    items: list[LearnerLanguageIn] | None,
    role: str,
    existing: dict[tuple[str, str], dict],
    entries: dict[str, dict],
) -> list[dict[str, Any]]:
    if items is None:
        current = [row for (current_role, _), row in existing.items() if current_role == role]
        return [
            {
                "language": row["language"],
                "role": role,
                "proficiency": row["proficiency"],
                "is_primary": row["is_primary"],
                "since": row["since"],
            }
            for row in current
        ]
    if not items:
        raise HTTPException(status_code=422, detail=f"{role} languages cannot be empty")
    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for item in items:
        _require_language(entries, item.language)
        if item.language in seen:
            raise HTTPException(status_code=422, detail=f"duplicate {role} language: {item.language}")
        seen.add(item.language)
        previous = existing.get((role, item.language))
        normalized.append(
            {
                "language": item.language,
                "role": role,
                "proficiency": item.proficiency
                or (previous["proficiency"] if previous else PROFICIENCY_DEFAULTS[role]),
                "is_primary": item.is_primary,
                "since": previous["since"] if previous else datetime.now(UTC),
            }
        )
    primary = [item for item in normalized if item["is_primary"]]
    if len(primary) > 1:
        raise HTTPException(status_code=422, detail=f"only one primary {role} language is allowed")
    if not primary:
        previous_primary = next(
            (
                item
                for item in normalized
                if existing.get((role, item["language"]), {}).get("is_primary")
            ),
            normalized[0],
        )
        previous_primary["is_primary"] = True
    return normalized


def _replace_learners(conn: Connection, owner: Owner, rows: list[dict[str, Any]]) -> None:
    condition, params = _owner_condition(owner)
    conn.execute(text(f"DELETE FROM language.learner_languages WHERE {condition}"), params)
    for row in rows:
        conn.execute(
            text(
                """
                INSERT INTO language.learner_languages
                    (user_id, anonymous_id, language, role, proficiency, is_primary, since)
                VALUES
                    (:user_id, :anonymous_id, :language, :role, :proficiency,
                     :is_primary, :since)
                """
            ),
            {
                "user_id": owner.user_id,
                "anonymous_id": owner.anonymous_id,
                "language": row["language"],
                "role": row["role"],
                "proficiency": row["proficiency"],
                "is_primary": row["is_primary"],
                "since": row["since"],
            },
        )


def _record_event(
    conn: Connection,
    owner: Owner,
    event_type: str,
    client_event_id: str | None,
    *,
    language: str | None = None,
    base_language: str | None = None,
    target_language: str | None = None,
    payload: dict[str, Any] | None = None,
) -> bool:
    event_id = client_event_id or f"srv-{uuid4().hex}"
    result = conn.execute(
        text(
            """
            INSERT INTO language.events
                (user_id, anonymous_id, owner_key, client_event_id, event_type,
                 language, base_language, target_language, payload)
            VALUES
                (:user_id, :anonymous_id, :owner_key, :client_event_id, :event_type,
                 :language, :base_language, :target_language, CAST(:payload AS jsonb))
            ON CONFLICT (owner_key, client_event_id) DO NOTHING
            """
        ),
        {
            "user_id": owner.user_id,
            "anonymous_id": owner.anonymous_id,
            "owner_key": owner.owner_key,
            "client_event_id": event_id,
            "event_type": event_type,
            "language": language,
            "base_language": base_language,
            "target_language": target_language,
            "payload": json.dumps(payload or {}, ensure_ascii=False),
        },
    )
    return bool(result.rowcount)


def update_settings(
    conn: Connection,
    payload: LanguageSettingsUpdateIn,
    auth: AuthContext | None,
) -> LanguageSettingsOut:
    owner = resolve_owner(auth, payload.anonymous_id)
    if owner is None:
        raise HTTPException(status_code=422, detail="anonymous_id or authentication is required")
    current = ensure_settings(conn, owner)
    assert current is not None
    entries = _entries(conn)
    existing = _existing_learners(conn, owner)
    base_rows = _normalize_repertoire(payload.base_languages, "base", existing, entries)
    target_rows = _normalize_repertoire(payload.target_languages, "target", existing, entries)
    base_primary = next(row for row in base_rows if row["is_primary"])
    target_primary = next(row for row in target_rows if row["is_primary"])
    ui_language = payload.ui_language or current["ui_language"]
    explanation = payload.explanation_language or current["explanation_language"]
    content = payload.content_language or current["content_language"]
    for code in (ui_language, explanation, content):
        _require_language(entries, code)
    base_codes = {row["language"] for row in base_rows}
    if explanation not in base_codes:
        explanation = base_primary["language"]
    updated = conn.execute(
        text(
            """
            UPDATE language.settings
            SET ui_language = :ui_language,
                base_language = :base_language,
                target_language = :target_language,
                explanation_language = :explanation_language,
                content_language = :content_language
            WHERE id = :id
            RETURNING *
            """
        ),
        {
            "id": current["id"],
            "ui_language": ui_language,
            "base_language": base_primary["language"],
            "target_language": target_primary["language"],
            "explanation_language": explanation,
            "content_language": content,
        },
    ).mappings().first()
    _replace_learners(conn, owner, base_rows + target_rows)
    updated = dict(updated)
    changes = {
        field: {"from": current[field], "to": updated[field]}
        for field in SETTINGS_FIELDS
        if current[field] != updated[field]
    }
    switched = any(field in changes for field in ("ui_language", "base_language", "target_language"))
    _record_event(
        conn,
        owner,
        "language_switch" if switched else "settings_update",
        payload.client_event_id,
        language=updated["ui_language"],
        base_language=updated["base_language"],
        target_language=updated["target_language"],
        payload={
            "changes": changes,
            "base_languages": [row["language"] for row in base_rows],
            "target_languages": [row["language"] for row in target_rows],
        },
    )
    conn.commit()
    return settings_out(conn, owner)


def _promote(
    rows: list[dict[str, Any]],
    role: str,
    language: str,
    entries: dict[str, dict],
) -> list[dict[str, Any]]:
    _require_language(entries, language)
    role_rows = [row for row in rows if row["role"] == role]
    others = [row for row in rows if row["role"] != role]
    found = next((row for row in role_rows if row["language"] == language), None)
    if found is None:
        found = {
            "language": language,
            "role": role,
            "proficiency": PROFICIENCY_DEFAULTS[role],
            "is_primary": True,
            "since": datetime.now(UTC),
        }
    role_rows = [
        {**row, "is_primary": row["language"] == language}
        for row in role_rows
    ]
    if not any(row["language"] == language for row in role_rows):
        role_rows.append({**found, "is_primary": True})
    return others + role_rows


def switch_language(
    conn: Connection,
    payload: LanguageSwitchIn,
    auth: AuthContext | None,
) -> LanguageSettingsOut:
    owner = resolve_owner(auth, payload.anonymous_id)
    if owner is None:
        raise HTTPException(status_code=422, detail="anonymous_id or authentication is required")
    current = ensure_settings(conn, owner)
    assert current is not None
    entries = _entries(conn)
    _require_language(entries, payload.language)
    learner_rows = _learner_rows(conn, owner)
    updates = {field: current[field] for field in SETTINGS_FIELDS}
    role = payload.role
    language = payload.language
    if role == "base":
        old_base = current["base_language"]
        learner_rows = _promote(learner_rows, "base", language, entries)
        updates["base_language"] = language
        if current["explanation_language"] == old_base:
            updates["explanation_language"] = language
        if current["ui_language"] == old_base:
            updates["ui_language"] = language
    elif role == "target":
        old_target = current["target_language"]
        learner_rows = _promote(learner_rows, "target", language, entries)
        updates["target_language"] = language
        if current["content_language"] == old_target:
            updates["content_language"] = language
    elif role == "ui":
        updates["ui_language"] = language
    elif role == "explanation":
        updates["explanation_language"] = language
    else:
        updates["content_language"] = language
    conn.execute(
        text(
            """
            UPDATE language.settings
            SET ui_language = :ui_language,
                base_language = :base_language,
                target_language = :target_language,
                explanation_language = :explanation_language,
                content_language = :content_language
            WHERE id = :id
            RETURNING *
            """
        ),
        {"id": current["id"], **updates},
    ).mappings().first()
    if role in {"base", "target"}:
        _replace_learners(conn, owner, learner_rows)
    role_fields = {
        "ui": "ui_language",
        "base": "base_language",
        "target": "target_language",
        "explanation": "explanation_language",
        "content": "content_language",
    }
    _record_event(
        conn,
        owner,
        "language_switch",
        payload.client_event_id,
        language=language,
        base_language=updates["base_language"],
        target_language=updates["target_language"],
        payload={
            "role": role,
            "from": current[role_fields[role]],
            "to": language,
            "changes": {
                field: {"from": current[field], "to": updates[field]}
                for field in SETTINGS_FIELDS
                if current[field] != updates[field]
            },
        },
    )
    conn.commit()
    return settings_out(conn, owner)


def record_missing_key(
    conn: Connection,
    payload: MissingKeyIn,
    auth: AuthContext | None,
) -> MissingKeyOut:
    owner = resolve_owner(auth, payload.anonymous_id)
    recorded = False
    if owner is not None:
        entries = _entries(conn)
        _require_language(entries, payload.language)
        recorded = _record_event(
            conn,
            owner,
            "missing_key",
            payload.client_event_id,
            language=payload.language,
            base_language=payload.base_language,
            payload={"key": payload.key, "surface": payload.surface},
        )
        conn.commit()
    return MissingKeyOut(recorded=recorded, key=payload.key, language=payload.language)


def content_counts(conn: Connection, language: str) -> dict[str, int]:
    rows = _rows(
        conn,
        """
        SELECT content_type, count(*) AS total
        FROM language.content_tags
        WHERE language = :language
        GROUP BY content_type
        ORDER BY content_type
        """,
        {"language": language},
    )
    return {row["content_type"]: int(row["total"]) for row in rows}


def list_content(
    conn: Connection,
    language: str,
    content_type: str | None = None,
    limit: int = 50,
) -> LanguageContentOut:
    entries = _entries(conn)
    _require_language(entries, language)
    counts = content_counts(conn, language)
    if content_type is not None and content_type not in CONTENT_TITLE_SQL:
        raise HTTPException(status_code=422, detail=f"unknown content type: {content_type}")
    types = [content_type] if content_type else list(CONTENT_TITLE_SQL)
    remaining = limit
    items: list[ContentTagOut] = []
    for current_type in types:
        if remaining <= 0:
            break
        title_sql = CONTENT_TITLE_SQL[current_type]
        rows = _rows(
            conn,
            f"""
            SELECT t.content_type, t.content_id, t.language, t.is_primary, t.metadata,
                   x.title
            FROM language.content_tags t
            LEFT JOIN ({title_sql}) x ON x.content_id = t.content_id
            WHERE t.language = :language AND t.content_type = :content_type
            ORDER BY t.created_at, t.content_id
            LIMIT :limit
            """,
            {"language": language, "content_type": current_type, "limit": remaining},
        )
        for row in rows:
            items.append(
                ContentTagOut(
                    content_type=row["content_type"],
                    content_id=row["content_id"],
                    language=row["language"],
                    is_primary=row["is_primary"],
                    title=row["title"],
                    metadata=_json(row["metadata"], {}),
                )
            )
        remaining = limit - len(items)
    total = counts.get(content_type, 0) if content_type else sum(counts.values())
    return LanguageContentOut(
        language=language,
        content_type=content_type,
        total=total,
        counts=counts,
        items=items,
    )


def list_adapters(conn: Connection, language: str | None = None) -> list[AssessmentAdapterOut]:
    clauses = []
    params: dict[str, Any] = {}
    if language:
        clauses.append("language = :language")
        params["language"] = language
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    rows = _rows(
        conn,
        """
        SELECT language, adapter_key, version, status, capabilities, config
        FROM language.assessment_adapters
        """
        + where
        + " ORDER BY language, adapter_key",
        params,
    )
    return [
        AssessmentAdapterOut(
            language=row["language"],
            adapter_key=row["adapter_key"],
            version=row["version"],
            status=row["status"],
            capabilities=list(row["capabilities"] or []),
            description=_json(row["config"], {}).get("description"),
        )
        for row in rows
    ]
