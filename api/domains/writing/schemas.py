"""Pydantic contract for the writing studio MVP."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

WritingGenre = Literal[
    "personal_narrative",
    "work",
    "story",
    "diary",
    "topic_response",
    "retell",
]
GenerationGenre = Literal["personal_narrative", "work", "story", "diary", "topic_response"]
WritingDifficulty = Literal["word", "short", "paragraph", "full"]
SourceModule = Literal["listening", "reading", "speaking"]
ItemType = Literal["word", "chunk", "sentence"]
SessionStatus = Literal["active", "completed", "abandoned"]
FeedbackStatus = Literal["active", "accepted", "dismissed"]


class TargetItem(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    example: str | None = Field(default=None, max_length=1000)
    source_module: SourceModule | None = None
    content_item_id: str | None = Field(default=None, max_length=120)
    anchor_id: str | None = Field(default=None, max_length=120)
    item_type: ItemType | None = None


class WritingPromptOut(BaseModel):
    id: UUID
    title: str
    prompt: str
    genre: str
    level: str | None
    source_segment_id: UUID | None
    rubric: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    difficulty: WritingDifficulty | None = None
    goal: str | None = None
    interests: list[str] = Field(default_factory=list)
    target_items: list[TargetItem] = Field(default_factory=list)
    instructions_zh: str | None = None
    source: str = "seed"
    generator_version: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PromptGenerateIn(BaseModel):
    genre: GenerationGenre = "personal_narrative"
    difficulty: WritingDifficulty = "paragraph"
    goal: str | None = Field(default=None, max_length=200)
    interests: list[str] = Field(default_factory=list, max_length=10)
    level: Literal["A1", "A2", "B1", "B2", "C1", "C2"] = "B1"
    target_items: list[TargetItem] = Field(default_factory=list, max_length=12)
    anonymous_id: UUID | None = None


class LearnedItemOut(BaseModel):
    source_module: SourceModule
    content_item_id: str
    source_id: str
    anchor_id: str
    item_type: ItemType
    text: str
    normalized: str
    example: str | None = None
    source_title: str | None = None
    ordinal: int | None = None
    start_ms: int | None = None
    end_ms: int | None = None
    anchor: dict[str, Any] = Field(default_factory=dict)


class LearnedItemListOut(BaseModel):
    total: int
    items: list[LearnedItemOut]


class WritingSessionCreate(BaseModel):
    prompt_id: UUID
    anonymous_id: UUID | None = None
    client_session_id: str | None = Field(default=None, min_length=8, max_length=120)
    goal: str | None = Field(default=None, max_length=200)
    interests: list[str] = Field(default_factory=list, max_length=10)


class WritingSessionPatch(BaseModel):
    status: SessionStatus | None = None
    goal: str | None = Field(default=None, max_length=200)
    interests: list[str] | None = Field(default=None, max_length=10)


class WritingSessionOut(BaseModel):
    id: UUID
    prompt_id: UUID
    content_item_id: str | None = None
    goal: str | None = None
    interests: list[str] = Field(default_factory=list)
    status: SessionStatus
    started_at: datetime
    last_active_at: datetime
    ended_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DraftOut(BaseModel):
    id: UUID
    session_id: UUID
    prompt_id: UUID
    version: int
    content: str
    word_count: int
    status: Literal["draft", "submitted", "archived"]
    metrics: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class RevisionOut(BaseModel):
    id: UUID
    draft_id: UUID
    version: int
    content: str
    word_count: int
    diff: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)
    note: str | None = None
    created_at: datetime


class AttemptOut(BaseModel):
    id: UUID
    session_id: UUID
    prompt_id: UUID
    draft_id: UUID
    revision_id: UUID
    metric_version: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    target_coverage: float | None = None
    created_at: datetime


class FeedbackOut(BaseModel):
    id: UUID
    attempt_id: UUID
    draft_id: UUID
    code: str
    severity: Literal["info", "warn"]
    message: str
    suggestion: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    metric: str | None = None
    status: FeedbackStatus
    created_at: datetime
    responded_at: datetime | None = None


class UsageItemOut(BaseModel):
    id: UUID
    source_module: SourceModule
    content_item_id: str
    anchor_id: str
    item_type: ItemType
    text: str
    normalized: str
    used: bool
    count: int
    attempt_id: UUID | None = None
    created_at: datetime


class TargetProgressOut(BaseModel):
    text: str
    item_type: ItemType | None = None
    source_module: SourceModule | None = None
    present: bool


class UsageSummaryOut(BaseModel):
    inserted_items: int
    used_items: int
    reuse_rate: float | None = None
    target_coverage: float | None = None
    by_module: dict[str, dict[str, int]] = Field(default_factory=dict)
    targets: list[TargetProgressOut] = Field(default_factory=list)


class UsageListOut(BaseModel):
    summary: UsageSummaryOut
    items: list[UsageItemOut] = Field(default_factory=list)


class TrendPointOut(BaseModel):
    attempt_id: UUID
    revision_id: UUID
    version: int
    created_at: datetime
    word_count: int
    native_ratio: float | None = None
    ttr: float | None = None
    msttr: float | None = None
    avg_sentence_length: float | None = None
    target_coverage: float | None = None


class WritingSessionPanelOut(BaseModel):
    session: WritingSessionOut
    prompt: WritingPromptOut
    draft: DraftOut
    latest_revision: RevisionOut | None = None
    revisions: list[RevisionOut] = Field(default_factory=list)
    attempts: list[AttemptOut] = Field(default_factory=list)
    feedback: list[FeedbackOut] = Field(default_factory=list)
    usage: UsageSummaryOut
    trend: list[TrendPointOut] = Field(default_factory=list)


class DraftSaveIn(BaseModel):
    content: str = Field(max_length=20000)
    note: str | None = Field(default=None, max_length=500)
    anonymous_id: UUID | None = None
    client_event_id: str | None = Field(default=None, min_length=8, max_length=80)


class DraftSaveOut(BaseModel):
    draft: DraftOut
    revision: RevisionOut | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    usage: UsageSummaryOut


class EvaluateIn(BaseModel):
    revision_id: UUID | None = None
    anonymous_id: UUID | None = None
    client_event_id: str | None = Field(default=None, min_length=8, max_length=80)


class EvaluateOut(BaseModel):
    attempt: AttemptOut
    feedback: list[FeedbackOut] = Field(default_factory=list)
    usage: UsageSummaryOut
    metrics: dict[str, Any] = Field(default_factory=dict)


class ItemUsageIn(BaseModel):
    source_module: SourceModule
    content_item_id: str = Field(min_length=1, max_length=120)
    anchor_id: str = Field(min_length=1, max_length=120)
    item_type: ItemType
    text: str = Field(min_length=1, max_length=1000)
    normalized: str | None = Field(default=None, max_length=1000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    anonymous_id: UUID | None = None
    client_event_id: str | None = Field(default=None, min_length=8, max_length=80)


class ItemUsageRecordOut(BaseModel):
    item: UsageItemOut
    summary: UsageSummaryOut


class FeedbackPatchIn(BaseModel):
    action: Literal["accept", "dismiss"]
    anonymous_id: UUID | None = None
    client_event_id: str | None = Field(default=None, min_length=8, max_length=80)


WritingEventType = Literal[
    "session_open",
    "session_end",
    "prompt_generate",
    "prompt_select",
    "item_insert",
    "draft_save",
    "revision_save",
    "evaluate",
    "feedback_action",
    "source_jump",
    "metric_view",
]


class WritingEventIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=80)
    event_type: WritingEventType
    content_item_id: str | None = Field(default=None, max_length=120)
    annotation_id: str | None = Field(default=None, max_length=120)
    prompt_id: UUID | None = None
    draft_id: UUID | None = None
    metric_version: str | None = Field(default=None, max_length=80)
    payload: dict[str, Any] = Field(default_factory=dict)


class WritingEventBatchIn(BaseModel):
    anonymous_id: UUID | None = None
    events: list[WritingEventIn] = Field(min_length=1, max_length=50)


class WritingEventBatchOut(BaseModel):
    accepted: int
    duplicates: int
    event_ids: list[UUID]
