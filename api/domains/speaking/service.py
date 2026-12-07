"""Speaking domain SQL and application service.

All writes are anonymous-first: a signed-in user owns the attempt through
``user_id``; otherwise the client-supplied ``anonymous_id`` is the owner key.
The service never stores raw audio unless the caller explicitly chose
``retention=saved`` and uploaded the bytes separately.
"""

from __future__ import annotations

import json
import os
import uuid
import wave
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ...auth import AuthContext
from ...platform.content_registry import content_item_uuid
from ...platform.events import record_ingest
from ...research import service as research_service
from ..common import media_url
from . import features as featurelib
from . import scoring
from .schemas import (
    AttemptActionIn,
    AttemptHistoryOut,
    AudioUploadOut,
    PracticeOut,
    SpeakingAttemptIn,
    SpeakingEventBatchIn,
    SpeakingEventBatchOut,
    SpeakingPromptOut,
)

ROOT = Path(__file__).resolve().parents[3]
WEB_MEDIA_ROOT = ROOT / "web" / "public" / "media"
DEFAULT_AUDIO_ROOT = ROOT / "data" / "speaking_audio"
MAX_AUDIO_BYTES = 10 * 1024 * 1024
AUDIO_TYPES = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/webm": "webm",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
}
FEEDBACK_CADENCE = 4


def list_prompts(conn: Connection, limit: int = 20) -> list[SpeakingPromptOut]:
    rows = conn.execute(
        text(
            """
            SELECT u.id, u.segment_id, m.source_title, u.text, u.spoken_text,
                   u.start_ms, u.end_ms, s.speaker, u.is_verified
            FROM core.alignment_units u
            JOIN core.sentences s ON s.id = u.utterance_id
            JOIN core.materials m ON m.id = u.segment_id
            WHERE u.level = 'sentence'
              AND u.alignment_version_id = (
                  SELECT av.id FROM core.alignment_versions av
                  WHERE av.segment_id = u.segment_id
                  ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
            ORDER BY u.segment_id, u.ordinal
            LIMIT :limit
            """
        ),
        {"limit": limit},
    )
    return [
        SpeakingPromptOut(
            id=row.id,
            segment_id=row.segment_id,
            source_title=row.source_title,
            text=row.text,
            spoken_text=row.spoken_text,
            start_seconds=row.start_ms / 1000,
            end_seconds=row.end_ms / 1000,
            duration_seconds=(row.end_ms - row.start_ms) / 1000,
            speaker=row.speaker,
            level="sentence",
            is_verified=bool(row.is_verified),
        )
        for row in rows
    ]


def _unit_row(
    conn: Connection,
    segment_id: UUID,
    level: str,
    target_unit_id: UUID | None,
) -> Any:
    if target_unit_id is not None:
        row = conn.execute(
            text(
                """
                SELECT a.id, a.segment_id, a.level, a.text, a.spoken_text,
                       a.start_ms, a.end_ms, a.is_verified, a.confidence,
                       m.source_title
                FROM core.alignment_units a
                JOIN core.materials m ON m.id = a.segment_id
                WHERE a.segment_id = :sid AND a.id = :unit_id
                """
            ),
            {"sid": segment_id, "unit_id": target_unit_id},
        ).first()
    else:
        row = conn.execute(
            text(
                """
                SELECT a.id, a.segment_id, a.level, a.text, a.spoken_text,
                       a.start_ms, a.end_ms, a.is_verified, a.confidence,
                       m.source_title
                FROM core.alignment_units a
                JOIN core.materials m ON m.id = a.segment_id
                WHERE a.segment_id = :sid AND a.level = :level
                  AND a.alignment_version_id = (
                      SELECT av.id FROM core.alignment_versions av
                      WHERE av.segment_id = a.segment_id
                      ORDER BY av.created_at DESC, av.version DESC LIMIT 1)
                ORDER BY a.is_verified DESC, a.confidence DESC NULLS LAST, a.ordinal
                LIMIT 1
                """
            ),
            {"sid": segment_id, "level": level},
        ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="practice target not found")
    return row


def _audio_row(conn: Connection, segment_id: UUID) -> Any:
    row = conn.execute(
        text(
            """
            SELECT object_key, uri
            FROM core.media_assets
            WHERE segment_id = :sid AND asset_type = 'audio'
            ORDER BY bytes DESC NULLS LAST
            LIMIT 1
            """
        ),
        {"sid": segment_id},
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="segment has no audio asset")
    return row


def _media_path(audio_url: str) -> Path | None:
    if not audio_url.startswith("/media/"):
        return None
    relative = audio_url[len("/media/") :]
    candidate = (WEB_MEDIA_ROOT / relative).resolve()
    try:
        candidate.relative_to(WEB_MEDIA_ROOT.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _practice_words(conn: Connection, unit_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        text(
            """
            SELECT wo.surface, wo.start_seconds, wo.end_seconds
            FROM core.alignment_unit_words auw
            JOIN word_occurrences wo ON wo.id = auw.word_occurrence_id
            WHERE auw.unit_id = :uid
            ORDER BY auw.ordinal
            """
        ),
        {"uid": unit_id},
    )
    return [
        {
            "text": row.surface,
            "start_ms": int(round(float(row.start_seconds) * 1000)),
            "end_ms": int(round(float(row.end_seconds) * 1000)),
        }
        for row in rows
    ]


def _ensure_target(
    conn: Connection,
    unit: Any,
    audio_url: str,
) -> Any:
    row = conn.execute(
        text(
            """
            INSERT INTO speaking.segments
                (segment_id, target_unit_id, level, text, spoken_text,
                 start_ms, end_ms, audio_url, is_verified)
            VALUES
                (:segment_id, :unit_id, :level, :text, :spoken_text,
                 :start_ms, :end_ms, :audio_url, :is_verified)
            ON CONFLICT (target_unit_id) DO UPDATE SET
                segment_id = EXCLUDED.segment_id,
                level = EXCLUDED.level,
                text = EXCLUDED.text,
                spoken_text = EXCLUDED.spoken_text,
                audio_url = EXCLUDED.audio_url,
                is_verified = EXCLUDED.is_verified,
                reference_features = CASE
                    WHEN speaking.segments.audio_url IS DISTINCT FROM EXCLUDED.audio_url
                      OR speaking.segments.start_ms IS DISTINCT FROM EXCLUDED.start_ms
                      OR speaking.segments.end_ms IS DISTINCT FROM EXCLUDED.end_ms
                    THEN '{}'::jsonb
                    ELSE speaking.segments.reference_features
                END,
                start_ms = EXCLUDED.start_ms,
                end_ms = EXCLUDED.end_ms
            RETURNING id, target_unit_id, segment_id, level, text, spoken_text,
                      start_ms, end_ms, audio_url, is_verified,
                      reference_features, feature_version, rubric_version
            """
        ),
        {
            "segment_id": unit.segment_id,
            "unit_id": unit.id,
            "level": unit.level,
            "text": unit.text,
            "spoken_text": unit.spoken_text,
            "start_ms": unit.start_ms,
            "end_ms": unit.end_ms,
            "audio_url": audio_url,
            "is_verified": bool(unit.is_verified),
        },
    ).first()
    return row


def _stored_features(value: Any) -> featurelib.VoiceFeatures | None:
    if not value:
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    if not isinstance(value, dict):
        return None
    if value.get("feature_version") != featurelib.FEATURE_VERSION:
        return None
    if not value.get("rms") or not value.get("bands"):
        return None
    try:
        return featurelib.features_from_payload(value)
    except (KeyError, TypeError, ValueError):
        return None


def _load_reference(conn: Connection, target: Any) -> featurelib.VoiceFeatures | None:
    stored = _stored_features(target.reference_features)
    if stored is not None:
        return stored
    path = _media_path(target.audio_url)
    if path is None:
        return None
    try:
        extracted = featurelib.extract_features_from_wav(path, target.start_ms, target.end_ms)
    except (OSError, ValueError, wave.Error):
        return None
    conn.execute(
        text(
            """
            UPDATE speaking.segments
            SET reference_features = CAST(:features AS jsonb),
                feature_version = :version
            WHERE id = :id
            """
        ),
        {
            "features": json.dumps(extracted.to_dict(), ensure_ascii=False),
            "version": featurelib.FEATURE_VERSION,
            "id": target.id,
        },
    )
    return extracted


def _rubric() -> dict[str, Any]:
    labels = {
        "segmental": "音段",
        "prosody": "韵律",
        "fluency": "流利",
        "completeness": "完整",
    }
    return {
        "version": scoring.RUBRIC_VERSION,
        "dimensions": [
            {
                "id": dimension,
                "weight": scoring.WEIGHTS[dimension],
                "label": labels[dimension],
            }
            for dimension in scoring.DIMENSIONS
        ],
        "direction_note": (
            "正放与倒放共用同一 rubric；倒放只做帧序归一化，属于实验模式，"
            "不保证与正放分数完全等价。"
        ),
    }


def get_practice(
    conn: Connection,
    *,
    segment_id: UUID,
    direction: str,
    level: str,
    target_unit_id: UUID | None = None,
) -> PracticeOut:
    if direction not in {"forward", "reverse"}:
        raise HTTPException(status_code=422, detail="direction must be forward or reverse")
    if level not in {"word", "chunk", "sentence", "phenomenon"}:
        raise HTTPException(status_code=422, detail="unsupported practice level")
    unit = _unit_row(conn, segment_id, level, target_unit_id)
    audio = _audio_row(conn, segment_id)
    audio_url = media_url(audio.uri, audio.object_key)
    target = _ensure_target(conn, unit, audio_url)
    reference = _load_reference(conn, target)
    words = _practice_words(conn, unit.id)
    reference_preview = featurelib.preview_payload(reference) if reference else None
    conn.commit()
    return PracticeOut(
        segment_id=segment_id,
        target={
            "unit_id": unit.id,
            "level": unit.level,
            "text": unit.text,
            "spoken_text": unit.spoken_text,
            "start_ms": unit.start_ms,
            "end_ms": unit.end_ms,
            "duration_ms": unit.end_ms - unit.start_ms,
            "audio_url": audio_url,
            "is_verified": bool(unit.is_verified),
            "verification": "verified" if unit.is_verified else "auto_demo",
        },
        words=words,
        direction=direction,
        playback={
            "min": 0.25,
            "max": 1.0 if direction == "reverse" else 2.0,
            "step": 0.25,
            "default": 0.75,
        },
        rubric=_rubric(),
        feature_version=featurelib.FEATURE_VERSION,
        model_version=scoring.MODEL_VERSION,
        reference=reference_preview,
        scoring_available=reference is not None,
        reverse_experimental=True,
        verification_warning=(
            None
            if unit.is_verified
            else "该片段来自自动对齐，尚未人工校对；评分仅用于本地演示与回归。"
        ),
    )


def _owner(
    auth: AuthContext | None,
    anonymous_id: UUID | None,
) -> tuple[dict[str, Any], str]:
    if auth is not None:
        return {"user_id": auth.user_id}, "user_id = :user_id"
    if anonymous_id is None:
        raise HTTPException(
            status_code=422,
            detail="anonymous_id is required when no signed-in session is present",
        )
    return {"anonymous_id": anonymous_id}, "anonymous_id = :anonymous_id"


def _attempt_owner_clause(auth: AuthContext | None, anonymous_id: UUID | None) -> tuple[str, dict]:
    if auth is not None:
        return "a.user_id = :owner_user", {"owner_user": auth.user_id}
    if anonymous_id is None:
        raise HTTPException(status_code=422, detail="anonymous_id is required")
    return "a.anonymous_id = :owner_anon", {"owner_anon": anonymous_id}


def _attempt_event(
    conn: Connection,
    *,
    session_id: UUID,
    anonymous_id: UUID | None,
    research_id: str | None,
    client_event_id: str,
    event_type: str,
    payload: dict[str, Any],
    experiment_id: str | None = None,
    variant: str | None = None,
    content_item_id: str | None = None,
    annotation_id: str | None = None,
    model_version: str | None = None,
) -> None:
    registry_id = content_item_uuid(
        conn, module="speaking", kind="activity_content", source_id=content_item_id
    )
    conn.execute(
        text(
            """
            INSERT INTO core.activity_events
                (schema_version, module_id, session_id, anonymous_id, research_id,
                 client_event_id, event_type, experiment_id, variant,
                 content_item_id, content_item_uuid, annotation_id, model_version, payload)
            VALUES
                ('1.0', 'speaking', :session_id, :anonymous_id, :research_id,
                 :client_event_id, :event_type, :experiment_id, :variant,
                 :content_item_id, :content_item_uuid, :annotation_id, :model_version,
                 CAST(:payload AS jsonb))
            ON CONFLICT (module_id, session_id, client_event_id) DO NOTHING
            """
        ),
        {
            "session_id": session_id,
            "anonymous_id": anonymous_id,
            "research_id": research_id,
            "client_event_id": client_event_id,
            "event_type": event_type,
            "experiment_id": experiment_id,
            "variant": variant,
            "content_item_id": content_item_id,
            "content_item_uuid": registry_id,
            "annotation_id": annotation_id,
            "model_version": model_version,
            "payload": json.dumps(payload, ensure_ascii=False),
        },
    )


def _target_by_unit(conn: Connection, target_unit_id: UUID) -> Any:
    target = conn.execute(
        text(
            """
            SELECT id, target_unit_id, segment_id, level, text, spoken_text,
                   start_ms, end_ms, audio_url, is_verified,
                   reference_features, feature_version, rubric_version
            FROM speaking.segments
            WHERE target_unit_id = :unit_id
            """
        ),
        {"unit_id": target_unit_id},
    ).first()
    if target is not None:
        return target
    unit = conn.execute(
        text(
            """
            SELECT a.id, a.segment_id, a.level, a.text, a.spoken_text,
                   a.start_ms, a.end_ms, a.is_verified, a.confidence
            FROM core.alignment_units a
            WHERE a.id = :unit_id
            """
        ),
        {"unit_id": target_unit_id},
    ).first()
    if unit is None:
        raise HTTPException(status_code=404, detail="practice target not found")
    audio = _audio_row(conn, unit.segment_id)
    return _ensure_target(conn, unit, media_url(audio.uri, audio.object_key))


def _session_attempt_count(
    conn: Connection,
    session_id: UUID,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
) -> int:
    params: dict[str, Any] = {"sid": session_id}
    if auth is not None:
        params["owner_user"] = auth.user_id
        clause = "user_id = :owner_user"
    elif anonymous_id is not None:
        params["owner_anon"] = anonymous_id
        clause = "anonymous_id = :owner_anon"
    else:
        return 0
    row = conn.execute(
        text(f"SELECT count(*) AS n FROM speaking.attempts WHERE session_id = :sid AND {clause}"),
        params,
    ).one()
    return int(row.n)


def _scores(conn: Connection, attempt_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        text(
            """
            SELECT dimension, score, weight, confidence, evidence
            FROM speaking.attempt_scores
            WHERE attempt_id = :attempt_id
            ORDER BY CASE dimension
                WHEN 'segmental' THEN 1
                WHEN 'prosody' THEN 2
                WHEN 'fluency' THEN 3
                ELSE 4
            END
            """
        ),
        {"attempt_id": attempt_id},
    )
    return [
        {
            "dimension": row.dimension,
            "score": float(row.score),
            "weight": float(row.weight),
            "confidence": float(row.confidence),
            "evidence": row.evidence,
        }
        for row in rows
    ]


def _feedback(conn: Connection, attempt_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        text(
            """
            SELECT id, dimension, severity, start_ms, end_ms, token_ref,
                   message_key, params, suggestion, status
            FROM speaking.feedback_items
            WHERE attempt_id = :attempt_id
            ORDER BY created_at
            """
        ),
        {"attempt_id": attempt_id},
    )
    return [
        {
            "id": row.id,
            "dimension": row.dimension,
            "severity": row.severity,
            "start_ms": row.start_ms,
            "end_ms": row.end_ms,
            "token_ref": row.token_ref,
            "message_key": row.message_key,
            "params": row.params,
            "suggestion": row.suggestion,
            "status": row.status,
        }
        for row in rows
    ]


def _next_feedback_in(position: int, feedback_due: bool) -> int:
    if feedback_due:
        return 0
    return max(1, FEEDBACK_CADENCE - ((position - 1) % FEEDBACK_CADENCE))


def _feedback_hold_message(
    *,
    position: int,
    feedback_due: bool,
    low_confidence: bool,
    feedback_count: int,
) -> str | None:
    if low_confidence:
        return "样本太短或噪声较大，本次分数仅供参考；建议靠近麦克风重录。"
    if not feedback_due:
        remaining = _next_feedback_in(position, feedback_due)
        return f"已完成第 {position} 次。反馈每 {FEEDBACK_CADENCE} 次汇总一次，再练 {remaining} 次可看到改进点。"
    if feedback_count == 0:
        return "各维度较稳定，本轮不给新建议；可以换更长的片段或提高播放速度。"
    return None


def _load_attempt(
    conn: Connection,
    attempt_id: UUID,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
    *,
    duplicate: bool = False,
) -> dict[str, Any]:
    clause, owner_params = _attempt_owner_clause(auth, anonymous_id)
    row = conn.execute(
        text(
            f"""
            SELECT a.*, s.text AS target_text, s.level AS target_level,
                   s.start_ms AS target_start_ms, s.end_ms AS target_end_ms
            FROM speaking.attempts a
            JOIN speaking.segments s ON s.id = a.target_id
            WHERE a.id = :attempt_id AND {clause}
            """
        ),
        {"attempt_id": attempt_id, **owner_params},
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="attempt not found")
    total = _session_attempt_count(conn, row.session_id, auth, anonymous_id)
    position_row = conn.execute(
        text(
            """
            SELECT count(*) AS n FROM speaking.attempts
            WHERE session_id = :sid
              AND CASE WHEN :use_user THEN user_id = :owner_user
                       ELSE anonymous_id = :owner_anon END
              AND created_at <= :created_at
            """
        ),
        {
            "sid": row.session_id,
            "use_user": auth is not None,
            "owner_user": auth.user_id if auth is not None else None,
            "owner_anon": anonymous_id,
            "created_at": row.created_at,
        },
    ).one()
    position = int(position_row.n)
    scores = _scores(conn, attempt_id)
    feedback = _feedback(conn, attempt_id)
    result = row.result or {}
    confidence = float(row.confidence) if row.confidence is not None else None
    low_confidence = confidence is not None and confidence < scoring.LOW_CONFIDENCE
    return {
        "id": row.id,
        "session_id": row.session_id,
        "client_attempt_id": row.client_attempt_id,
        "target_id": row.target_id,
        "target_unit_id": row.target_unit_id,
        "direction": row.direction,
        "playback_rate": float(row.playback_rate),
        "duration_ms": row.duration_ms,
        "status": row.status,
        "rubric_version": row.rubric_version,
        "model_version": row.model_version,
        "feature_version": row.feature_version,
        "feedback_version": row.feedback_version,
        "overall": float(row.overall_score) if row.overall_score is not None else None,
        "confidence": confidence,
        "low_confidence": low_confidence,
        "scores": scores,
        "feedback": feedback,
        "feedback_due": bool(row.feedback_due),
        "feedback_hold_message": _feedback_hold_message(
            position=position,
            feedback_due=bool(row.feedback_due),
            low_confidence=low_confidence,
            feedback_count=len(feedback),
        ),
        "next_feedback_in": _next_feedback_in(position, bool(row.feedback_due)),
        "attempts_in_session": total,
        "word_heatmap": result.get("word_heatmap", []),
        "compare": result.get("compare", {"points": []}),
        "retention": row.retention,
        "audio_saved": bool(row.audio_object_key),
        "duplicate": duplicate,
        "created_at": row.created_at,
    }


def get_attempt(
    conn: Connection,
    attempt_id: UUID,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
) -> dict[str, Any]:
    return _load_attempt(conn, attempt_id, auth, anonymous_id)


def create_attempt(
    conn: Connection,
    payload: SpeakingAttemptIn,
    auth: AuthContext | None,
) -> dict[str, Any]:
    _owner(auth, payload.anonymous_id)
    session_id = payload.session_id
    existing = conn.execute(
        text(
            """
            SELECT id FROM speaking.attempts
            WHERE session_id = :sid AND client_attempt_id = :client_id
            """
        ),
        {"sid": session_id, "client_id": payload.client_attempt_id},
    ).first()
    if existing is not None:
        try:
            return _load_attempt(conn, existing.id, auth, payload.anonymous_id, duplicate=True)
        except HTTPException as exc:
            if exc.status_code == 404:
                raise HTTPException(
                    status_code=409,
                    detail="client_attempt_id already belongs to another learner",
                ) from exc
            raise

    if payload.features.feature_version != featurelib.FEATURE_VERSION:
        raise HTTPException(status_code=422, detail="unsupported feature_version")
    if payload.rubric_version != scoring.RUBRIC_VERSION:
        raise HTTPException(status_code=409, detail="rubric_version mismatch")
    target = _target_by_unit(conn, payload.target_unit_id)
    if payload.direction == "reverse" and payload.playback_rate > 1.0:
        raise HTTPException(status_code=422, detail="reverse playback_rate cannot exceed 1.0")
    reference = _load_reference(conn, target)
    if reference is None:
        raise HTTPException(
            status_code=503,
            detail="scoring_unavailable: reference features are not available",
        )
    user_features = featurelib.features_from_payload(payload.features)
    words = _practice_words(conn, target.target_unit_id)
    result = scoring.score_features(
        reference,
        user_features,
        direction=payload.direction,
        playback_rate=payload.playback_rate,
        words=words,
        unit_start_ms=target.start_ms,
    )
    count = _session_attempt_count(conn, session_id, auth, payload.anonymous_id)
    feedback_due = count % FEEDBACK_CADENCE == 0
    feedback_rows: list[dict[str, Any]] = []
    attempt_id = uuid.uuid4()
    user_id = auth.user_id if auth is not None else None
    anonymous_id = payload.anonymous_id
    subject = research_service.resolve_subject(
        conn, auth, anonymous_id, create=True
    )
    research_id = subject["research_id"] if subject else None
    conn.execute(
        text(
            """
            INSERT INTO speaking.attempts
                (id, session_id, client_attempt_id, user_id, anonymous_id, research_id,
                 target_id, target_unit_id, target_segment_id, direction,
                 playback_rate, duration_ms, status, rubric_version,
                 model_version, feature_version, feedback_version, features,
                 overall_score, confidence, feedback_due, result, retention,
                 experiment_id, variant, client_meta)
            VALUES
                (:id, :session_id, :client_attempt_id, :user_id, :anonymous_id, :research_id,
                 :target_id, :target_unit_id, :target_segment_id, :direction,
                 :playback_rate, :duration_ms, 'scored', :rubric_version,
                 :model_version, :feature_version, :feedback_version,
                 CAST(:features AS jsonb), :overall, :confidence, :feedback_due,
                 CAST(:result AS jsonb), :retention, :experiment_id, :variant,
                 CAST(:client_meta AS jsonb))
            """
        ),
        {
            "id": attempt_id,
            "session_id": session_id,
            "client_attempt_id": payload.client_attempt_id,
            "user_id": user_id,
            "anonymous_id": anonymous_id,
            "research_id": research_id,
            "target_id": target.id,
            "target_unit_id": target.target_unit_id,
            "target_segment_id": target.segment_id,
            "direction": payload.direction,
            "playback_rate": payload.playback_rate,
            "duration_ms": user_features.duration_ms,
            "rubric_version": scoring.RUBRIC_VERSION,
            "model_version": scoring.MODEL_VERSION,
            "feature_version": featurelib.FEATURE_VERSION,
            "feedback_version": scoring.FEEDBACK_VERSION,
            "features": json.dumps(payload.features.model_dump(), ensure_ascii=False),
            "overall": result.overall,
            "confidence": result.confidence,
            "feedback_due": feedback_due,
            "result": json.dumps(
                {
                    "word_heatmap": result.word_heatmap,
                    "compare": result.compare,
                    "metrics": result.metrics,
                },
                ensure_ascii=False,
            ),
            "retention": payload.retention,
            "experiment_id": payload.experiment_id,
            "variant": payload.variant,
            "client_meta": json.dumps(payload.client_meta, ensure_ascii=False),
        },
    )
    for item in result.scores:
        conn.execute(
            text(
                """
                INSERT INTO speaking.attempt_scores
                    (attempt_id, dimension, score, weight, confidence, evidence)
                VALUES
                    (:attempt_id, :dimension, :score, :weight, :confidence,
                     CAST(:evidence AS jsonb))
                """
            ),
            {
                "attempt_id": attempt_id,
                "dimension": item.dimension,
                "score": item.score,
                "weight": item.weight,
                "confidence": item.confidence,
                "evidence": json.dumps(item.evidence, ensure_ascii=False),
            },
        )
    if feedback_due and result.feedback_candidate and not result.low_confidence:
        candidate = result.feedback_candidate
        feedback_id = uuid.uuid4()
        conn.execute(
            text(
                """
                INSERT INTO speaking.feedback_items
                    (id, attempt_id, dimension, severity, start_ms, end_ms,
                     token_ref, message_key, params, suggestion, status)
                VALUES
                    (:id, :attempt_id, :dimension, :severity, :start_ms, :end_ms,
                     :token_ref, :message_key, CAST(:params AS jsonb),
                     :suggestion, 'active')
                """
            ),
            {
                "id": feedback_id,
                "attempt_id": attempt_id,
                "dimension": candidate["dimension"],
                "severity": candidate["severity"],
                "start_ms": candidate["start_ms"],
                "end_ms": candidate["end_ms"],
                "token_ref": candidate["token_ref"],
                "message_key": candidate["message_key"],
                "params": json.dumps(candidate["params"], ensure_ascii=False),
                "suggestion": candidate["suggestion"],
            },
        )
        feedback_rows.append(candidate)
    _attempt_event(
        conn,
        session_id=session_id,
        anonymous_id=anonymous_id,
        research_id=research_id,
        client_event_id=f"attempt-{attempt_id}",
        event_type="speaking_attempt_scored",
        experiment_id=payload.experiment_id,
        variant=payload.variant or payload.direction,
        content_item_id=str(target.target_unit_id),
        annotation_id=str(target.id),
        model_version=scoring.MODEL_VERSION,
        payload={
            "attempt_id": str(attempt_id),
            "direction": payload.direction,
            "overall": result.overall,
            "confidence": result.confidence,
            "low_confidence": result.low_confidence,
            "duration_ms": user_features.duration_ms,
            "feedback_due": feedback_due,
            "feedback_released": bool(feedback_rows),
            "retention": payload.retention,
            "rubric_version": scoring.RUBRIC_VERSION,
            "feature_version": featurelib.FEATURE_VERSION,
        },
    )
    conn.commit()
    return _load_attempt(conn, attempt_id, auth, payload.anonymous_id)


def attempt_history(
    conn: Connection,
    *,
    target_unit_id: UUID,
    session_id: UUID | None,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
    limit: int = 20,
) -> AttemptHistoryOut:
    clause, owner_params = _attempt_owner_clause(auth, anonymous_id)
    filters = ["a.target_unit_id = :target_unit_id", clause]
    params: dict[str, Any] = {
        "target_unit_id": target_unit_id,
        "limit": limit,
        **owner_params,
    }
    if session_id is not None:
        filters.append("a.session_id = :session_id")
        params["session_id"] = session_id
    where = " AND ".join(filters)
    total = conn.execute(
        text(f"SELECT count(*) AS n FROM speaking.attempts a WHERE {where}"),
        params,
    ).one().n
    rows = conn.execute(
        text(
            f"""
            SELECT a.id, a.direction, a.playback_rate, a.duration_ms,
                   a.overall_score, a.confidence, a.feedback_due,
                   a.retention, a.created_at
            FROM speaking.attempts a
            WHERE {where}
            ORDER BY a.created_at DESC
            LIMIT :limit
            """
        ),
        params,
    )
    items = [
        {
            "id": row.id,
            "direction": row.direction,
            "playback_rate": float(row.playback_rate),
            "duration_ms": row.duration_ms,
            "overall": float(row.overall_score) if row.overall_score is not None else None,
            "confidence": float(row.confidence) if row.confidence is not None else None,
            "low_confidence": (
                row.confidence is not None and float(row.confidence) < scoring.LOW_CONFIDENCE
            ),
            "feedback_due": bool(row.feedback_due),
            "retention": row.retention,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    return {
        "target_unit_id": target_unit_id,
        "count": int(total),
        "items": items,
    }


def create_action(
    conn: Connection,
    attempt_id: UUID,
    payload: AttemptActionIn,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
) -> dict[str, Any]:
    clause, owner_params = _attempt_owner_clause(auth, anonymous_id)
    attempt = conn.execute(
        text(
            f"""
            SELECT a.id, a.session_id, a.target_unit_id, a.direction,
                   a.user_id, a.anonymous_id, a.research_id
            FROM speaking.attempts a
            WHERE a.id = :attempt_id AND {clause}
            """
        ),
        {"attempt_id": attempt_id, **owner_params},
    ).first()
    if attempt is None:
        raise HTTPException(status_code=404, detail="attempt not found")
    if payload.feedback_id is not None:
        feedback = conn.execute(
            text(
                "SELECT id FROM speaking.feedback_items "
                "WHERE id = :feedback_id AND attempt_id = :attempt_id"
            ),
            {"feedback_id": payload.feedback_id, "attempt_id": attempt_id},
        ).first()
        if feedback is None:
            raise HTTPException(status_code=404, detail="feedback not found for attempt")
    if payload.new_attempt_id is not None:
        linked = conn.execute(
            text(
                f"""
                SELECT a.id FROM speaking.attempts a
                WHERE a.id = :new_attempt_id AND a.session_id = :session_id AND {clause}
                """
            ),
            {
                "new_attempt_id": payload.new_attempt_id,
                "session_id": attempt.session_id,
                **owner_params,
            },
        ).first()
        if linked is None:
            raise HTTPException(status_code=404, detail="new_attempt_id not found in session")
    action_id = uuid.uuid4()
    row = conn.execute(
        text(
            """
            INSERT INTO speaking.attempt_actions
                (id, attempt_id, feedback_id, action, self_rating,
                 new_attempt_id, client_action_id, metadata)
            VALUES
                (:id, :attempt_id, :feedback_id, :action, :self_rating,
                 :new_attempt_id, :client_action_id, CAST(:metadata AS jsonb))
            ON CONFLICT (attempt_id, client_action_id) DO NOTHING
            RETURNING id, attempt_id, feedback_id, action, self_rating,
                      new_attempt_id, client_action_id, created_at
            """
        ),
        {
            "id": action_id,
            "attempt_id": attempt_id,
            "feedback_id": payload.feedback_id,
            "action": payload.action,
            "self_rating": payload.self_rating,
            "new_attempt_id": payload.new_attempt_id,
            "client_action_id": payload.client_action_id,
            "metadata": json.dumps(payload.metadata, ensure_ascii=False),
        },
    ).first()
    duplicate = False
    if row is None:
        row = conn.execute(
            text(
                """
                SELECT id, attempt_id, feedback_id, action, self_rating,
                       new_attempt_id, client_action_id, created_at
                FROM speaking.attempt_actions
                WHERE attempt_id = :attempt_id AND client_action_id = :client_action_id
                """
            ),
            {"attempt_id": attempt_id, "client_action_id": payload.client_action_id},
        ).one()
        duplicate = True
    if payload.feedback_id is not None and payload.action in {"accept", "dismiss", "skip"}:
        status = "accepted" if payload.action == "accept" else "dismissed"
        conn.execute(
            text(
                "UPDATE speaking.feedback_items SET status = :status "
                "WHERE id = :feedback_id AND attempt_id = :attempt_id"
            ),
            {"status": status, "feedback_id": payload.feedback_id, "attempt_id": attempt_id},
        )
    event_type = {
        "self_rate": "speaking_self_assess",
        "compare_open": "speaking_compare_open",
    }.get(payload.action, "speaking_feedback_action")
    _attempt_event(
        conn,
        session_id=attempt.session_id,
        anonymous_id=attempt.anonymous_id,
        research_id=attempt.research_id,
        client_event_id=f"action-{row.id}",
        event_type=event_type,
        variant=attempt.direction,
        content_item_id=str(attempt.target_unit_id),
        annotation_id=str(payload.feedback_id) if payload.feedback_id else str(attempt_id),
        model_version=scoring.MODEL_VERSION,
        payload={
            "action_id": str(row.id),
            "action": payload.action,
            "self_rating": payload.self_rating,
            "feedback_id": str(payload.feedback_id) if payload.feedback_id else None,
            "new_attempt_id": str(payload.new_attempt_id) if payload.new_attempt_id else None,
            "client_action_id": payload.client_action_id,
        },
    )
    conn.commit()
    return {
        "id": row.id,
        "attempt_id": row.attempt_id,
        "feedback_id": row.feedback_id,
        "action": row.action,
        "self_rating": row.self_rating,
        "new_attempt_id": row.new_attempt_id,
        "client_action_id": row.client_action_id,
        "duplicate": duplicate,
        "created_at": row.created_at,
    }


def ingest_events(
    conn: Connection,
    payload: SpeakingEventBatchIn,
    auth: AuthContext | None,
) -> SpeakingEventBatchOut:
    if auth is None and payload.anonymous_id is None:
        raise HTTPException(status_code=422, detail="anonymous_id is required")
    subject = research_service.resolve_subject(
        conn, auth, payload.anonymous_id, create=True
    )
    research_id = subject["research_id"] if subject else None
    accepted = 0
    duplicates = 0
    event_ids: list[UUID] = []
    for event in payload.events:
        registry_id = content_item_uuid(
            conn, module="speaking", kind="activity_content", source_id=event.content_item_id
        )
        row = conn.execute(
            text(
                """
                INSERT INTO core.activity_events
                    (schema_version, module_id, session_id, anonymous_id, research_id,
                     client_event_id, event_type, experiment_id, variant,
                     content_item_id, content_item_uuid, annotation_id, model_version,
                     client_ts, payload)
                VALUES
                    (:schema_version, 'speaking', :session_id, :anonymous_id, :research_id,
                     :client_event_id, :event_type, :experiment_id, :variant,
                     :content_item_id, :content_item_uuid, :annotation_id, :model_version,
                     :client_ts, CAST(:payload AS jsonb))
                ON CONFLICT (module_id, session_id, client_event_id) DO NOTHING
                RETURNING id
                """
            ),
            {
                "schema_version": event.schema_version,
                "session_id": payload.session_id,
                "anonymous_id": payload.anonymous_id,
                "research_id": research_id,
                "client_event_id": event.client_event_id,
                "event_type": event.event_type,
                "experiment_id": event.experiment_id,
                "variant": event.variant,
                "content_item_id": event.content_item_id,
                "content_item_uuid": registry_id,
                "annotation_id": event.annotation_id,
                "model_version": event.model_version,
                "client_ts": event.client_ts,
                "payload": json.dumps(event.payload, ensure_ascii=False),
            },
        ).first()
        if row is None:
            duplicates += 1
        else:
            accepted += 1
            event_ids.append(row.id)
    record_ingest(conn, "speaking", accepted, duplicates)
    conn.commit()
    return SpeakingEventBatchOut(accepted=accepted, duplicates=duplicates, event_ids=event_ids)


def audio_root() -> Path:
    configured = os.environ.get("SPEAKING_AUDIO_DIR")
    return Path(configured) if configured else DEFAULT_AUDIO_ROOT


def save_audio(
    conn: Connection,
    attempt_id: UUID,
    body: bytes,
    content_type: str,
    auth: AuthContext | None,
    anonymous_id: UUID | None,
) -> AudioUploadOut:
    clause, owner_params = _attempt_owner_clause(auth, anonymous_id)
    attempt = conn.execute(
        text(
            f"""
            SELECT a.id, a.retention, a.audio_object_key
            FROM speaking.attempts a
            WHERE a.id = :attempt_id AND {clause}
            """
        ),
        {"attempt_id": attempt_id, **owner_params},
    ).first()
    if attempt is None:
        raise HTTPException(status_code=404, detail="attempt not found")
    if attempt.retention != "saved":
        raise HTTPException(status_code=409, detail="attempt retention is ephemeral")
    mime = content_type.split(";", 1)[0].strip().lower()
    extension = AUDIO_TYPES.get(mime)
    if extension is None:
        raise HTTPException(status_code=415, detail="unsupported audio type")
    if not body:
        raise HTTPException(status_code=422, detail="empty audio body")
    if len(body) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="audio exceeds 10 MiB")
    root = audio_root().resolve()
    relative = Path(str(attempt_id)) / f"{uuid.uuid4().hex}.{extension}"
    target = (root / relative).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid audio path") from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    audio_asset_id = uuid.uuid4()
    conn.execute(
        text(
            """
            UPDATE speaking.attempts
            SET audio_asset_id = :audio_asset_id,
                audio_object_key = :object_key
            WHERE id = :attempt_id
            """
        ),
        {
            "audio_asset_id": audio_asset_id,
            "object_key": relative.as_posix(),
            "attempt_id": attempt_id,
        },
    )
    conn.commit()
    return AudioUploadOut(
        attempt_id=attempt_id,
        audio_asset_id=audio_asset_id,
        retention="saved",
        bytes=len(body),
    )
