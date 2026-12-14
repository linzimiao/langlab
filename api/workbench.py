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
from .workbench_versions import resolve_version

router = APIRouter(prefix="/api/workbench", tags=["workbench"])

LENSES = {"preview", "learn", "review", "recite", "create"}
STRUCTURAL_LEVELS = {
    "material",
    "chapter",
    "paragraph",
    "sentence",
    "chunk",
    "word",
    "morpheme",
    "letter_cluster",
}
LEVELS = STRUCTURAL_LEVELS
SUMMARY_SCOPES = {"material", "chapter", "paragraph"}
EVENT_TYPES = {
    "workbench_open",
    "workbench_close",
    "lens_switch",
    "selection_change",
    "selection_rebind",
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
    "overlay_change",
    "panel_change",
    "follow_change",
    "stale_dropped",
    "viewer_state_saved",
    "loop_change",
    "rate_change",
    "subtitle_mode_change",
    "translation_toggle",
    "zoom_change",
    "timing_calibration_change",
    "media_source_change",
    "caption_placement_change",
}

LEVEL_DEPTH = {
    "material": 0,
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


def _normalized_mask(media: dict) -> dict:
    raw = media.get("burned_in_mask") or media.get("burnedInMask") or {}
    try:
        top = float(raw.get("topPct", raw.get("top_pct", 69)))
        height = float(raw.get("heightPct", raw.get("height_pct", 28.5)))
    except (TypeError, ValueError):
        top, height = 69.0, 28.5
    if (top, height) == (78.0, 22.0):
        # Pre-cut-2 assets stored the old hard-coded calibration. Content rows are
        # immutable, so the legacy pair is read as "unset" instead of being
        # rewritten in place.
        top, height = 69.0, 28.5
    if not (0 <= top <= 100 and 0 < height <= 100 and top + height <= 100):
        top, height = 69.0, 28.5
    return {"topPct": top, "heightPct": height}


def _subtitle_surface(value: str | None) -> str:
    return "flow" if value in (None, "", "app", "flow") else value


def _material_media(metadata: dict | None, version_payload: dict | None = None) -> dict:
    media = {
        **((metadata or {}).get("media") or {}),
        **((version_payload or {}).get("media") or {}),
    }
    placement = media.get("caption_placement_default") or media.get("captionPlacementDefault")
    if placement not in {"overlay", "below"}:
        placement = "overlay"
    return {
        "video": media.get("video") or "/media/demo/seg01/proto_media.mp4",
        "audio": media.get("audio") or "/media/demo/seg01/seg01_16k_mono.wav",
        "poster": media.get("poster") or "/media/demo/seg01/poster.jpg",
        "captionsBurnedIn": bool(
            media.get("captions_burned_in") or media.get("captionsBurnedIn")
        ),
        "burnedInMask": _normalized_mask(media),
        "captionPlacementDefault": placement,
        "revision": (metadata or {}).get("revision"),
    }


def _material_flags(metadata: dict | None) -> dict:
    metadata = metadata or {}
    return {
        "draft": bool(metadata.get("draft")),
        "draftNote": metadata.get("draft_note"),
        "segmentLabel": metadata.get("segment_label"),
        "isDefault": bool(metadata.get("is_default")),
    }


def _material(conn: Connection, material_id: UUID) -> dict:
    row = _one(
        conn,
        """
        SELECT ci.id, ci.metadata, s.id AS segment_id, s.title, s.summary,
               s.start_seconds, s.end_seconds,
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
        SELECT cv.id, cv.version_no, cv.status, cv.payload, cv.published_at, cv.created_at
        FROM core.published_pointers pp
        JOIN core.content_versions cv ON cv.id = pp.content_version_id
        WHERE pp.content_item_uuid = :mid AND pp.kind = 'structure' AND pp.language = 'en'
        """,
        {"mid": material_id},
    )
    if row is None:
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


def _version(
    conn: Connection,
    material_id: UUID,
    version_id: UUID | None,
    content_version: UUID | None = None,
) -> tuple[dict, bool]:
    """Return (version, stale).

    ``version_id`` explicitly opens a historical version.  ``content_version``
    is the version the client expects; a mismatch is returned with ``stale`` so
    the client can drop the payload instead of merging it.
    """
    current = _current_version(conn, material_id)
    if version_id is None and content_version is None:
        return current, False
    ids = [uid for uid in (version_id, content_version) if uid is not None]
    placeholders = ", ".join(f":v{index}" for index in range(len(ids)))
    params: dict[str, Any] = {"mid": material_id}
    params.update({f"v{index}": uid for index, uid in enumerate(ids)})
    existing = {
        str(row["id"])
        for row in _rows(
            conn,
            f"""
            SELECT id FROM core.content_versions
            WHERE content_item_uuid = :mid AND kind = 'structure'
              AND id IN ({placeholders})
            """,
            params,
        )
    }
    resolution = resolve_version(
        str(current["id"]),
        requested_version_id=str(version_id) if version_id else None,
        expected_version_id=str(content_version) if content_version else None,
        available_version_ids=existing,
    )
    if resolution.missing and version_id is not None:
        raise HTTPException(status_code=410, detail="structure version missing")
    if resolution.content_version_id == str(current["id"]):
        return current, resolution.stale
    row = _one(
        conn,
        """
        SELECT id, version_no, status, payload, published_at, created_at
        FROM core.content_versions
        WHERE id = :vid AND content_item_uuid = :mid AND kind = 'structure'
        """,
        {"vid": resolution.content_version_id, "mid": material_id},
    )
    if row is None:
        return current, True
    return row, resolution.stale


def _response_meta(
    version: dict,
    stale: bool,
    selection_token: int | None = None,
) -> dict:
    meta = {
        "content_version": str(version["id"]),
        "contentVersion": str(version["id"]),
        "stale": stale,
    }
    if selection_token is not None:
        meta["selection_token"] = selection_token
        meta["selectionToken"] = selection_token
    return meta


def _definitions(conn: Connection, refs: set[UUID]) -> dict[str, dict]:
    if not refs:
        return {}
    rows = _rows(
        conn,
        """
        SELECT id, version_no, status, payload, published_at
        FROM core.content_versions
        WHERE kind = 'knowledge_entry'
        """,
    )
    return {
        str(row["id"]): {
            "versionId": str(row["id"]),
            "versionNo": row["version_no"],
            "status": row["status"],
            "published": row["status"] == "published" and row["published_at"] is not None,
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
        SELECT a.id, a.kind, a.body, a.payload, a.status, a.created_at, a.content_version_id,
               t.segment_uid, t.content_version_id AS target_version_id, t.level, t.start_ms, t.end_ms,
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
                "contentVersionId": str(row["content_version_id"]),
                "basedOnOldVersion": row["content_version_id"] != version_id,
                "targets": [],
            },
        )
        annotation["targets"].append(
            {
                "segmentUid": str(row["segment_uid"]),
                "contentVersionId": str(row["target_version_id"]),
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


def _structure_warnings(virtual: dict, children: list[dict]) -> list[dict]:
    warnings: list[dict] = []
    ordered = sorted(children, key=lambda item: (item["startMs"] is None, item["startMs"] or 0, item["ordinal"]))
    previous_end: int | None = None
    for child in ordered:
        start = child.get("startMs")
        end = child.get("endMs")
        if start is None or end is None:
            continue
        if previous_end is not None:
            if start > previous_end:
                warnings.append(
                    {
                        "code": "gap",
                        "overlayId": virtual["overlayId"],
                        "parentUid": virtual["uid"],
                        "fromMs": previous_end,
                        "toMs": start,
                    }
                )
            elif start < previous_end:
                warnings.append(
                    {
                        "code": "overlap",
                        "overlayId": virtual["overlayId"],
                        "parentUid": virtual["uid"],
                        "fromMs": start,
                        "toMs": min(previous_end, end),
                    }
                )
        previous_end = end if previous_end is None else max(previous_end, end)
    return warnings


def _apply_structure_edits(
    nodes: list[dict], overlays: list[dict]
) -> tuple[list[dict], list[dict], list[dict]]:
    """Apply personal split/merge to the read model, referencing canonical uids only.

    Virtual nodes carry member uids and boundaries, never copied text.  Gaps and
    overlaps in the personal structure are reported as warnings instead of being
    silently normalised.
    """
    by_uid = {node["uid"]: node for node in nodes}
    children: dict[str | None, list[dict]] = defaultdict(list)
    for node in nodes:
        children[node["parentUid"]].append(node)
    for group in children.values():
        group.sort(key=lambda item: item["ordinal"])

    applied: list[dict] = []
    virtual_nodes: list[dict] = []
    warnings: list[dict] = []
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
                if boundary is None:
                    continue
                left, right = [], []
                for member in members:
                    if member.get("endMs") is not None and member["endMs"] <= boundary:
                        left.append(member)
                    else:
                        right.append(member)
                if not left or not right:
                    continue
                parent_start = parent.get("startMs")
                parent_end = parent.get("endMs")
                pair: list[dict] = []
                groups = (("a", left), ("b", right))
                for suffix, group in groups:
                    uid = f"virtual:{overlay['id']}:{suffix}"
                    start = parent_start if suffix == "a" else boundary
                    end = boundary if suffix == "a" else parent_end
                    virtual = {
                        "uid": uid,
                        "parentUid": parent["uid"],
                        "level": parent["level"],
                        "ordinal": 0 if suffix == "a" else 1,
                        "stableKey": f"{parent['stableKey']}/{suffix}",
                        "startMs": start,
                        "endMs": end,
                        "text": None,
                        "label": f"个人切分 {suffix.upper()}",
                        "charStart": None,
                        "charEnd": None,
                        "definitionRef": None,
                        "virtual": True,
                        "overlayId": overlay["id"],
                        "memberUids": [node["uid"] for node in group],
                    }
                    for member in group:
                        member["parentUid"] = uid
                    pair.append(virtual)
                    warnings.extend(_structure_warnings(virtual, group))
                virtual_nodes.extend(pair)
                applied.append(
                    {
                        "overlayId": overlay["id"],
                        "op": "split",
                        "parentUid": parent["uid"],
                        "virtualUids": [v["uid"] for v in pair],
                        "boundaryMs": boundary,
                    }
                )
            elif op.get("op") == "merge":
                member_uids = [str(uid) for uid in op.get("memberUids") or []]
                members = [by_uid[uid] for uid in member_uids if uid in by_uid]
                if len(members) < 2:
                    continue
                parent_uid = members[0]["parentUid"]
                uid = f"virtual:{overlay['id']}:merged"
                start = min(
                    (node["startMs"] for node in members if node["startMs"] is not None),
                    default=None,
                )
                end = max(
                    (node["endMs"] for node in members if node["endMs"] is not None),
                    default=None,
                )
                virtual = {
                    "uid": uid,
                    "parentUid": parent_uid,
                    "level": members[0]["level"],
                    "ordinal": min(node["ordinal"] for node in members),
                    "stableKey": f"merged/{overlay['id']}",
                    "startMs": start,
                    "endMs": end,
                    "text": None,
                    "label": f"个人合并（{len(members)} 对象）",
                    "charStart": None,
                    "charEnd": None,
                    "definitionRef": None,
                    "virtual": True,
                    "overlayId": overlay["id"],
                    "memberUids": member_uids,
                }
                for member in members:
                    member["parentUid"] = uid
                virtual_nodes.append(virtual)
                warnings.extend(_structure_warnings(virtual, members))
                applied.append(
                    {
                        "overlayId": overlay["id"],
                        "op": "merge",
                        "memberUids": member_uids,
                        "virtualUid": uid,
                        "range": {"startMs": start, "endMs": end},
                    }
                )
    return nodes + virtual_nodes, applied, warnings


def _timing_source(row: dict) -> str:
    raw = row.get("timing_source")
    if not raw:
        metadata = row.get("metadata") or {}
        raw = metadata.get("timing_source") or metadata.get("timingSource")
    if raw == "cue_interpolated":
        raw = "seed_interpolated"
    if raw in {"own", "asr", "forced_alignment", "seed_interpolated", "inherited", "unknown"}:
        return raw
    if row.get("level") in {"morpheme", "letter_cluster"}:
        return "inherited"
    if row.get("start_ms") is not None and row.get("end_ms") is not None:
        return "own"
    return "unknown"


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
        "timingSource": _timing_source(row),
        "startTokenOrdinal": row["start_token_ordinal"],
        "endTokenOrdinal": row["end_token_ordinal"],
        "charStart": row["char_start"],
        "charEnd": row["char_end"],
        "text": row["text_surface"],
        "label": row["label"],
        "speakerId": row.get("speaker_id"),
        "speakerLabel": row.get("speaker_label"),
        "speakerColorToken": row.get("speaker_color_token"),
        "overlap": bool(row.get("overlap")),
        "metadata": row.get("metadata") or {},
        "definitionRef": str(row["definition_ref"]) if row["definition_ref"] else None,
        "definition": definition,
        "virtual": False,
        "overlayId": None,
        "memberUids": [],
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
    contentVersionId: UUID | None = None
    content_version_id: UUID | None = None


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


class LayoutIn(BaseModel):
    splitPct: float = Field(default=45, ge=30, le=70)


class TimingCalibrationIn(BaseModel):
    offsetMs: int = Field(default=0, ge=-500, le=500)
    scale: float = Field(default=1, ge=0.98, le=1.02)


class ViewerStateIn(BaseModel):
    viewerId: UUID
    lens: Literal["preview", "learn", "review", "recite", "create"] = "preview"
    contentVersionId: UUID | None = None
    overlayMode: Literal["hidden", "peek", "pinned"] = "hidden"
    panel: dict[str, Any] = Field(
        default_factory=lambda: {"inspectorOpen": True, "activeTab": "object"}
    )
    viewport: dict[str, Any] = Field(default_factory=lambda: {"cx": 0, "cy": 0, "zoom": 1})
    zoomLevel: Literal["L0", "L1", "L2", "L3", "L4"] = "L0"
    expandedNodeIds: list[str] = Field(default_factory=list)
    focusNodeId: str | None = None
    selection: dict[str, Any] | None = None
    playheadMs: int = Field(default=0, ge=0, le=86_400_000)
    follow: bool = True
    layout: LayoutIn = Field(default_factory=LayoutIn)
    subtitleMode: Literal["flow", "caption", "original", "off", "app"] = "flow"
    showTranslation: bool = False
    captionPlacement: Literal["overlay", "below"] = "overlay"
    timingCalibration: TimingCalibrationIn = Field(default_factory=TimingCalibrationIn)
    mediaSource: Literal["video", "audio"] = "video"


# ---------------------------------------------------------------------------
# endpoints
# ---------------------------------------------------------------------------
@router.get("/materials")
def list_materials(conn: Connection = Depends(get_conn)) -> list[dict]:
    rows = _rows(
        conn,
        """
        SELECT ci.id, ci.metadata, s.id AS segment_id, s.title, s.summary,
               s.start_seconds, s.end_seconds,
               v.title AS video_title, v.duration_seconds AS video_duration
        FROM core.content_items ci
        JOIN public.segments s ON s.id::text = ci.source_id
        JOIN public.video_sources v ON v.id = s.video_source_id
        WHERE ci.module = 'listening' AND ci.kind = 'segment'
        ORDER BY coalesce((ci.metadata->>'is_default')::boolean, false) DESC, s.idx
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
                "media": _material_media(row["metadata"]),
                **_material_flags(row["metadata"]),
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
) -> tuple[list[dict], list[dict], list[dict], list[dict], list[dict]]:
    rows = _rows(
        conn,
        """
        SELECT segment_uid, parent_uid, level, ordinal, stable_key, start_ms, end_ms,
               start_token_ordinal, end_token_ordinal, timing_source,
               char_start, char_end, text_surface, label, definition_ref,
               speaker_id, speaker_label, speaker_color_token, overlap, metadata
        FROM core.structure_segments
        WHERE content_version_id = :vid
        ORDER BY path
        """,
        {"vid": version["id"]},
    )
    definitions = _definitions(conn, {row["definition_ref"] for row in rows if row["definition_ref"]})
    nodes = [
        node
        for node in (_node_payload(row, definitions) for row in rows)
        if node["level"] in STRUCTURAL_LEVELS
    ]
    overlays = _overlays(conn, material_id, viewer, version["id"])
    nodes, applied, warnings = _apply_structure_edits(nodes, overlays)
    annotations = _annotations(conn, material_id, viewer, version["id"])
    _decorate_counts(nodes, annotations)
    return nodes, overlays, annotations, applied, warnings


def _transcript_rows(conn: Connection, version_id: UUID) -> list[dict]:
    return _rows(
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
               w.char_end, w.ordinal, w.parent_uid, w.timing_source, w.metadata AS word_metadata,
               s.segment_uid AS sentence_uid,
               s.ordinal AS sentence_ordinal, s.start_ms AS sentence_start,
               s.end_ms AS sentence_end, s.text_surface AS sentence_text,
               s.metadata AS sentence_metadata,
               s.speaker_id, s.speaker_label, s.speaker_color_token, s.overlap,
               s.char_start AS sentence_char_start, s.char_end AS sentence_char_end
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


def _transcript(
    conn: Connection,
    version_id: UUID,
    from_ms: int | None = None,
    to_ms: int | None = None,
    include_sentence_tokens: bool = True,
    version_payload: dict | None = None,
) -> dict:
    rows = _transcript_rows(conn, version_id)
    if version_payload is None:
        payload_row = _one(
            conn,
            "SELECT payload FROM core.content_versions WHERE id = :vid",
            {"vid": version_id},
        )
        version_payload = (payload_row or {}).get("payload") or {}
    translations = version_payload.get("translations") or {}
    tokens: list[dict] = []
    sentences: dict[str, dict] = {}
    for row in rows:
        start = row["start_ms"]
        end = row["end_ms"]
        if from_ms is not None and end is not None and end < from_ms:
            continue
        if to_ms is not None and start is not None and start > to_ms:
            continue
        timing_source = _timing_source(
            {
                "level": "word",
                "start_ms": start,
                "end_ms": end,
                "timing_source": row["timing_source"],
                "metadata": row["word_metadata"] or {},
            }
        )
        interpolated = timing_source == "seed_interpolated"
        token = {
            "uid": str(row["segment_uid"]),
            "sentenceUid": str(row["sentence_uid"]),
            "sentence_uid": str(row["sentence_uid"]),
            "parentUid": str(row["parent_uid"]) if row["parent_uid"] else None,
            "text": row["text_surface"],
            "startMs": start,
            "endMs": end,
            "start_ms": start,
            "end_ms": end,
            "timingSource": timing_source,
            "interpolated": interpolated,
            "charStart": row["char_start"],
            "charEnd": row["char_end"],
            "char_start": row["char_start"],
            "char_end": row["char_end"],
            "ordinal": row["ordinal"],
        }
        tokens.append(token)
        sentence = sentences.get(token["sentenceUid"])
        if sentence is None:
            sentence_start = row["sentence_start"]
            sentence_end = row["sentence_end"]
            metadata = row["sentence_metadata"] or {}
            translation = metadata.get("translation_zh") or translations.get(
                token["sentenceUid"]
            )
            sentence = {
                "uid": token["sentenceUid"],
                "ordinal": row["sentence_ordinal"],
                "speakerId": row["speaker_id"],
                "speaker_id": row["speaker_id"],
                "speaker_label": row["speaker_label"],
                "speakerLabel": row["speaker_label"],
                "color_token": row["speaker_color_token"],
                "colorToken": row["speaker_color_token"],
                "overlap": bool(row["overlap"]),
                "start_ms": sentence_start,
                "end_ms": sentence_end,
                "startMs": sentence_start,
                "endMs": sentence_end,
                "char_start": row["sentence_char_start"],
                "char_end": row["sentence_char_end"],
                "text": row["sentence_text"],
                "translationZh": translation if isinstance(translation, str) else None,
                "tokens": [],
            }
            sentences[token["sentenceUid"]] = sentence
        if include_sentence_tokens:
            sentence["tokens"].append(token)
    return {"tokens": tokens, "sentences": list(sentences.values())}


def _speakers(version: dict) -> list[dict]:
    payload = version.get("payload") or {}
    speakers = payload.get("speakers") or []
    return [
        {
            "id": speaker.get("id"),
            "name": speaker.get("label") or speaker.get("name"),
            "label": speaker.get("role") or speaker.get("label"),
            "role": speaker.get("role"),
            "color_token": speaker.get("color_token"),
            "colorToken": speaker.get("color_token"),
            "ordinal": speaker.get("ordinal"),
        }
        for speaker in speakers
    ]


def _summary_body(item: dict) -> str:
    body = item.get("body")
    if isinstance(body, str) and body.strip():
        return body.strip()
    parts: list[str] = []
    topic = item.get("topic")
    who = item.get("who")
    if isinstance(who, str) and who.strip():
        parts.append(f"谁：{who.strip()}")
    if isinstance(topic, str) and topic.strip():
        parts.append(f"主题：{topic.strip()}")
    points = item.get("key_points")
    if isinstance(points, list):
        parts.extend(f"· {str(point).strip()}" for point in points if str(point).strip())
    why = item.get("why")
    if isinstance(why, str) and why.strip():
        parts.append(f"为什么值得学：{why.strip()}")
    return "\n".join(parts)


def _summaries(version: dict, nodes: list[dict]) -> list[dict]:
    payload = version.get("payload") or {}
    by_uid = {node["uid"]: node for node in nodes}
    material = next((node for node in nodes if node["level"] == "material"), None)
    result: list[dict] = []
    seen: set[str] = set()
    items = payload.get("summaries")
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            scope = item.get("scope")
            scope_uid = str(item.get("scopeUid") or item.get("scope_uid") or "")
            node = by_uid.get(scope_uid)
            if scope not in SUMMARY_SCOPES or node is None or node["level"] != scope:
                continue
            if not scope_uid or scope_uid in seen:
                continue
            body = _summary_body(item)
            if not body:
                continue
            seen.add(scope_uid)
            result.append(
                {
                    "scope": scope,
                    "scopeUid": scope_uid,
                    "contentVersionId": str(version["id"]),
                    "title": item.get("title"),
                    "body": body,
                    "source": item.get("source")
                    if item.get("source") in {"seed", "human", "ai"}
                    else "seed",
                    "derived": True,
                }
            )
    legacy = payload.get("summary")
    if not result and material and isinstance(legacy, dict):
        body = _summary_body(legacy)
        if body:
            result.append(
                {
                    "scope": "material",
                    "scopeUid": material["uid"],
                    "contentVersionId": str(version["id"]),
                    "title": legacy.get("topic") or "素材摘要",
                    "body": body,
                    "source": "seed",
                    "derived": True,
                }
            )
    return result


@router.get("/materials/{material_id}/transcript")
def get_transcript(
    material_id: UUID,
    request: Request,
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    content_version: UUID | None = Query(default=None, alias="content_version"),
    selection_token: int | None = Query(default=None, alias="selection_token"),
    from_ms: int | None = Query(default=None, ge=0, alias="from_ms"),
    to_ms: int | None = Query(default=None, ge=0, alias="to_ms"),
    include_sentence_tokens: bool = Query(default=True, alias="includeSentenceTokens"),
    conn: Connection = Depends(get_conn),
) -> dict:
    version, stale = _version(conn, material_id, version_id, content_version)
    transcript = _transcript(
        conn,
        version["id"],
        from_ms,
        to_ms,
        include_sentence_tokens,
        version_payload=version.get("payload") or {},
    )
    return {
        **_response_meta(version, stale, selection_token),
        **transcript,
        "speakers": _speakers(version),
        "from_ms": from_ms,
        "to_ms": to_ms,
    }


@router.get("/materials/{material_id}/display-cues")
def get_display_cues(
    material_id: UUID,
    request: Request,
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    content_version: UUID | None = Query(default=None, alias="content_version"),
    selection_token: int | None = Query(default=None, alias="selection_token"),
    conn: Connection = Depends(get_conn),
) -> dict:
    """Minimal read-only display cues: one cue per sentence, at most two lines.

    Cues are derived from existing sentence/token character ranges.  No table,
    no edits and no persistence: the endpoint exists so the stage and flow can
    share the same stable line breaks.
    """
    version, stale = _version(conn, material_id, version_id, content_version)
    transcript = _transcript(
        conn,
        version["id"],
        include_sentence_tokens=True,
        version_payload=version.get("payload") or {},
    )
    cues: list[dict] = []
    for sentence in transcript["sentences"]:
        text = sentence.get("text") or ""
        if not text.strip():
            continue
        tokens = sentence.get("tokens") or []
        start = sentence.get("startMs")
        end = sentence.get("endMs")
        if start is None and tokens:
            start = min((token["startMs"] for token in tokens if token["startMs"] is not None), default=None)
        if end is None and tokens:
            end = max((token["endMs"] for token in tokens if token["endMs"] is not None), default=None)
        if start is None or end is None:
            continue
        if len(text) <= 48:
            lines = [text]
            char_ranges = [{"start": 0, "end": len(text)}]
        else:
            candidates = sorted(
                {
                    int(token["charStart"])
                    for token in tokens
                    if token.get("charStart") is not None and 8 <= int(token["charStart"]) < len(text) - 8
                }
            )
            half = len(text) / 2
            split = min(candidates, key=lambda value: abs(value - half)) if candidates else int(half)
            split = max(1, min(len(text) - 1, split))
            left = text[:split]
            right = text[split:]
            left_trimmed = left.rstrip()
            right_trimmed = right.lstrip()
            if not left_trimmed or not right_trimmed:
                lines = [text]
                char_ranges = [{"start": 0, "end": len(text)}]
            else:
                lines = [left_trimmed, right_trimmed]
                right_start = split + (len(right) - len(right_trimmed))
                char_ranges = [
                    {"start": 0, "end": len(left_trimmed)},
                    {"start": right_start, "end": right_start + len(right_trimmed)},
                ]
        cues.append(
            {
                "cueId": f"{sentence['uid']}:{start}",
                "sentenceUid": sentence["uid"],
                "startMs": start,
                "endMs": end,
                "lines": lines,
                "charRanges": char_ranges,
            }
        )
    return {
        **_response_meta(version, stale, selection_token),
        "cues": cues,
    }


@router.get("/materials/{material_id}/l4")
def get_l4(
    material_id: UUID,
    request: Request,
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    content_version: UUID | None = Query(default=None, alias="content_version"),
    selection_token: int | None = Query(default=None, alias="selection_token"),
    word_uid: str | None = Query(default=None, alias="word_uid"),
    range_start: int | None = Query(default=None, ge=0, alias="range_start"),
    range_end: int | None = Query(default=None, ge=0, alias="range_end"),
    axis: str = Query(default="both"),
    conn: Connection = Depends(get_conn),
) -> dict:
    if axis not in {"morpheme", "letter_cluster", "both"}:
        raise HTTPException(status_code=400, detail="axis must be morpheme, letter_cluster or both")
    version, stale = _version(conn, material_id, version_id, content_version)
    levels = ["morpheme", "letter_cluster"] if axis == "both" else [axis]
    placeholders = ", ".join(f":l{index}" for index in range(len(levels)))
    params: dict[str, Any] = {"vid": version["id"]}
    params.update({f"l{index}": level for index, level in enumerate(levels)})
    where = [f"child.level IN ({placeholders})", "child.content_version_id = :vid"]
    if word_uid:
        where.append("child.parent_uid = :word_uid")
        params["word_uid"] = word_uid
    if range_start is not None:
        where.append("COALESCE(child.end_ms, child.start_ms, 0) >= :range_start")
        params["range_start"] = range_start
    if range_end is not None:
        where.append("COALESCE(child.start_ms, child.end_ms, 0) <= :range_end")
        params["range_end"] = range_end
    rows = _rows(
        conn,
        f"""
        SELECT child.segment_uid, child.parent_uid, child.level, child.ordinal,
               child.start_ms, child.end_ms, child.char_start, child.char_end,
               child.text_surface, child.definition_ref, child.metadata,
               word.text_surface AS word_text
        FROM core.structure_segments child
        JOIN core.structure_segments word
          ON word.content_version_id = child.content_version_id
         AND word.segment_uid = child.parent_uid
         AND word.level = 'word'
        WHERE {" AND ".join(where)}
        ORDER BY word.path, child.ordinal
        """,
        params,
    )
    definitions = _definitions(
        conn, {row["definition_ref"] for row in rows if row["definition_ref"]}
    )
    occurrences = []
    for row in rows:
        definition = definitions.get(str(row["definition_ref"])) if row["definition_ref"] else None
        metadata = row["metadata"] or {}
        occurrences.append(
            {
                "uid": str(row["segment_uid"]),
                "wordUid": str(row["parent_uid"]),
                "word_uid": str(row["parent_uid"]),
                "wordText": row["word_text"],
                "axis": metadata.get("axis") or row["level"],
                "part": metadata.get("part") or row["text_surface"],
                "surface": row["text_surface"],
                "ordinal": row["ordinal"],
                "startMs": row["start_ms"],
                "endMs": row["end_ms"],
                "timingSource": "inherited",
                "charStart": row["char_start"],
                "charEnd": row["char_end"],
                "definitionRef": str(row["definition_ref"]) if row["definition_ref"] else None,
                "knowledgeEntryVersionId": str(row["definition_ref"]) if row["definition_ref"] else None,
                "pinned": True,
                "definition": definition,
            }
        )
    return {
        **_response_meta(version, stale, selection_token),
        "occurrences": occurrences,
        "axis": axis,
        "wordUid": word_uid,
    }


@router.get("/materials/{material_id}/viewer-state")
def get_viewer_state(
    material_id: UUID,
    viewer_id: UUID = Query(alias="viewerId"),
    lens: Literal["preview", "learn", "review", "recite", "create"] = Query(default="preview"),
    conn: Connection = Depends(get_conn),
) -> dict:
    row = _one(
        conn,
        """
        SELECT overlay_mode, panel, viewport_by_lens, zoom_level, expanded_node_ids,
               focus_node_id, selection, playhead_ms, follow, layout, subtitle_mode,
               show_translation, caption_placement, timing_calibration, media_source,
               updated_at
        FROM core.viewer_states
        WHERE owner_key = :owner AND material_content_item_uuid = :mid AND active_lens = :lens
        """,
        {"owner": str(viewer_id), "mid": material_id, "lens": lens},
    )
    current = _current_version(conn, material_id)
    if row is None:
        return {
            **_response_meta(current, False),
            "state": {
                "overlayMode": "hidden",
                "panel": {"inspectorOpen": True, "activeTab": "object"},
                "viewport": {"cx": 0, "cy": 0, "zoom": 1},
                "zoomLevel": "L0",
                "expandedNodeIds": [],
                "focusNodeId": None,
                "selection": None,
                "playheadMs": 0,
                "follow": True,
                "layout": {"splitPct": 45},
                "subtitleMode": "flow",
                "showTranslation": False,
                "captionPlacement": "overlay",
                "timingCalibration": {"offsetMs": 0, "scale": 1},
                "mediaSource": "video",
            },
            "saved": False,
            "updatedAt": None,
        }
    selection = row["selection"] or {}
    state_version = selection.get("contentVersionId") if isinstance(selection, dict) else None
    stale = bool(state_version) and state_version != str(current["id"])
    viewports = row["viewport_by_lens"] or {}
    return {
        **_response_meta(current, stale),
        "state": {
            "overlayMode": row["overlay_mode"],
            "panel": row["panel"] or {"inspectorOpen": True, "activeTab": "object"},
            "viewport": viewports.get(lens, {"cx": 0, "cy": 0, "zoom": 1}),
            "zoomLevel": row["zoom_level"],
            "expandedNodeIds": row["expanded_node_ids"] or [],
            "focusNodeId": row["focus_node_id"],
            "selection": row["selection"],
            "playheadMs": row["playhead_ms"],
            "follow": row["follow"],
            "layout": row["layout"] or {"splitPct": 45},
            "subtitleMode": _subtitle_surface(row["subtitle_mode"]),
            "showTranslation": row["show_translation"],
            "captionPlacement": row["caption_placement"],
            "timingCalibration": row["timing_calibration"]
            or {"offsetMs": 0, "scale": 1},
            "mediaSource": row["media_source"],
        },
        "saved": True,
        "updatedAt": row["updated_at"].isoformat(),
    }


@router.put("/materials/{material_id}/viewer-state")
def put_viewer_state(
    material_id: UUID,
    payload: ViewerStateIn,
    conn: Connection = Depends(get_conn),
) -> dict:
    material = _material(conn, material_id)
    version, _stale = _version(conn, material_id, None, None)
    media = _material_media(material["metadata"], version["payload"])
    surface = _subtitle_surface(payload.subtitleMode)
    if surface == "original" and not media["captionsBurnedIn"]:
        raise HTTPException(status_code=422, detail="original_subtitles_unavailable")
    if payload.mediaSource == "audio" and not media["audio"]:
        raise HTTPException(status_code=422, detail="audio_unavailable")
    existing = _one(
        conn,
        """
        SELECT viewport_by_lens FROM core.viewer_states
        WHERE owner_key = :owner AND material_content_item_uuid = :mid AND active_lens = :lens
        """,
        {"owner": str(payload.viewerId), "mid": material_id, "lens": payload.lens},
    )
    viewports = dict((existing or {}).get("viewport_by_lens") or {})
    viewports[payload.lens] = payload.viewport
    conn.execute(
        text(
            """
            INSERT INTO core.viewer_states
                (owner_key, material_content_item_uuid, active_lens, viewport_by_lens,
                 selection, playhead_ms, overlay_mode, panel, zoom_level,
                 expanded_node_ids, focus_node_id, follow, layout, subtitle_mode,
                 show_translation, caption_placement, timing_calibration, media_source,
                 updated_at)
            VALUES (:owner, :mid, :lens, CAST(:viewports AS jsonb), CAST(:selection AS jsonb),
                    :playhead, :overlay_mode, CAST(:panel AS jsonb), :zoom_level,
                    CAST(:expanded AS jsonb), :focus, :follow, CAST(:layout AS jsonb),
                    :subtitle_mode, :show_translation, :caption_placement,
                    CAST(:calibration AS jsonb), :media_source, now())
            ON CONFLICT (owner_key, material_content_item_uuid, active_lens) DO UPDATE SET
                viewport_by_lens = EXCLUDED.viewport_by_lens,
                selection = EXCLUDED.selection,
                playhead_ms = EXCLUDED.playhead_ms,
                overlay_mode = EXCLUDED.overlay_mode,
                panel = EXCLUDED.panel,
                zoom_level = EXCLUDED.zoom_level,
                expanded_node_ids = EXCLUDED.expanded_node_ids,
                focus_node_id = EXCLUDED.focus_node_id,
                follow = EXCLUDED.follow,
                layout = EXCLUDED.layout,
                subtitle_mode = EXCLUDED.subtitle_mode,
                show_translation = EXCLUDED.show_translation,
                caption_placement = EXCLUDED.caption_placement,
                timing_calibration = EXCLUDED.timing_calibration,
                media_source = EXCLUDED.media_source,
                updated_at = now()
            """
        ),
        {
            "owner": str(payload.viewerId),
            "mid": material_id,
            "lens": payload.lens,
            "viewports": json.dumps(viewports),
            "selection": json.dumps(payload.selection) if payload.selection is not None else None,
            "playhead": payload.playheadMs,
            "overlay_mode": payload.overlayMode,
            "panel": json.dumps(payload.panel),
            "zoom_level": payload.zoomLevel,
            "expanded": json.dumps(payload.expandedNodeIds),
            "focus": payload.focusNodeId,
            "follow": payload.follow,
            "layout": json.dumps(payload.layout.model_dump()),
            "subtitle_mode": surface,
            "show_translation": payload.showTranslation,
            "caption_placement": payload.captionPlacement,
            "calibration": json.dumps(payload.timingCalibration.model_dump()),
            "media_source": payload.mediaSource,
        },
    )
    conn.commit()
    current = _current_version(conn, material_id)
    selection = payload.selection or {}
    state_version = selection.get("contentVersionId") if isinstance(selection, dict) else None
    stale = bool(state_version) and state_version != str(current["id"])
    return {
        **_response_meta(current, stale),
        "state": {
            "overlayMode": payload.overlayMode,
            "panel": payload.panel,
            "viewport": payload.viewport,
            "zoomLevel": payload.zoomLevel,
            "expandedNodeIds": payload.expandedNodeIds,
            "focusNodeId": payload.focusNodeId,
            "selection": payload.selection,
            "playheadMs": payload.playheadMs,
            "follow": payload.follow,
            "layout": payload.layout.model_dump(),
            "subtitleMode": surface,
            "showTranslation": payload.showTranslation,
            "captionPlacement": payload.captionPlacement,
            "timingCalibration": payload.timingCalibration.model_dump(),
            "mediaSource": payload.mediaSource,
        },
        "saved": True,
        "updatedAt": datetime.now(UTC).isoformat(),
    }


@router.get("/materials/{material_id}/tree")
@router.get("/materials/{material_id}/outline")
def get_tree(
    material_id: UUID,
    request: Request,
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    content_version: UUID | None = Query(default=None, alias="content_version"),
    selection_token: int | None = Query(default=None, alias="selection_token"),
    depth: int | None = Query(default=None, ge=0, le=6),
    include_transcript: bool = Query(default=False, alias="includeTranscript"),
    conn: Connection = Depends(get_conn),
) -> dict:
    viewer = _viewer(request, viewer_id)
    material = _material(conn, material_id)
    version, stale = _version(conn, material_id, version_id, content_version)
    current = _current_version(conn, material_id)
    nodes, overlays, annotations, applied, warnings = _load_nodes(conn, material_id, version, viewer)
    total_count = len(nodes)
    visible = nodes
    if depth is not None:
        visible = [node for node in nodes if LEVEL_DEPTH.get(node["level"], 9) <= depth]
    level_counts: dict[str, int] = defaultdict(int)
    for node in nodes:
        level_counts[node["level"]] += 1
    payload = version["payload"] or {}

    result = {
        **_response_meta(version, stale, selection_token),
        "versionId": str(version["id"]),
        "material": {
            "id": str(material["id"]),
            "segmentId": str(material["segment_id"]),
            "title": material["title"],
            "summary": material["summary"],
            "durationMs": int(float(material["end_seconds"]) * 1000),
            "media": _material_media(material["metadata"], payload),
            **_material_flags(material["metadata"]),
        },
        "version": {
            "id": str(version["id"]),
            "versionNo": version["version_no"],
            "status": version["status"],
            "publishedAt": version["published_at"].isoformat() if version["published_at"] else None,
            "demoStructure": bool(payload.get("demo_structure")),
            "payload": payload,
        },
        "currentVersionId": str(current["id"]),
        "currentVersionNo": current["version_no"],
        "isHistorical": version["id"] != current["id"],
        "summaries": _summaries(version, nodes),
        "questions": payload.get("questions") or [],
        "speakers": _speakers(version),
        "demo": bool(payload.get("demo_structure") or payload.get("demo_material")),
        "nodes": visible,
        "annotations": annotations,
        "overlays": overlays,
        "appliedEdits": applied,
        "warnings": warnings,
        "totalCount": total_count,
        "loadedCount": len(visible),
        "levelCounts": dict(level_counts),
        "depth": depth,
    }
    if include_transcript:
        result["transcript"] = _transcript(
            conn, version["id"], version_payload=payload
        )
    return result


@router.get("/materials/{material_id}/children")
def get_children(
    material_id: UUID,
    request: Request,
    parent_uid: str = Query(alias="parentUid"),
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    content_version: UUID | None = Query(default=None, alias="content_version"),
    selection_token: int | None = Query(default=None, alias="selection_token"),
    conn: Connection = Depends(get_conn),
) -> dict:
    viewer = _viewer(request, viewer_id)
    _material(conn, material_id)
    version, stale = _version(conn, material_id, version_id, content_version)
    nodes, overlays, annotations, applied, warnings = _load_nodes(conn, material_id, version, viewer)
    if not any(node["uid"] == parent_uid for node in nodes):
        raise HTTPException(status_code=404, detail="parent object not found in version")
    children = sorted(
        (node for node in nodes if node.get("parentUid") == parent_uid),
        key=lambda node: node["ordinal"],
    )
    return {
        **_response_meta(version, stale, selection_token),
        "parentUid": parent_uid,
        "nodes": children,
        "annotations": annotations,
        "overlays": overlays,
        "appliedEdits": applied,
        "warnings": warnings,
    }


@router.get("/materials/{material_id}/nodes")
def get_nodes_by_level(
    material_id: UUID,
    request: Request,
    level: str = Query(),
    parent_uid: str | None = Query(default=None, alias="parentUid"),
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    content_version: UUID | None = Query(default=None, alias="content_version"),
    selection_token: int | None = Query(default=None, alias="selection_token"),
    conn: Connection = Depends(get_conn),
) -> dict:
    if level not in LEVELS:
        raise HTTPException(status_code=400, detail="unknown level")
    viewer = _viewer(request, viewer_id)
    _material(conn, material_id)
    version, stale = _version(conn, material_id, version_id, content_version)
    nodes, overlays, annotations, applied, warnings = _load_nodes(conn, material_id, version, viewer)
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
        **_response_meta(version, stale, selection_token),
        "level": level,
        "parentUid": parent_uid,
        "nodes": selected,
        "annotations": annotations,
        "overlays": overlays,
        "appliedEdits": applied,
        "warnings": warnings,
    }


@router.get("/materials/{material_id}/node")
def get_node(
    material_id: UUID,
    request: Request,
    uid: str = Query(),
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    version_id: UUID | None = Query(default=None, alias="versionId"),
    content_version: UUID | None = Query(default=None, alias="content_version"),
    selection_token: int | None = Query(default=None, alias="selection_token"),
    conn: Connection = Depends(get_conn),
) -> dict:
    viewer = _viewer(request, viewer_id)
    _material(conn, material_id)
    version, stale = _version(conn, material_id, version_id, content_version)
    nodes, overlays, annotations, applied, warnings = _load_nodes(conn, material_id, version, viewer)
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
        **_response_meta(version, stale, selection_token),
        "node": node,
        "path": list(reversed(path)),
        "annotations": annotations,
        "overlays": overlays,
        "appliedEdits": applied,
        "warnings": warnings,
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
    version, _stale = _version(conn, material_id, version_id)
    return _annotations(conn, material_id, str(viewer_id), version["id"])


@router.get("/materials/{material_id}/annotations")
def list_material_annotations(
    material_id: UUID,
    request: Request,
    viewer_id: UUID | None = Query(default=None, alias="viewerId"),
    content_version: UUID | None = Query(default=None, alias="content_version"),
    selection_token: int | None = Query(default=None, alias="selection_token"),
    conn: Connection = Depends(get_conn),
) -> dict:
    viewer = _viewer(request, viewer_id)
    version, stale = _version(conn, material_id, None, content_version)
    return {
        **_response_meta(version, stale, selection_token),
        "annotations": _annotations(conn, material_id, viewer, version["id"]),
    }


@router.post("/materials/{material_id}/annotations", status_code=201)
def create_material_annotation(
    material_id: UUID,
    payload: AnnotationIn,
    conn: Connection = Depends(get_conn),
) -> dict:
    if payload.materialId != material_id:
        raise HTTPException(status_code=400, detail="materialId must match path")
    return create_annotation(payload, conn)


@router.post("/annotations", status_code=201)
def create_annotation(payload: AnnotationIn, conn: Connection = Depends(get_conn)) -> dict:
    expected_version = payload.contentVersionId or payload.content_version_id
    if expected_version is None:
        raise HTTPException(
            status_code=422,
            detail={"error": {"code": "missing_content_version", "message": "content_version_id is required"}},
        )
    version = _one(
        conn,
        """
        SELECT id, version_no FROM core.content_versions
        WHERE id = :vid AND content_item_uuid = :mid AND kind = 'structure'
        """,
        {"vid": expected_version, "mid": payload.materialId},
    )
    if version is None:
        raise HTTPException(
            status_code=409,
            detail={"error": {"code": "content_version_conflict", "message": "content version not found"}},
        )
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
        {"vid": version["id"], "uid": target.segmentUid},
    )
    if parent is None:
        raise HTTPException(
            status_code=410,
            detail={"error": {"code": "missing", "message": "target object missing in content version"}},
        )
    annotation_id = uuid4()
    conn.execute(
        text(
            """
            INSERT INTO core.annotations
                (id, owner_key, material_content_item_uuid, kind, body, payload, content_version_id)
            VALUES (:id, :owner, :mid, :kind, :body, CAST(:payload AS jsonb), :vid)
            """
        ),
        {
            "id": annotation_id,
            "owner": str(payload.viewerId),
            "mid": payload.materialId,
            "kind": payload.kind,
            "body": payload.body,
            "payload": json.dumps(payload.payload),
            "vid": version["id"],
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
            "vid": version["id"],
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
    annotation = {
        "id": str(annotation_id),
        "kind": payload.kind,
        "body": payload.body,
        "contentVersionId": str(version["id"]),
        "content_version_id": str(version["id"]),
        "basedOnOldVersion": version["id"] != current["id"],
    }
    return {
        **_response_meta(version, version["id"] != current["id"]),
        "annotation": annotation,
        "id": str(annotation_id),
        "kind": payload.kind,
        "body": payload.body,
        "contentVersionId": str(version["id"]),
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
                (id, owner_key, material_content_item_uuid, kind, payload, content_version_id)
            VALUES (:id, :owner, :mid, 'split', CAST(:payload AS jsonb), :vid)
            """
        ),
        {
            "id": annotation_id,
            "owner": str(payload.viewerId),
            "mid": payload.materialId,
            "payload": json.dumps({"overlayId": str(overlay_id)}),
            "vid": current["id"],
        },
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
    version, _stale = _version(conn, material_id, version_id)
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
                     flags, metadata, speaker_id, speaker_label, speaker_color_token, overlap)
                SELECT :id, segment_uid, :new_vid, material_content_item_uuid,
                       NULL, parent_uid, level, ordinal, stable_key, path,
                       start_ms, end_ms, start_token_ordinal, end_token_ordinal,
                       char_start, char_end, text_surface, text_normalized, label, language,
                       anchor_status, primary_token_id, knowledge_entry_id, definition_ref,
                       source, model_version, confidence, review_status, derived_from_id,
                       flags, metadata, speaker_id, speaker_label, speaker_color_token, overlap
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
    conn.execute(
        text(
            """
            INSERT INTO core.published_pointers
                (content_item_uuid, kind, language, content_version_id, published_at)
            VALUES (:mid, 'structure', 'en', :vid, now())
            ON CONFLICT (content_item_uuid, kind, language) DO UPDATE SET
                content_version_id = EXCLUDED.content_version_id,
                published_at = EXCLUDED.published_at
            """
        ),
        {"mid": material_id, "vid": new_id},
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
