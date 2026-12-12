"""Pydantic contracts for the listening domain.

The player payload is deliberately explicit: media, playback policy, cue text,
word anchors, chunk/sentence/phenomenon units and the comprehension preview are
returned together so the frontend needs one round-trip to render a synced view.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

Level = Literal["word", "chunk", "sentence", "phenomenon"]
EventType = Literal[
    "session_start",
    "preview_open",
    "preview_section",
    "preview_quiz_answer",
    "preview_skip",
    "preview_complete",
    "play",
    "pause",
    "seek",
    "rate_change",
    "subtitle_mode",
    "level_mode",
    "unit_click",
    "loop_start",
    "loop_complete",
    "replay",
    "sentence_complete",
    "feedback",
    "session_end",
]


class PlaybackOut(BaseModel):
    speeds: list[float]
    default_speed: float
    min_speed: float
    max_speed: float
    speed_step: float


class MediaOut(BaseModel):
    kind: Literal["video", "audio"]
    video_url: str | None
    audio_url: str | None
    poster_url: str | None
    duration_seconds: float
    license_status: str
    retention_policy: str
    license_note: str | None
    demo_video: bool
    demo_audio: bool
    captions_burned_in: bool = False


class SegmentOut(BaseModel):
    id: UUID
    idx: int
    title: str | None
    summary: str | None
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    source_title: str
    source_url: str
    channel_name: str | None
    speaker_names: list[str]
    draft: bool = False
    draft_note: str | None = None
    segment_label: str | None = None
    is_default: bool = False


class LevelCountsOut(BaseModel):
    word: int
    chunk: int
    sentence: int
    phenomenon: int


class WordAnchorOut(BaseModel):
    id: UUID
    occurrence_id: UUID
    idx: int
    surface: str
    start: float
    end: float
    confidence: float | None
    is_uncertain: bool


class AlignmentUnitOut(BaseModel):
    id: UUID
    level: Level
    parent_id: UUID | None
    ordinal: int
    start: float
    end: float
    text: str
    spoken_text: str | None
    phenomenon_kind: str | None
    source: str
    confidence: float | None
    is_verified: bool
    word_occurrence_ids: list[UUID] = Field(default_factory=list)
    alignment_version_id: UUID | None = None
    note: str | None


class CueOut(BaseModel):
    id: UUID
    idx: int
    utterance_id: UUID
    speaker: str
    speaker_color: str | None
    start: float
    end: float
    text: str
    spoken_text: str
    translation: str | None = None
    words: list[WordAnchorOut] = Field(default_factory=list)
    phenomena: list[AlignmentUnitOut] = Field(default_factory=list)


class PreviewOut(BaseModel):
    id: UUID
    segment_id: UUID
    version: str
    title: str
    summary: str
    structure: list[dict[str, Any]]
    key_points: list[dict[str, Any]]
    quiz: list[dict[str, Any]]
    mind_map: dict[str, Any]
    glossary: list[dict[str, Any]]
    estimated_seconds: int | None
    status: str


class PlayerOut(BaseModel):
    segment: SegmentOut
    media: MediaOut
    playback: PlaybackOut
    levels: LevelCountsOut
    cues: list[CueOut]
    units: list[AlignmentUnitOut]
    preview: PreviewOut | None
    generated_at: datetime


class SegmentListItemOut(BaseModel):
    id: UUID
    idx: int
    title: str | None
    summary: str | None
    duration_seconds: float
    source_title: str
    license_status: str
    retention_policy: str
    preview_ready: bool
    alignment_ready: bool
    sentence_count: int
    session_count: int
    draft: bool = False
    draft_note: str | None = None
    segment_label: str | None = None
    is_default: bool = False


class AlignmentPageOut(BaseModel):
    segment_id: UUID
    level: Level
    total: int
    items: list[AlignmentUnitOut]


class ListeningSessionCreate(BaseModel):
    segment_id: UUID
    anonymous_id: UUID | None = None
    preview_mode: Literal["none", "full", "skipped", "partial"] = "none"
    client: dict[str, Any] = Field(default_factory=dict)


class ListeningSessionOut(BaseModel):
    id: UUID
    segment_id: UUID
    user_id: UUID | None
    anonymous_id: str | None
    practice_session_id: UUID | None
    status: str
    preview_mode: str
    started_at: datetime
    ended_at: datetime | None


class ListeningSessionSummaryOut(BaseModel):
    id: UUID
    segment_id: UUID
    status: str
    preview_mode: str
    started_at: datetime
    ended_at: datetime | None
    last_event_at: datetime | None
    event_count: int
    loop_count: int
    distinct_units: int
    preview_skipped: bool
    skip_reason: str | None
    summary: dict[str, Any]


class EventIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=80)
    event_type: EventType
    alignment_unit_id: UUID | None = None
    level: Level | None = None
    position_ms: int | None = Field(default=None, ge=0)
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    playback_rate: float | None = Field(default=None, ge=0.25, le=4.0)
    loop_count: int | None = Field(default=None, ge=0)
    subtitle_mode: Literal["standard", "spoken", "dual", "off"] | None = None
    level_mode: Level | None = None
    reason_code: str | None = Field(default=None, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)
    client_ts: datetime | None = None

    @model_validator(mode="after")
    def check_range(self) -> EventIn:
        if self.start_ms is not None and self.end_ms is not None and self.end_ms <= self.start_ms:
            raise ValueError("end_ms must be greater than start_ms")
        return self


class EventBatchIn(BaseModel):
    anonymous_id: UUID | None = None
    events: list[EventIn] = Field(min_length=1, max_length=100)


class EventBatchOut(BaseModel):
    session_id: UUID
    accepted: int
    duplicates: int
    seqs: list[int]


class AlignmentPatchIn(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=500)
    spoken_text: str | None = Field(default=None, max_length=500)
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=1)
    phenomenon_kind: str | None = None
    is_verified: bool = True

    @model_validator(mode="after")
    def check_patch(self) -> AlignmentPatchIn:
        if not any(
            value is not None
            for value in (self.text, self.spoken_text, self.start_ms, self.end_ms, self.phenomenon_kind)
        ):
            raise ValueError("at least one field must be supplied")
        if self.start_ms is not None and self.end_ms is not None and self.end_ms <= self.start_ms:
            raise ValueError("end_ms must be greater than start_ms")
        return self
