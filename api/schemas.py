"""Pydantic response/request models for the LangLab data API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class HealthOut(BaseModel):
    status: str
    database: str
    schema_version: str
    tables: int
    views: int
    schemas: int
    extensions: dict[str, str]
    latency_ms: float


class VideoSummary(BaseModel):
    id: UUID
    platform: str
    external_id: str
    url: str
    title: str
    language: str
    duration_seconds: float | None
    channel_name: str | None
    topics: list[str]
    selection_reason: str | None
    license_status: str
    retention_policy: str
    availability_status: str
    segment_count: int
    asset_count: int


class TopicOut(BaseModel):
    slug: str
    name_en: str
    name_zh: str
    relevance: float


class SegmentBrief(BaseModel):
    id: UUID
    idx: int
    title: str | None
    summary: str | None
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    status: str


class AssetOut(BaseModel):
    id: UUID
    asset_type: str
    object_key: str
    uri: str
    sha256: str
    bytes: int
    mime_type: str | None
    width: int | None
    height: int | None
    duration_seconds: float | None
    metadata: dict


class SelectionOut(BaseModel):
    reason: str
    status: str
    selected_at: datetime


class DiscoveryOut(BaseModel):
    id: UUID
    query_type: str
    query_text: str
    filters: dict
    created_at: datetime


class VideoDetail(VideoSummary):
    description: str | None
    channel_url: str | None
    license_note: str | None
    metadata: dict
    first_seen_at: datetime
    last_checked_at: datetime | None
    topic_details: list[TopicOut]
    segments: list[SegmentBrief]
    assets: list[AssetOut]
    selection: SelectionOut | None
    discovery: DiscoveryOut | None


class SpeakerOut(BaseModel):
    id: UUID
    label: str
    display_name: str
    role: str
    color: str | None
    word_count: int


class SubtitleOut(BaseModel):
    id: UUID
    kind: str
    format: str
    language: str
    version: str
    cue_count: int | None
    word_count: int | None
    is_authoritative: bool
    source_path: str | None
    content_sha256: str | None


class SegmentDetail(BaseModel):
    id: UUID
    video_source_id: UUID
    video_title: str
    video_url: str
    idx: int
    title: str | None
    summary: str | None
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    status: str
    metadata: dict
    stats: dict
    speakers: list[SpeakerOut]
    subtitle_versions: list[SubtitleOut]
    assets: list[AssetOut]


class WordBrief(BaseModel):
    id: UUID
    lemma: str
    normalized: str
    display_form: str | None


class CueWordOut(BaseModel):
    id: UUID
    idx: int
    surface: str
    start_seconds: float
    end_seconds: float
    confidence: float | None
    is_uncertain: bool
    correction_note: str | None
    uncertainty_note: str | None
    word: WordBrief


class CueOut(BaseModel):
    id: UUID
    idx: int
    speaker_id: UUID
    speaker: str
    start_seconds: float
    end_seconds: float
    text: str
    word_count: int
    confidence_avg: float | None
    is_uncertain: bool
    words: list[CueWordOut]


class CuePage(BaseModel):
    segment_id: UUID
    total: int
    limit: int
    offset: int
    items: list[CueOut]


class SenseOut(BaseModel):
    id: UUID
    sense_no: int
    definition: str
    definition_zh: str | None
    example: str | None
    source: str
    review_status: str


class NoteOut(BaseModel):
    id: UUID
    note_type: str
    title: str | None
    body: str
    source: str
    review_status: str
    visibility: str


class OccurrenceOut(BaseModel):
    id: UUID
    surface: str
    start_seconds: float
    end_seconds: float
    confidence: float | None
    is_uncertain: bool
    correction_note: str | None
    uncertainty_note: str | None
    segment_id: UUID
    segment_idx: int
    video_id: UUID
    video_title: str
    utterance_id: UUID
    utterance_idx: int
    utterance_text: str
    speaker: str


class WordDetail(BaseModel):
    id: UUID
    language: str
    lemma: str
    normalized: str
    display_form: str | None
    part_of_speech: str | None
    frequency: int
    occurrence_count: int
    morphology: dict
    relations: dict
    metadata: dict
    senses: list[SenseOut]
    notes: list[NoteOut]
    occurrences: list[OccurrenceOut]


class SearchItem(BaseModel):
    utterance_id: UUID
    segment_id: UUID
    video_id: UUID
    video_title: str
    utterance_idx: int
    start_seconds: float
    end_seconds: float
    speaker: str
    text: str
    snippet: str
    rank: float


class SearchPage(BaseModel):
    query: str
    total: int
    limit: int
    offset: int
    items: list[SearchItem]


class StatsOut(BaseModel):
    database: str
    schema_version: str
    tables: int
    views: int
    schemas: int
    extensions: dict[str, str]
    db_size_bytes: int
    videos: int
    segments: int
    utterances: int
    words: int
    word_occurrences: int
    distinct_segment_words: int
    speakers: int
    pauses: int
    media_assets: int
    media_asset_bytes: int
    subtitle_versions: int
    phrases: int
    grammar_patterns: int
    users: int
    learning_goals: int
    practice_sessions: int
    practice_events: int
    mastery_states: int
    point_ledger_entries: int
    points_total: int
    embeddings: int
    generated_at: datetime


class PracticeSessionCreate(BaseModel):
    mode: Literal["dictation", "shadowing", "quiz", "review", "pronunciation"]
    segment_id: UUID | None = None
    details: dict = Field(default_factory=dict)


class PracticeSessionOut(BaseModel):
    id: UUID
    user_id: UUID
    segment_id: UUID | None
    mode: str
    status: str
    started_at: datetime


class PracticeEventCreate(BaseModel):
    seq: int = Field(ge=1)
    event_type: Literal[
        "word_attempt", "phrase_attempt", "grammar_attempt", "pronunciation", "review", "hint"
    ]
    word_id: UUID | None = None
    word_occurrence_id: UUID | None = None
    phrase_id: UUID | None = None
    grammar_pattern_id: UUID | None = None
    prompt: dict = Field(default_factory=dict)
    response: dict = Field(default_factory=dict)
    is_correct: bool | None = None
    score: float | None = Field(default=None, ge=0, le=100)
    latency_ms: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def at_most_one_target(self):
        targets = [self.word_id, self.word_occurrence_id, self.phrase_id, self.grammar_pattern_id]
        if sum(value is not None for value in targets) > 1:
            raise ValueError("at most one of word_id, word_occurrence_id, phrase_id, grammar_pattern_id")
        return self


class PracticeEventOut(BaseModel):
    id: UUID
    session_id: UUID
    seq: int
    event_type: str
    created_at: datetime


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str
    details: Any | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorDetail
