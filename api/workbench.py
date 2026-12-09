"""Preview workbench API (vertical slice).

Anonymous-first: the demo identifies a viewer with an unguessable UUID sent as
``viewerId``/``X-Viewer-Id``. No account is required. All personal writes are
keyed by that id and never touch canonical structure rows.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection

from .db import get_conn

router = APIRouter(prefix="/api/workbench", tags=["workbench"])

LENSES = {"preview", "learn", "review", "recite", "create"}
LEVELS = {"material", "chapter", "paragraph", "sentence", "chunk", "word", "morpheme", "letter_cluster", "summary"}
EVENT_TYPES = {
    "workbench_open",
    "workbench_close",
    "lens_switch",
    "selection_change",
    "viewport_change",
    "track_visibility_change",
    "object_action",
    "annotation_created",
    "annotation_updated",
    "mask_applied",
    "split_created",
    "merge_created",
    "personal_overlay_exported",
    "personal_overlay_deleted",
    "playback_seek",
    "start_intent_set",
    "start_intent_cleared",
    "feedback_light",
    "ai_question",
    "learning_goal_updated",
    "learning_progress",
    "learning_completed",
}

LEVEL_DEPTH = {
    "material": 0,
    "summary": 1,
    "chapter": 1,
    "paragraph": 2,
    "sentence": 3,
    "chunk": 4,
    "word": 5,
    "morpheme": 6,
    "letter_cluster": 6,
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _rows(conn: Connection, sql: str, params: dict | None = None) -> list[dict]:
    return [dict(row._mapping) for row in conn.execute(text(sql), params or {})]


def _one(conn: Connection, sql: str, params: dict | None = None) -> dict | None:
    row = conn.execute(text(sql), params or {}).first()
    return dict(row._mapping) if row else None


def _viewer(request: Request, viewer_id: UUID | None = None) -> str:
    raw = str(viewer_id) if viewer_id else request.headers.get("x-viewer-id", "")
    try:
        parsed = UUID(raw)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="viewerId must be a UUID") from exc
    return str(parsed)


def _material(conn: Connection, material_id: UUID) -> dict:
    row = _one(
        conn,
        """
        SELECT ci.id, s.id AS segment_id, s.title, s.summary, s.start_seconds, s.end_seconds,
               v.title AS video_title, v.duration_seconds AS video_duration
        FROM core.content_items ci
        JOIN public.segments s ON s.id::text = ci.source_id
        JOIN public.video_sources v ON v.id = s.video_source_id
        WHERE ci.id = :mid AND ci.module = 'listening' AND ci.kind = 'segment'
        """,
        {"mid": material_id},
    )
    if row is None:
        raise HTTPException(status_code=404, detail="material not found")
    return row


def _current_version(conn: Connection, material_id: UUID) -> dict:
    row = _one(
        conn,
        """
        SELECT id, version_no, status, payload, published_at, created_at
        FROM core.content_versions
        WHERE content_item_uuid = :mid AND kind = 'structure' AND status = 'published'
        ORDER BY version_no DESC
        LIMIT 1
        """,
        {"mid": material_id},
    )
    if row is None:
        raise HTTPException(status_code=404, detail="material has no published structure version")
    return row


def _version(conn: Connection, material_id: UUID, version_id: UUID | None) -> dict:
    if version_id is None:
        return _current_version(conn, material_id)
    row = _one(
        conn,
        """
        SELECT id, version_no, status, payload, published_at, created_at
        FROM core.content_versions
        WHERE id = :vid AND content_item_uuid = :mid AND kind = 'structure'
        """,
        {"vid": version_id, "mid": material_id},
    )
    if row is None:
        raise HTTPException(status_code=404, detail="structure version not found")
    return row


def _definitions(conn: Connection, refs: set[UUID]) -> dict[str, dict]:
    if not refs:
        return {}
    rows = _rows(
        conn,
        """
        SELECT id, version_no, payload, published_at
        FROM core.content_versions
        WHERE kind = 'knowledge_entry'
        """,
    )
    return {
        str(row["id"]): {
            "versionId": str(row["id"]),
            "versionNo": row["version_no"],
            "publishedAt": row["published_at"].isoformat() if row["published_at"] else None,
            **(row["payload"] or {}),
        }
        for row in rows
        if row["id"] in refs
    }


def _annotations(conn: Connection, material_id: UUID, viewer: str, version_id: UUID) -> list[dict]:
    rows = _rows(
        conn,
        """
        SELECT a.id, a.kind, a.body, a.payload, a.status, a.created_at,
               t.segment_uid, t.content_version_id, t.level, t.start_ms, t.end_ms,
               t.char_start, t.char_end, t.surface_snapshot
        FROM core.annotations a
        JOIN core.annotation_targets t ON t.annotation_id = a.id
        WHERE a.material_content_item_uuid = :mid
          AND a.owner_key = :owner
          AND a.status <> 'archived'
        ORDER BY a.created_at
        """,
        {"mid": material_id, "owner": viewer},
    )
    grouped: dict[str, dict] = {}
    for row in rows:
        annotation = grouped.setdefault(
            str(row["id"]),
            {
                "id": str(row["id"]),
                "kind": row["kind"],
                "body": row["body"],
                "payload": row["payload"] or {},
                "status": row["status"],
                "createdAt": row["created_at"].isoformat(),
                "basedOnOldVersion": row["content_version_id"] != version_id,
                "targets": [],
            },
        )
        annotation["targets"].append(
            {
                "segmentUid": str(row["segment_uid"]),
                "contentVersionId": str(row["content_version_id"]),
                "level": row["level"],
                "startMs": row["start_ms"],
                "endMs": row["end_ms"],
                "charStart": row["char_start"],
                "charEnd": row["char_end"],
                "surface": row["surface_snapshot"],
            }
        )
    return list(grouped.values())


def _overlays(conn: Connection, material_id: UUID, viewer: str, version_id: UUID) -> list[dict]:
    rows = _rows(
        conn,
        """
        SELECT id, kind, lens, base_version_id, origin, status, proposed_change, overlay, created_at
        FROM core.personal_overlays
        WHERE material_content_item_uuid = :mid
          AND owner_key = :owner
          AND status <> 'rejected'
        ORDER BY created_at
        """,
        {"mid": material_id, "owner": viewer},
    )
    result = []
    for row in rows:
        stale = row["base_version_id"] != version_id
        result.append(
            {
                "id": str(row["id"]),
                "kind": row["kind"],
                "lens": row["lens"],
                "baseVersionId": str(row["base_version_id"]),
                "origin": row["origin"],
                "status": row["status"],
                "proposedChange": row["proposed_change"] or {},
                "overlay": row["overlay"] or {},
                "basedOnOldVersion": stale,
                "active": not stale and row["status"] in {"draft", "submitted", "accepted"},
                "createdAt": row["created_at"].isoformat(),
            }
        )
    return result


def _apply_structure_edits(nodes: list[dict], overlays: list[dict]) -> tuple[list[dict], list[dict]]:
    """Apply personal split/merge to the read model, referencing canonical uids only."""
    by_uid = {node["uid"]: node for node in nodes}
    children: dict[str | None, list[dict]] = defaultdict(list)
    for node in nodes:
        children[node["parentUid"]].append(node)
    for group in children.values():
        group.sort(key=lambda item: item["ordinal"])

    applied: list[dict] = []
    virtual_nodes: list[dict] = []
    for overlay in overlays:
        if not overlay["active"] or overlay["kind"] != "structure_edit":
            continue
        ops = (overlay["proposedChange"] or {}).get("ops") or []
        for op in ops:
            if op.get("op") == "split":
                parent = by_uid.get(str(op.get("parentUid")))
                if parent is None:
                    continue
                members = [node for node in children.get(parent["uid"], []) if not node.get("virtual")]
                if len(members) < 2:
                    continue
                boundary = op.get("boundaryMs")
                left, right = [], []
                for member in members:
                    if member.get("endMs") is not None and boundary is not None and member["endMs"] <= boundary:
                        left.append(member)
                    else:
                        right.append(member)
                if not left or not right:
                    continue
                pair = []
                for suffix, group in (("a", left), ("b", right)):
                    uid = f"virtual:{overlay['id']}:{suffix}"
                    text = " ".join((node.get("text") or "") for node in group).strip()
                    virtual = {
                        "uid": uid,
                        "parentUid": parent["uid"],
                        "level": parent["level"],
                        "ordinal": 0 if suffix == "a" else 1,
                        "stableKey": f"{parent['stableKey']}/{suffix}",
                        "startMs": min(node["startMs"] for node in group if node["startMs"] is not None)
                        if any(node["startMs"] is not None for node in group) else parent["startMs"],
                        "endMs": max(node["endMs"] for node in group if node["endMs"] is not None)
                        if any(node["endMs"] is not None for node in group) else parent["endMs"],
                        "text": text,
                        "label": "个人切分",
                        "charStart": None,
                        "charEnd": None,
                        "definitionRef": None,
                        "virtual": True,
                        "overlayId": overlay["id"],
                    }
                    for member in group:
                        member["parentUid"] = uid
                    pair.append(virtual)
                virtual_nodes.extend(pair)
                applied.append({"overlayId": overlay["id"], "op": "split", "parentUid": parent["uid"], "virtualUids": [v["uid"] for v in pair]})
            elif op.get("op") == "merge":
                member_uids = [str(uid) for uid in op.get("memberUids") or []]
                members = [by_uid[uid] for uid in member_uids if uid in by_uid]
                if len(members) < 2:
                    continue
                parent_uid = members[0]["parentUid"]
                uid = f"virtual:{overlay['id']}:merged"
                text = " ".join((node.get("text") or "") for node in members).strip()
                virtual = {
                    "uid": uid,
                    "parentUid": parent_uid,
                    "level": members[0]["level"],
                    "ordinal": min(node["ordinal"] for node in members),
                    "stableKey": f"merged/{overlay['id']}",
                    "startMs": min(node["startMs"] for node in members if node["startMs"] is not None)
                    if any(node["startMs"] is not None for node in members) else None,
                    "endMs": max(node["endMs"] for node in members if node["endMs"] is not None)
                    if any(node["endMs"] is not None for node in members) else None,
                    "text": text,
                    "label": "个人合并",
                    "charStart": None,
                    "charEnd": None,
                    "definitionRef": None,
                    "virtual": True,
                    "overlayId": overlay["id"],
                }
                for member in members:
                    member["parentUid"] = uid
                virtual_nodes.append(virtual)
                applied.append({"overlayId": overlay["id"], "op": "merge", "memberUids": member_uids, "virtualUid": uid})
    return nodes + virtual_nodes, applied


def _node_payload(row: dict, definitions: dict[str, dict]) -> dict:
    definition = definitions.get(str(row["definition_ref"])) if row["definition_ref"] else None
    return {
        "uid": str(row["segment_uid"]),
        "parentUid": str(row["parent_uid"]) if row["parent_uid"] else None,
        "level": row["level"],
        "ordinal": row["ordinal"],
        "stableKey": row["stable_key"],
        "startMs": row["start_ms"],
        "endMs": row["end_ms"],
        "charStart": row["char_start"],
        "charEnd": row["char_end"],
        "text": row["text_surface"],
        "label": row["label"],
        "definitionRef": str(row["definition_ref"]) if row["definition_ref"] else None,
        "definition": definition,
        "virtual": False,
        "overlayId": None,
    }


# ---------------------------------------------------------------------------
# schemas
# ---------------------------------------------------------------------------
class StateIn(BaseModel):
    materialId: UUID
    viewerId: UUID
    activeLens: Literal["preview", "learn", "review", "recite", "create"] = "preview"
    viewportByLens: dict[str, Any] = Field(default_factory=dict)
    selection: dict[str, Any] | None = None
    playheadMs: int = Field(default=0, ge=0, le=86_400_000)
    tracks: dict[str, bool] = Field(default_factory=lambda: {"video": True, "audio": True, "text": True})
    collapsedUids: list[str] = Field(default_factory=list)
    startIntent: dict[str, Any] | None = None
    learningState: dict[str, Any] = Field(default_factory=dict)
    rate: float = Field(default=1.0, ge=0.5, le=2.0)


class TargetIn(BaseModel):
    segmentUid: UUID
    level: str
    startMs: int | None = None
    endMs: int | None = None
    charStart: int | None = None
    charEnd: int | None = None
    surface: str | None = None


class AnnotationIn(BaseModel):
    materialId: UUID
    viewerId: UUID
    kind: Literal["note", "question", "mask", "bookmark"]
    body: str | None = Field(default=None, max_length=4000)
    payload: dict[str, Any] = Field(default_factory=dict)
    target: TargetIn


class SplitIn(BaseModel):
    materialId: UUID
    viewerId: UUID
    parentUid: UUID
    boundaryMs: int


class MergeIn(BaseModel):
    materialId: UUID
    viewerId: UUID
    memberUids: list[UUID] = Field(min_length=2, max_length=50)


class EventIn(BaseModel):
    materialId: UUID
    viewerId: UUID
    versionId: UUID | None = None
    lens: Literal["preview", "learn", "review", "recite", "create"] = "preview"
    eventType: str
    payload: dict[str, Any] = Field(default_factory=dict)
    clientEventId: str | None = None


# ---------------------------------------------------------------------------
# endpoints
# ---------------------------------------------------------------------------
@router.get("/materials")
def list_materials(conn: Connection = Depends(get_conn)) -> list[dict]:
    rows = _rows(
        conn,
        """
        SELECT ci.id, s.id AS segment_id, s.title, s.summary, s.start_seconds, s.end_seconds,
               v.title AS video_title, v.duration_seconds AS video_duration
        FROM core.content_items ci
        JOIN public.segments s ON s.id::text = ci.source_id
        JOIN public.video_sources v ON v.id = s.video_source_id
        WHERE ci.module = 'listening' AND ci.kind = 'segment'
        ORDER BY ci.created_at
        """,
    )
    result = []
    for row in rows:
        try:
            version = _current_version(conn, row["id"])
        except HTTPException:
            continue
        result.append(
            {
                "id": str(row["id"]),
                "segmentId": str(row["segment_id"]),
                "title": row["title"],
                "summary": row["summary"],
                "durationMs": int(float(row["end_seconds"]) * 1000),
                "videoTitle": row["video_title"],
                "versionId": str(version["id"]),
                "versionNo": version["version_no"],
                "demoStructure": bool((version["payload"] or {}).get("demo_structure")),
                "media": {
                    "video": "/media/demo/seg01/proto_media.mp4",
                    "audio": "/media/demo/seg01/seg01_16k_mono.wav",
                    "poster": "/media/demo/seg01/poster.jpg",
                },
            }
        )
    return result


def _decorate_counts(nodes: list[dict], annotations: list[dict]) -> None:
    annotation_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"note": 0, "mask": 0})
    for annotation in annotations:
        for target in annotation["targets"]:
            if annotation["kind"] in {"note", "mask"}:
                annotation_counts[target["segmentUid"]][annotation["kind"]] += 1
    child_counts: dict[str, int] = defaultdict(int)
    for node in nodes:
        if node.get("parentUid"):
            child_counts[node["parentUid"]] += 1
    for node in nodes:
        counts = annotation_counts.get(node["uid"], {"note": 0, "mask": 0})
        node["noteCount"] = counts["note"]
        node["masked"] = counts["mask"] > 0
        node["childCount"] = child_counts.get(node["uid"], 0)
        node["hasChildren"] = node["childCount"] > 0


def _load_nodes(
    conn: Connection, material_id: UUID, version: dict, viewer: str
) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    rows = _rows(
        conn,
        """
        SELECT segment_uid, parent_uid, level, ordinal, stable_key, start_ms, end_ms,
               char_start, char_end, text_surface, label, definition_ref
        FROM core.structure_segments
        WHERE content_version_id = :vid
        ORDER BY path
        """,
        {"vid": version["id"]},
    )
    definitions = _definitions(conn, {row["definition_ref"] for row in rows if row["definition_ref"]})
    nodes = [_node_payload(row, definitions) for row in rows]
    overlays = _overlays(conn, material_id, viewer, version["id"])
    nodes, applied = _apply_structure_edits(nodes, overlays)
    annotations = _annotations(conn, material_id, viewer, version["id"])
    _decorate_counts(nodes, annotations)
    return nodes, overlays, annotations, applied


def _transcript(conn: Connection, version_id: UUID) -> list[dict]:
    rows = _rows(
        conn,
        """
        WITH RECURSIVE chain AS (
            SELECT w.segment_uid AS word_uid, w.parent_uid AS ancestor_uid
            FROM core.structure_segments w
            WHERE w.content_version_id = :vid AND w.level = 'word'
            UNION ALL
            SELECT c.word_uid, cur.parent_uid
            FROM chain c
            JOIN core.structure_segments cur
              ON cur.content_version_id = :vid
             AND cur.segment_uid = c.ancestor_uid
             AND cur.level <> 'sentence'
        )
        SELECT w.segment_uid, w.text_surface, w.start_ms, w.end_ms, w.char_start,
               w.char_end, w.ordinal, w.parent_uid, s.segment_uid AS sentence_uid
        FROM core.structure_segments w
        JOIN chain ON chain.word_uid = w.segment_uid
        JOIN core.structure_segments s
          ON s.content_version_id = :vid
         AND s.segment_uid = chain.ancestor_uid
         AND s.level = 'sentence'
        WHERE w.content_version_id = :vid AND w.level = 'word'
        ORDER BY s.path, w.ordinal
        """,
        {"vid": version_id},
    )
    return [
        {
            "uid": str(row["segment_uid"]),
            "sentenceUid": str(row["sentence_uid"]),
            "text": row["text_surface"],
            "startMs": row["start_ms"],
            "endMs": row["end_ms"],
            "charStart": row["char_start"],
            "charEnd": row["char_end"],
        }
        for row in rows
    ]


@router.get("/materials/{material_id}/transcript")
def get_transcript(
    material_id: UUID,
    request: Request,
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    conn: Connection = Depends(get_conn),
) -> dict:
    version = _version(conn, material_id, version_id)
    return {
        "versionId": str(version["id"]),
        "tokens": _transcript(conn, version["id"]),
    }


@router.get("/materials/{material_id}/tree")
def get_tree(
    material_id: UUID,
    request: Request,
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    depth: int | None = Query(default=None, ge=0, le=6),
    include_transcript: bool = Query(default=False, alias="includeTranscript"),
    conn: Connection = Depends(get_conn),
) -> dict:
    viewer = _viewer(request, viewer_id)
    material = _material(conn, material_id)
    version = _version(conn, material_id, version_id)
    current = _current_version(conn, material_id)
    nodes, overlays, annotations, applied = _load_nodes(conn, material_id, version, viewer)
    total_count = len(nodes)
    visible = nodes
    if depth is not None:
        visible = [node for node in nodes if LEVEL_DEPTH.get(node["level"], 9) <= depth]
    level_counts: dict[str, int] = defaultdict(int)
    for node in nodes:
        level_counts[node["level"]] += 1

    payload = {
        "material": {
            "id": str(material["id"]),
            "segmentId": str(material["segment_id"]),
            "title": material["title"],
            "summary": material["summary"],
            "durationMs": int(float(material["end_seconds"]) * 1000),
            "media": {
                "video": "/media/demo/seg01/proto_media.mp4",
                "audio": "/media/demo/seg01/seg01_16k_mono.wav",
                "poster": "/media/demo/seg01/poster.jpg",
            },
        },
        "version": {
            "id": str(version["id"]),
            "versionNo": version["version_no"],
            "status": version["status"],
            "publishedAt": version["published_at"].isoformat() if version["published_at"] else None,
            "demoStructure": bool((version["payload"] or {}).get("demo_structure")),
            "payload": version["payload"] or {},
        },
        "currentVersionId": str(current["id"]),
        "currentVersionNo": current["version_no"],
        "isHistorical": version["id"] != current["id"],
        "nodes": visible,
        "annotations": annotations,
        "overlays": overlays,
        "appliedEdits": applied,
        "totalCount": total_count,
        "loadedCount": len(visible),
        "levelCounts": dict(level_counts),
        "depth": depth,
    }
    if include_transcript:
        payload["transcript"] = _transcript(conn, version["id"])
    return payload


@router.get("/materials/{material_id}/children")
def get_children(
    material_id: UUID,
    request: Request,
    parent_uid: str = Query(alias="parentUid"),
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    conn: Connection = Depends(get_conn),
) -> dict:
    viewer = _viewer(request, viewer_id)
    _material(conn, material_id)
    version = _version(conn, material_id, version_id)
    nodes, overlays, annotations, applied = _load_nodes(conn, material_id, version, viewer)
    if not any(node["uid"] == parent_uid for node in nodes):
        raise HTTPException(status_code=404, detail="parent object not found in version")
    children = sorted(
        (node for node in nodes if node.get("parentUid") == parent_uid),
        key=lambda node: node["ordinal"],
    )
    return {
        "parentUid": parent_uid,
        "nodes": children,
        "annotations": annotations,
        "overlays": overlays,
        "appliedEdits": applied,
    }


@router.get("/materials/{material_id}/nodes")
def get_nodes_by_level(
    material_id: UUID,
    request: Request,
    level: str = Query(),
    parent_uid: str | None = Query(default=None, alias="parentUid"),
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    conn: Connection = Depends(get_conn),
) -> dict:
    if level not in LEVELS:
        raise HTTPException(status_code=400, detail="unknown level")
    viewer = _viewer(request, viewer_id)
    _material(conn, material_id)
    version = _version(conn, material_id, version_id)
    nodes, overlays, annotations, applied = _load_nodes(conn, material_id, version, viewer)
    by_uid = {node["uid"]: node for node in nodes}

    def under_parent(node: dict) -> bool:
        cursor = node
        seen = 0
        while cursor.get("parentUid") and seen < 16:
            if cursor["parentUid"] == parent_uid:
                return True
            cursor = by_uid.get(cursor["parentUid"], {})
            seen += 1
        return False

    selected = [
        node
        for node in nodes
        if node["level"] == level and (parent_uid is None or under_parent(node))
    ]
    return {
        "level": level,
        "parentUid": parent_uid,
        "nodes": selected,
        "annotations": annotations,
        "overlays": overlays,
        "appliedEdits": applied,
    }


@router.get("/materials/{material_id}/node")
def get_node(
    material_id: UUID,
    request: Request,
    uid: str = Query(),
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    conn: Connection = Depends(get_conn),
) -> dict:
    viewer = _viewer(request, viewer_id)
    _material(conn, material_id)
    version = _version(conn, material_id, version_id)
    nodes, overlays, annotations, applied = _load_nodes(conn, material_id, version, viewer)
    by_uid = {node["uid"]: node for node in nodes}
    node = by_uid.get(uid)
    if node is None:
        raise HTTPException(status_code=404, detail="object not found in version")
    path: list[dict] = []
    cursor = node
    seen = 0
    while cursor is not None and seen < 16:
        if cursor["uid"] != uid:
            path.append(cursor)
        cursor = by_uid.get(cursor.get("parentUid") or "")
        seen += 1
    return {
        "node": node,
        "path": list(reversed(path)),
        "annotations": annotations,
        "overlays": overlays,
        "appliedEdits": applied,
    }


@router.get("/state")
def get_state(
    material_id: UUID = Query(alias="materialId"),
    viewer_id: UUID = Query(alias="viewerId"),
    conn: Connection = Depends(get_conn),
) -> dict:
    row = _one(
        conn,
        """
        SELECT active_lens, viewport_by_lens, selection, playhead_ms, tracks, collapsed_uids,
               start_intent, learning_state, rate, updated_at
        FROM core.viewer_states
        WHERE owner_key = :owner AND material_content_item_uuid = :mid
        """,
        {"owner": str(viewer_id), "mid": material_id},
    )
    if row is None:
        return {
            "activeLens": "preview",
            "viewportByLens": {},
            "selection": None,
            "playheadMs": 0,
            "tracks": {"video": True, "audio": True, "text": True},
            "collapsedUids": [],
            "startIntent": None,
            "learningState": {},
            "rate": 1.0,
            "saved": False,
        }
    return {
        "activeLens": row["active_lens"],
        "viewportByLens": row["viewport_by_lens"] or {},
        "selection": row["selection"],
        "playheadMs": row["playhead_ms"],
        "tracks": row["tracks"] or {"video": True, "audio": True, "text": True},
        "collapsedUids": row["collapsed_uids"] or [],
        "startIntent": row["start_intent"],
        "learningState": row["learning_state"] or {},
        "rate": row["rate"],
        "saved": True,
        "updatedAt": row["updated_at"].isoformat(),
    }


@router.put("/state")
def put_state(payload: StateIn, conn: Connection = Depends(get_conn)) -> dict:
    if payload.activeLens not in LENSES:
        raise HTTPException(status_code=400, detail="unknown lens")
    conn.execute(
        text(
            """
            INSERT INTO core.viewer_states
                (owner_key, material_content_item_uuid, active_lens, viewport_by_lens,
                 selection, playhead_ms, tracks, collapsed_uids, start_intent,
                 learning_state, rate, updated_at)
            VALUES (:owner, :mid, :lens, CAST(:viewports AS jsonb), CAST(:selection AS jsonb),
                    :playhead, CAST(:tracks AS jsonb), CAST(:collapsed AS jsonb),
                    CAST(:start_intent AS jsonb), CAST(:learning_state AS jsonb), :rate, now())
            ON CONFLICT (owner_key, material_content_item_uuid) DO UPDATE SET
                active_lens = EXCLUDED.active_lens,
                viewport_by_lens = EXCLUDED.viewport_by_lens,
                selection = EXCLUDED.selection,
                playhead_ms = EXCLUDED.playhead_ms,
                tracks = EXCLUDED.tracks,
                collapsed_uids = EXCLUDED.collapsed_uids,
                start_intent = EXCLUDED.start_intent,
                learning_state = EXCLUDED.learning_state,
                rate = EXCLUDED.rate,
                updated_at = now()
            """
        ),
        {
            "owner": str(payload.viewerId),
            "mid": payload.materialId,
            "lens": payload.activeLens,
            "viewports": json.dumps(payload.viewportByLens),
            "selection": json.dumps(payload.selection) if payload.selection is not None else None,
            "playhead": payload.playheadMs,
            "tracks": json.dumps(payload.tracks),
            "collapsed": json.dumps(payload.collapsedUids),
            "start_intent": json.dumps(payload.startIntent) if payload.startIntent is not None else None,
            "learning_state": json.dumps(payload.learningState),
            "rate": payload.rate,
        },
    )
    conn.commit()
    return {"saved": True, "updatedAt": datetime.now(UTC).isoformat()}


@router.get("/annotations")
def list_annotations(
    material_id: UUID = Query(alias="materialId"),
    viewer_id: UUID = Query(alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    conn: Connection = Depends(get_conn),
) -> list[dict]:
    version = _version(conn, material_id, version_id)
    return _annotations(conn, material_id, str(viewer_id), version["id"])


@router.post("/annotations", status_code=201)
def create_annotation(payload: AnnotationIn, conn: Connection = Depends(get_conn)) -> dict:
    current = _current_version(conn, payload.materialId)
    target = payload.target
    if target.level not in LEVELS:
        raise HTTPException(status_code=400, detail="unknown level")
    parent = _one(
        conn,
        """
        SELECT segment_uid, level FROM core.structure_segments
        WHERE content_version_id = :vid AND segment_uid = :uid
        """,
        {"vid": current["id"], "uid": target.segmentUid},
    )
    if parent is None:
        raise HTTPException(status_code=404, detail="target object not found in current version")
    annotation_id = uuid4()
    conn.execute(
        text(
            """
            INSERT INTO core.annotations
                (id, owner_key, material_content_item_uuid, kind, body, payload)
            VALUES (:id, :owner, :mid, :kind, :body, CAST(:payload AS jsonb))
            """
        ),
        {
            "id": annotation_id,
            "owner": str(payload.viewerId),
            "mid": payload.materialId,
            "kind": payload.kind,
            "body": payload.body,
            "payload": json.dumps(payload.payload),
        },
    )
    conn.execute(
        text(
            """
            INSERT INTO core.annotation_targets
                (annotation_id, segment_uid, content_version_id, anchor_kind, level,
                 start_ms, end_ms, char_start, char_end, surface_snapshot)
            VALUES (:aid, :uid, :vid, :anchor, :level, :start, :end, :char_start, :char_end, :surface)
            """
        ),
        {
            "aid": annotation_id,
            "uid": target.segmentUid,
            "vid": current["id"],
            "anchor": "mask" if payload.kind == "mask" else "object",
            "level": target.level,
            "start": target.startMs,
            "end": target.endMs,
            "char_start": target.charStart,
            "char_end": target.charEnd,
            "surface": target.surface,
        },
    )
    conn.commit()
    return {
        "id": str(annotation_id),
        "kind": payload.kind,
        "body": payload.body,
        "contentVersionId": str(current["id"]),
    }


@router.delete("/annotations/{annotation_id}", status_code=204)
def delete_annotation(
    annotation_id: UUID,
    viewer_id: UUID = Query(alias="viewerId"),
    conn: Connection = Depends(get_conn),
) -> Response:
    result = conn.execute(
        text("DELETE FROM core.annotations WHERE id = :id AND owner_key = :owner"),
        {"id": annotation_id, "owner": str(viewer_id)},
    )
    conn.commit()
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="annotation not found")
    return Response(status_code=204)


@router.post("/overlays/split", status_code=201)
def split_object(payload: SplitIn, conn: Connection = Depends(get_conn)) -> dict:
    current = _current_version(conn, payload.materialId)
    parent = _one(
        conn,
        """
        SELECT segment_uid, level, start_ms, end_ms FROM core.structure_segments
        WHERE content_version_id = :vid AND segment_uid = :uid
        """,
        {"vid": current["id"], "uid": payload.parentUid},
    )
    if parent is None:
        raise HTTPException(status_code=404, detail="parent object not found in current version")
    if parent["level"] not in {"paragraph", "sentence", "chunk"}:
        raise HTTPException(status_code=400, detail="split is only available on paragraph/sentence/chunk")
    children = _rows(
        conn,
        """
        SELECT segment_uid, start_ms, end_ms FROM core.structure_segments
        WHERE content_version_id = :vid AND parent_uid = :uid
        ORDER BY ordinal
        """,
        {"vid": current["id"], "uid": payload.parentUid},
    )
    left = [row for row in children if row["end_ms"] is not None and row["end_ms"] <= payload.boundaryMs]
    right = [row for row in children if row not in left]
    if not left or not right:
        raise HTTPException(status_code=400, detail="boundary must leave at least one child on each side")
    overlay_id = uuid4()
    proposed = {
        "ops": [
            {
                "op": "split",
                "parentUid": str(payload.parentUid),
                "leftChildUids": [str(row["segment_uid"]) for row in left],
                "rightChildUids": [str(row["segment_uid"]) for row in right],
                "boundaryMs": payload.boundaryMs,
            }
        ]
    }
    conn.execute(
        text(
            """
            INSERT INTO core.personal_overlays
                (id, owner_key, material_content_item_uuid, kind, base_version_id, origin,
                 status, proposed_change, overlay)
            VALUES (:id, :owner, :mid, 'structure_edit', :base, 'personal', 'draft',
                    CAST(:change AS jsonb), '{}'::jsonb)
            """
        ),
        {
            "id": overlay_id,
            "owner": str(payload.viewerId),
            "mid": payload.materialId,
            "base": current["id"],
            "change": json.dumps(proposed),
        },
    )
    annotation_id = uuid4()
    conn.execute(
        text(
            """
            INSERT INTO core.annotations
                (id, owner_key, material_content_item_uuid, kind, payload)
            VALUES (:id, :owner, :mid, 'split', CAST(:payload AS jsonb))
            """
        ),
        {"id": annotation_id, "owner": str(payload.viewerId), "mid": payload.materialId, "payload": json.dumps({"overlayId": str(overlay_id)})},
    )
    conn.execute(
        text(
            """
            INSERT INTO core.annotation_targets
                (annotation_id, segment_uid, content_version_id, anchor_kind, level,
                 start_ms, end_ms, surface_snapshot)
            VALUES (:aid, :uid, :vid, 'range', :level, :start, :end, NULL)
            """
        ),
        {
            "aid": annotation_id,
            "uid": payload.parentUid,
            "vid": current["id"],
            "level": parent["level"],
            "start": parent["start_ms"],
            "end": payload.boundaryMs,
        },
    )
    conn.commit()
    return {
        "id": str(overlay_id),
        "kind": "structure_edit",
        "baseVersionId": str(current["id"]),
        "origin": "personal",
        "status": "draft",
        "proposedChange": proposed,
        "annotationId": str(annotation_id),
    }


@router.post("/overlays/merge", status_code=201)
def merge_objects(payload: MergeIn, conn: Connection = Depends(get_conn)) -> dict:
    current = _current_version(conn, payload.materialId)
    placeholders = ", ".join(f":u{index}" for index in range(len(payload.memberUids)))
    params: dict[str, Any] = {"vid": current["id"]}
    params.update({f"u{index}": uid for index, uid in enumerate(payload.memberUids)})
    members = _rows(
        conn,
        f"""
        SELECT segment_uid, parent_uid, level, ordinal, start_ms, end_ms
        FROM core.structure_segments
        WHERE content_version_id = :vid AND segment_uid IN ({placeholders})
        ORDER BY ordinal
        """,
        params,
    )
    if len(members) != len(payload.memberUids):
        raise HTTPException(status_code=404, detail="one or more members not found")
    if len({(row["parent_uid"], row["level"]) for row in members}) != 1:
        raise HTTPException(status_code=400, detail="merge requires same parent and level")
    ordered = sorted(members, key=lambda row: row["ordinal"])
    if any(b["ordinal"] - a["ordinal"] != 1 for a, b in zip(ordered, ordered[1:], strict=False)):
        raise HTTPException(status_code=400, detail="merge requires adjacent siblings")
    overlay_id = uuid4()
    proposed = {
        "ops": [
            {
                "op": "merge",
                "memberUids": [str(row["segment_uid"]) for row in ordered],
                "mergedUid": str(ordered[0]["segment_uid"]),
                "range": {"startMs": ordered[0]["start_ms"], "endMs": ordered[-1]["end_ms"]},
            }
        ]
    }
    conn.execute(
        text(
            """
            INSERT INTO core.personal_overlays
                (id, owner_key, material_content_item_uuid, kind, base_version_id, origin,
                 status, proposed_change, overlay)
            VALUES (:id, :owner, :mid, 'structure_edit', :base, 'personal', 'draft',
                    CAST(:change AS jsonb), '{}'::jsonb)
            """
        ),
        {
            "id": overlay_id,
            "owner": str(payload.viewerId),
            "mid": payload.materialId,
            "base": current["id"],
            "change": json.dumps(proposed),
        },
    )
    conn.commit()
    return {"id": str(overlay_id), "proposedChange": proposed}


@router.get("/overlays")
def list_overlays(
    material_id: UUID = Query(alias="materialId"),
    viewer_id: UUID = Query(alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    conn: Connection = Depends(get_conn),
) -> list[dict]:
    version = _version(conn, material_id, version_id)
    return _overlays(conn, material_id, str(viewer_id), version["id"])


@router.get("/overlays/export")
def export_overlays(
    material_id: UUID = Query(alias="materialId"),
    viewer_id: UUID = Query(alias="viewerId"),
    conn: Connection = Depends(get_conn),
) -> dict:
    current = _current_version(conn, material_id)
    overlays = _overlays(conn, material_id, str(viewer_id), current["id"])
    return {
        "schema": "langlab.workbench.personal-overlay.v1",
        "materialId": str(material_id),
        "exportedAt": datetime.now(UTC).isoformat(),
        "overlays": overlays,
    }


@router.delete("/overlays/{overlay_id}", status_code=204)
def delete_overlay(
    overlay_id: UUID,
    viewer_id: UUID = Query(alias="viewerId"),
    conn: Connection = Depends(get_conn),
) -> Response:
    row = _one(
        conn,
        "SELECT id FROM core.personal_overlays WHERE id = :id AND owner_key = :owner",
        {"id": overlay_id, "owner": str(viewer_id)},
    )
    if row is None:
        raise HTTPException(status_code=404, detail="overlay not found")
    conn.execute(
        text("DELETE FROM core.annotations WHERE owner_key = :owner AND payload->>'overlayId' = :oid"),
        {"owner": str(viewer_id), "oid": str(overlay_id)},
    )
    conn.execute(text("DELETE FROM core.personal_overlays WHERE id = :id"), {"id": overlay_id})
    conn.commit()
    return Response(status_code=204)


@router.post("/materials/{material_id}/simulate-version")
def simulate_version(material_id: UUID, conn: Connection = Depends(get_conn)) -> dict:
    current = _current_version(conn, material_id)
    next_no = current["version_no"] + 1
    new_id = uuid4()
    conn.execute(
        text(
            """
            INSERT INTO core.content_versions
                (id, content_item_uuid, kind, version_no, status, parent_version_id, payload, content_hash, published_at)
            SELECT :new_id, content_item_uuid, kind, :next_no, 'published', id,
                   jsonb_set(payload, '{simulated}', 'true'::jsonb), content_hash, now()
            FROM core.content_versions WHERE id = :old_id
            """
        ),
        {"new_id": new_id, "next_no": next_no, "old_id": current["id"]},
    )
    old_rows = _rows(
        conn,
        "SELECT * FROM core.structure_segments WHERE content_version_id = :vid ORDER BY path",
        {"vid": current["id"]},
    )
    old_to_new: dict[UUID, UUID] = {}
    for row in old_rows:
        old_to_new[row["segment_uid"]] = uuid4()
    for row in old_rows:
        conn.execute(
            text(
                """
                INSERT INTO core.structure_segments
                    (id, segment_uid, content_version_id, material_content_item_uuid,
                     parent_id, parent_uid, level, ordinal, stable_key, path,
                     start_ms, end_ms, start_token_ordinal, end_token_ordinal,
                     char_start, char_end, text_surface, text_normalized, label, language,
                     anchor_status, primary_token_id, knowledge_entry_id, definition_ref,
                     source, model_version, confidence, review_status, derived_from_id,
                     flags, metadata)
                SELECT :id, segment_uid, :new_vid, material_content_item_uuid,
                       NULL, parent_uid, level, ordinal, stable_key, path,
                       start_ms, end_ms, start_token_ordinal, end_token_ordinal,
                       char_start, char_end, text_surface, text_normalized, label, language,
                       anchor_status, primary_token_id, knowledge_entry_id, definition_ref,
                       source, model_version, confidence, review_status, derived_from_id,
                       flags, metadata
                FROM core.structure_segments WHERE id = :old_id
                """
            ),
            {"id": old_to_new[row["segment_uid"]], "new_vid": new_id, "old_id": row["id"]},
        )
    for row in old_rows:
        parent_uid = row["parent_uid"]
        if parent_uid:
            conn.execute(
                text(
                    "UPDATE core.structure_segments SET parent_id = :parent WHERE content_version_id = :vid AND segment_uid = :uid"
                ),
                {"parent": old_to_new[parent_uid], "vid": new_id, "uid": row["segment_uid"]},
            )
    conn.execute(
        text("UPDATE core.content_versions SET status = 'superseded' WHERE id = :id"),
        {"id": current["id"]},
    )
    conn.commit()
    return {"versionId": str(new_id), "versionNo": next_no}


@router.post("/events", status_code=202)
def record_event(payload: EventIn, conn: Connection = Depends(get_conn)) -> dict:
    if payload.eventType not in EVENT_TYPES:
        raise HTTPException(status_code=400, detail="unknown workbench event type")
    event_id = uuid4()
    client_event_id = payload.clientEventId or f"wb-{event_id.hex[:24]}"
    source = _one(
        conn,
        "SELECT source_id FROM core.content_items WHERE id = :id",
        {"id": payload.materialId},
    )
    conn.execute(
        text(
            """
            INSERT INTO core.activity_events
                (id, module_id, session_id, anonymous_id, client_event_id, event_type,
                 content_item_id, content_item_uuid, content_version_id, lens, payload)
            VALUES (:id, 'workbench', :session, :anonymous, :client_event, :event_type,
                    :content_item_id, :content_item, :content_version, :lens, CAST(:payload AS jsonb))
            ON CONFLICT (module_id, session_id, client_event_id) DO NOTHING
            """
        ),
        {
            "id": event_id,
            "session": payload.viewerId,
            "anonymous": payload.viewerId,
            "client_event": client_event_id[:80],
            "event_type": payload.eventType,
            "content_item_id": source["source_id"] if source else None,
            "content_item": payload.materialId,
            "content_version": payload.versionId,
            "lens": payload.lens,
            "payload": json.dumps(payload.payload),
        },
    )
    conn.commit()
    return {"accepted": True, "eventId": str(event_id)}


@router.get("/versions")
def list_versions(
    material_id: UUID = Query(alias="materialId"),
    conn: Connection = Depends(get_conn),
) -> list[dict]:
    rows = _rows(
        conn,
        """
        SELECT id, version_no, status, payload, published_at, created_at
        FROM core.content_versions
        WHERE content_item_uuid = :mid AND kind = 'structure'
        ORDER BY version_no
        """,
        {"mid": material_id},
    )
    return [
        {
            "id": str(row["id"]),
            "versionNo": row["version_no"],
            "status": row["status"],
            "publishedAt": row["published_at"].isoformat() if row["published_at"] else None,
            "payload": row["payload"] or {},
        }
        for row in rows
    ]
