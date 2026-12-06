"""Reading domain models: documents, three layers, folds, corrections, events."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from ...modules.subtitles.schemas import FoldGroup, RenderDocument

ReadingLayer = Literal["faithful", "clean", "written"]
ReadingLayerOrAll = Literal["faithful", "clean", "written", "all"]


class PassageOut(BaseModel):
    id: UUID
    segment_id: UUID | None
    title: str
    body: str
    language: str
    level: str | None
    source: str
    created_at: datetime


class ReadingMedia(BaseModel):
    kind: Literal["video", "audio"]
    video_url: str | None
    audio_url: str | None
    poster_url: str | None
    duration_seconds: float
    license_status: str | None
    license_note: str | None
    retention_policy: str | None
    demo_video: bool
    non_commercial_demo: bool = True


class LayerInfoOut(BaseModel):
    layer: ReadingLayer
    status: str
    source: str
    generator_version: str
    stats: dict[str, Any] = Field(default_factory=dict)


class DocumentSummaryOut(BaseModel):
    id: UUID
    segment_id: UUID
    passage_id: UUID | None
    transcript_id: UUID | None
    title: str
    language: str
    level: str | None
    status: str
    source_kind: str
    source_url: str | None
    license_status: str | None
    license_note: str | None
    generation_version: str
    sentence_count: int
    token_count: int
    fold_group_count: int
    paraphrase_count: int
    created_at: datetime
    updated_at: datetime


class DocumentDetailOut(DocumentSummaryOut):
    layers: list[LayerInfoOut] = Field(default_factory=list)
    media: ReadingMedia
    corrections_applied: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReadingFoldGroup(FoldGroup):
    parent_group_id: str | None = None
    level: str = "token"
    sentence_id: str | None = None
    sentence_ordinal: int | None = None
    start_ms: int = 0
    end_ms: int = 0
    expand_mode: str = "hide"


class ReadingRender(RenderDocument):
    layer: ReadingLayer
    generation_version: str
    corrections_applied: int = 0


class ParaphraseOut(BaseModel):
    id: UUID
    scope: Literal["word", "chunk", "sentence"]
    sentence_id: UUID
    start_token_id: UUID
    end_token_id: UUID
    source_text: str
    replacement_text: str
    rationale: str
    register_label: str = Field(alias="register")
    source: str
    confidence: float
    status: str
    version: str
    applied: bool


class ComparisonSentenceOut(BaseModel):
    ordinal: int
    sentence_id: UUID
    speaker: str
    start_ms: int
    end_ms: int
    faithful_text: str
    clean_text: str
    written_text: str
    paraphrases: list[ParaphraseOut] = Field(default_factory=list)


class ComparisonOut(BaseModel):
    document_id: UUID
    generation_version: str
    sentences: list[ComparisonSentenceOut]
    stats: dict[str, int] = Field(default_factory=dict)
    corrections_applied: int = 0


class CorrectionIn(BaseModel):
    layer: ReadingLayerOrAll
    target_type: Literal["token", "sentence", "fold_group", "paraphrase"]
    target_id: UUID
    field: str = Field(default="text", min_length=1, max_length=40)
    old_value: str | None = Field(default=None, max_length=2000)
    new_value: str = Field(max_length=2000)
    note: str | None = Field(default=None, max_length=500)


class CorrectionOut(BaseModel):
    id: UUID
    document_id: UUID
    layer: str
    target_type: str
    target_id: UUID
    field: str
    old_value: str | None
    new_value: str
    status: str
    note: str | None
    corrected_by: UUID | None
    created_at: datetime


ReadingEventType = Literal[
    "document_open",
    "layer_switch",
    "fold_toggle",
    "token_click",
    "seek",
    "comparison_open",
    "correction_submit",
    "session_end",
]


class ReadingEventIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=80)
    event_type: ReadingEventType
    content_item_id: str | None = Field(default=None, max_length=120)
    annotation_id: str | None = Field(default=None, max_length=120)
    layer: ReadingLayer | None = None
    fold_group_id: UUID | None = None
    sentence_id: UUID | None = None
    token_id: UUID | None = None
    position_ms: int | None = Field(default=None, ge=0)
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)
    client_ts: datetime | None = None

    @model_validator(mode="after")
    def check_range(self) -> ReadingEventIn:
        if self.start_ms is not None and self.end_ms is not None and self.end_ms <= self.start_ms:
            raise ValueError("end_ms must be greater than start_ms")
        return self


class ReadingEventBatchIn(BaseModel):
    session_id: UUID
    anonymous_id: UUID | None = None
    events: list[ReadingEventIn] = Field(min_length=1, max_length=100)


class ReadingEventBatchOut(BaseModel):
    document_id: UUID
    session_id: UUID
    accepted: int
    duplicates: int
    seqs: list[int]
