"""Speaking domain contracts: practice targets, features, attempts and events."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

Direction = Literal["forward", "reverse"]
Level = Literal["word", "chunk", "sentence", "phenomenon"]
Dimension = Literal["segmental", "prosody", "fluency", "completeness"]
Retention = Literal["ephemeral", "saved"]


class SpeakingPromptOut(BaseModel):
    id: UUID
    segment_id: UUID
    source_title: str
    text: str
    spoken_text: str | None
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    speaker: str
    level: str
    is_verified: bool = False


class SpeakingSessionOut(BaseModel):
    id: UUID
    user_id: UUID
    segment_id: UUID | None
    mode: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    metrics: dict


class PracticeWordOut(BaseModel):
    text: str
    start_ms: int
    end_ms: int


class PracticeTargetOut(BaseModel):
    unit_id: UUID
    level: Level
    text: str
    spoken_text: str | None
    start_ms: int
    end_ms: int
    duration_ms: int
    audio_url: str
    is_verified: bool
    verification: str


class PlaybackOut(BaseModel):
    min: float
    max: float
    step: float
    default: float


class RubricDimensionOut(BaseModel):
    id: Dimension
    weight: float
    label: str


class RubricOut(BaseModel):
    version: str
    dimensions: list[RubricDimensionOut]
    direction_note: str


class ReferenceSummaryOut(BaseModel):
    voiced_ratio: float
    pause_count: int
    pause_ratio: float
    syllable_rate: float
    f0_mean: float
    f0_std: float
    energy_peak: float


class ReferenceFrameOut(BaseModel):
    t_ms: int
    rms: float
    f0: float
    bands: list[float]


class ReferencePreviewOut(BaseModel):
    feature_version: str
    frame_hop_ms: int
    duration_ms: int
    frames: list[ReferenceFrameOut]
    summary: ReferenceSummaryOut


class PracticeOut(BaseModel):
    segment_id: UUID
    target: PracticeTargetOut
    words: list[PracticeWordOut]
    direction: Direction
    playback: PlaybackOut
    rubric: RubricOut
    feature_version: str
    model_version: str
    reference: ReferencePreviewOut | None
    scoring_available: bool
    reverse_experimental: bool
    verification_warning: str | None


class VoiceFeaturesIn(BaseModel):
    feature_version: str = Field(default="feat-1.0", min_length=1, max_length=24)
    sample_rate: int = Field(default=16000, ge=8000, le=48000)
    duration_ms: int = Field(ge=300, le=20000)
    frame_hop_ms: int = Field(default=10, ge=5, le=40)
    rms: list[float] = Field(min_length=1, max_length=2001)
    f0: list[float] = Field(min_length=1, max_length=2001)
    bands: list[list[float]] = Field(min_length=1, max_length=2001)

    @model_validator(mode="after")
    def validate_shape(self) -> VoiceFeaturesIn:
        if not (len(self.rms) == len(self.f0) == len(self.bands)):
            raise ValueError("rms, f0 and bands must have the same frame count")
        if self.sample_rate != 16000:
            raise ValueError("sample_rate must be 16000 after browser resampling")
        for index, frame in enumerate(self.bands):
            if len(frame) != 16:
                raise ValueError(f"bands[{index}] must have 16 values")
        for value in self.rms:
            if not 0.0 <= value <= 1.0:
                raise ValueError("rms values must be within [0, 1]")
        for value in self.f0:
            if not 0.0 <= value <= 1200.0:
                raise ValueError("f0 values must be within [0, 1200]")
        for frame in self.bands:
            for value in frame:
                if not 0.0 <= value <= 1.0:
                    raise ValueError("band shares must be within [0, 1]")
        return self


class SpeakingAttemptIn(BaseModel):
    session_id: UUID
    client_attempt_id: str = Field(min_length=8, max_length=80)
    anonymous_id: UUID | None = None
    target_unit_id: UUID
    direction: Direction = "forward"
    playback_rate: float = Field(default=1.0, ge=0.25, le=2.0)
    duration_ms: int = Field(ge=300, le=20000)
    rubric_version: str = Field(default="speech-1.0", min_length=1, max_length=32)
    retention: Retention = "ephemeral"
    experiment_id: str | None = Field(default=None, max_length=120)
    variant: str | None = Field(default=None, max_length=120)
    client_meta: dict = Field(default_factory=dict)
    features: VoiceFeaturesIn

    @model_validator(mode="after")
    def validate_duration(self) -> SpeakingAttemptIn:
        if abs(self.duration_ms - self.features.duration_ms) > 500:
            raise ValueError("duration_ms must match features.duration_ms")
        if self.direction == "reverse" and self.playback_rate > 1.0:
            raise ValueError("reverse playback_rate cannot exceed 1.0")
        return self


class DimensionScoreOut(BaseModel):
    dimension: Dimension
    score: float
    weight: float
    confidence: float
    evidence: dict


class FeedbackOut(BaseModel):
    id: UUID
    dimension: Dimension
    severity: str
    start_ms: int | None
    end_ms: int | None
    token_ref: str | None
    message_key: str
    params: dict
    suggestion: str
    status: str


class WordHeatOut(BaseModel):
    text: str
    start_ms: int
    end_ms: int
    score: float


class ComparePointOut(BaseModel):
    t: float
    ref_rms: float
    user_rms: float
    ref_f0: float
    user_f0: float


class CompareOut(BaseModel):
    points: list[ComparePointOut]


class AttemptOut(BaseModel):
    id: UUID
    session_id: UUID
    client_attempt_id: str
    target_id: UUID
    target_unit_id: UUID
    direction: Direction
    playback_rate: float
    duration_ms: int
    status: str
    rubric_version: str
    model_version: str
    feature_version: str
    feedback_version: str
    overall: float | None
    confidence: float | None
    low_confidence: bool
    scores: list[DimensionScoreOut]
    feedback: list[FeedbackOut]
    feedback_due: bool
    feedback_hold_message: str | None
    next_feedback_in: int
    attempts_in_session: int
    word_heatmap: list[WordHeatOut]
    compare: CompareOut
    retention: Retention
    audio_saved: bool
    duplicate: bool
    created_at: datetime


class AttemptSummaryOut(BaseModel):
    id: UUID
    direction: Direction
    playback_rate: float
    duration_ms: int
    overall: float | None
    confidence: float | None
    low_confidence: bool
    feedback_due: bool
    retention: Retention
    created_at: datetime


class AttemptHistoryOut(BaseModel):
    target_unit_id: UUID
    count: int
    items: list[AttemptSummaryOut]


class AttemptActionIn(BaseModel):
    client_action_id: str = Field(min_length=8, max_length=80)
    action: Literal["retry", "accept", "dismiss", "skip", "self_rate", "compare_open"]
    feedback_id: UUID | None = None
    self_rating: int | None = Field(default=None, ge=1, le=5)
    new_attempt_id: UUID | None = None
    metadata: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_action(self) -> AttemptActionIn:
        if self.action == "self_rate" and self.self_rating is None:
            raise ValueError("self_rate requires self_rating")
        if self.action != "self_rate" and self.self_rating is not None:
            raise ValueError("self_rating is only valid for self_rate")
        return self


class AttemptActionOut(BaseModel):
    id: UUID
    attempt_id: UUID
    feedback_id: UUID | None
    action: str
    self_rating: int | None
    new_attempt_id: UUID | None
    client_action_id: str
    duplicate: bool
    created_at: datetime


class AudioUploadOut(BaseModel):
    attempt_id: UUID
    audio_asset_id: UUID
    retention: Retention
    bytes: int


SpeakingEventType = Literal[
    "speaking_practice_open",
    "speaking_target_select",
    "speaking_direction_change",
    "speaking_record_start",
    "speaking_record_stop",
    "speaking_attempt_scored",
    "speaking_self_assess",
    "speaking_compare_open",
    "speaking_feedback_action",
]


class SpeakingEventIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=80)
    event_type: SpeakingEventType
    schema_version: str = Field(default="1.0", min_length=1, max_length=16)
    client_ts: datetime | None = None
    experiment_id: str | None = Field(default=None, max_length=120)
    variant: str | None = Field(default=None, max_length=120)
    content_item_id: str | None = Field(default=None, max_length=120)
    annotation_id: str | None = Field(default=None, max_length=120)
    model_version: str | None = Field(default=None, max_length=120)
    payload: dict = Field(default_factory=dict)

    @field_validator("schema_version")
    @classmethod
    def _known_schema(cls, value: str) -> str:
        if value not in {"1.0", "2.0"}:
            raise ValueError("schema_version must be 1.0 or 2.0")
        return value

    @model_validator(mode="after")
    def _v2_requires_client_ts(self) -> SpeakingEventIn:
        if self.schema_version == "2.0" and self.client_ts is None:
            raise ValueError("client_ts is required for event schema 2.0")
        return self


class SpeakingEventBatchIn(BaseModel):
    session_id: UUID
    anonymous_id: UUID | None = None
    events: list[SpeakingEventIn] = Field(min_length=1, max_length=50)


class SpeakingEventBatchOut(BaseModel):
    accepted: int
    duplicates: int
    event_ids: list[UUID]
