"""Resolve legacy ``content_item_id`` text values to global registry UUIDs.

New write paths call :func:`register_content_item` before inserting the row and
store both the original text and the returned UUID.  Existing rows were
backfilled by migration 0015 and are marked ``is_legacy``.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection


def register_content_item(
    conn: Connection,
    *,
    module: str,
    kind: str,
    source_id: str,
    content_hash: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> UUID:
    """Return the registry UUID for ``(module, kind, source_id)``, creating it once."""

    row = conn.execute(
        text(
            """
            INSERT INTO core.content_items
                (module, kind, source_id, content_hash, is_legacy, metadata)
            VALUES
                (:module, :kind, :source_id, :content_hash, false, CAST(:metadata AS jsonb))
            ON CONFLICT (module, kind, source_id)
            DO UPDATE SET updated_at = now()
            RETURNING id
            """
        ),
        {
            "module": module,
            "kind": kind,
            "source_id": source_id,
            "content_hash": content_hash,
            "metadata": json.dumps(metadata or {}, ensure_ascii=False),
        },
    ).scalar_one()
    return row


def content_item_uuid(
    conn: Connection,
    *,
    module: str,
    kind: str,
    source_id: str | None,
    content_hash: str | None = None,
) -> UUID | None:
    """Register and return a UUID, or ``None`` when the caller supplied no content id."""

    if not source_id:
        return None
    return register_content_item(
        conn,
        module=module,
        kind=kind,
        source_id=source_id,
        content_hash=content_hash,
    )
