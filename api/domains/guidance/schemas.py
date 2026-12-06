"""Pydantic contract for the guidance domain (stage 5 MVP)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

GuidanceModule = Literal["listening", "reading", "speaking"]
GuidanceLanguage = Literal["zh", "en"]
AnchorType = Literal["sentence", "word", "chunk", "token", "phenomenon", "unit"]
KnowledgeType = Literal["word", "chunk", "grammar", "phenomenon", "structure"]
Confidence = Literal["high", "medium", "low", "uncertain"]
MessageIntent = Literal["ask", "map", "explain", "research"]
HintAction = Literal["accept", "ignore", "later", "dismiss"]
SignalKind = Literal["replay", "pause", "low_score", "skip"]


class AnchorIn(BaseModel):
    type: AnchorType = "sentence"
    id: str | None = Field(default=None, max_length=120)
    text: str | None = Field(default=None, max_length=1000)
    sentence_id: str | None = Field(default=None, max_length=120)
    ordinal: int | None = Field(default=None, ge=0)
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    annotation_id: str | None = Field(default=None, max_length=120)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("end_ms")
    @classmethod
    def _end_after_start(cls, value: int | None, info) -> int | None:
        start = info.data.get("start_ms")
        if value is not None and start is not None and value <= start:
            raise ValueError("end_ms must be greater than start_ms")
        return value


class LearnerContext(BaseModel):
    goal: str | None = Field(default=None, max_length=200)
    interests: list[str] = Field(default_factory=list, max_length=10)
    level: str | None = Field(default=None, max_length=20)


class LastAttemptIn(BaseModel):
    attempt_id: str | None = Field(default=None, max_length=120)
    score: float | None = Field(default=None, ge=0, le=100)
    confidence: float | None = Field(default=None, ge=0, le=1)
    dimension: str | None = Field(default=None, max_length=40)
    feedback: str | None = Field(default=None, max_length=500)


class SessionCreate(BaseModel):
    module_id: GuidanceModule
    content_item_id: str = Field(min_length=1, max_length=120)
    anchor: AnchorIn | None = None
    layer: str | None = Field(default=None, max_length=40)
    fold_state: dict[str, Any] = Field(default_factory=dict)
    last_attempt: LastAttemptIn | None = None
    learner: LearnerContext | None = None
    language: GuidanceLanguage = "zh"
    client_session_id: str | None = Field(default=None, min_length=8, max_length=120)
    anonymous_id: UUID | None = None


class SessionPatch(BaseModel):
    language: GuidanceLanguage | None = None
    hints_enabled: bool | None = None
    anchor: AnchorIn | None = None
    layer: str | None = Field(default=None, max_length=40)
    fold_state: dict[str, Any] | None = None
    last_attempt: LastAttemptIn | None = None
    learner: LearnerContext | None = None


class SessionOut(BaseModel):
    id: UUID
    module_id: GuidanceModule
    content_item_id: str
    language: GuidanceLanguage
    context: dict[str, Any]
    context_hash: str
    hints_enabled: bool
    status: Literal["active", "ended"]
    last_active_at: datetime
    created_at: datetime


class MapSectionOut(BaseModel):
    label: str
    kind: Literal["opening", "qa", "closing", "focus", "practice", "attempt"]
    ordinal_start: int
    ordinal_end: int
    start_ms: int
    end_ms: int
    summary: str
    key_points: list[str] = Field(default_factory=list)
    question: str | None = None


class GlobalMapOut(BaseModel):
    language: GuidanceLanguage
    title: str
    overview: str
    duration_ms: int
    sentence_count: int
    sections: list[MapSectionOut]
    questions: list[str] = Field(default_factory=list)
    source: Literal["reading", "listening", "speaking"]


class AnchorExplanationOut(BaseModel):
    language: GuidanceLanguage
    anchor_type: AnchorType
    text: str
    what: str
    why: str
    action: str
    sentence_ordinal: int | None = None
    start_ms: int | None = None
    end_ms: int | None = None
    knowledge_entry_id: UUID | None = None
    confidence: Confidence | None = None


class KnowledgeCardOut(BaseModel):
    id: UUID
    term: str
    type: KnowledgeType
    language: str
    pronunciation: str | None = None
    definition: str
    morphology: dict[str, Any] = Field(default_factory=dict)
    word_family: list[str] = Field(default_factory=list)
    etymology: dict[str, Any] = Field(default_factory=dict)
    synonyms: list[str] = Field(default_factory=list)
    antonyms: list[str] = Field(default_factory=list)
    register_culture: dict[str, Any] = Field(default_factory=dict)
    usage_examples: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    confidence: Confidence
    evidence: list[dict[str, Any]] = Field(default_factory=list)


class KnowledgeEntryOut(KnowledgeCardOut):
    definitions: list[dict[str, Any]] = Field(default_factory=list)
    notes: str | None = None


class HintOut(BaseModel):
    id: UUID
    session_id: UUID
    kind: Literal["replay", "pause", "low_score", "skip", "confusion"]
    trigger: Literal["user", "proactive"]
    prompt: str
    anchor: dict[str, Any] = Field(default_factory=dict)
    actions: list[str] = Field(default_factory=list)
    status: Literal["shown", "accepted", "ignored", "later", "dismissed"]
    dedupe_key: str
    knowledge_entry_id: UUID | None = None
    confidence: Confidence | None = None
    created_at: datetime
    responded_at: datetime | None = None


class MessageIn(BaseModel):
    client_message_id: str = Field(min_length=8, max_length=120)
    intent: MessageIntent
    question: str | None = Field(default=None, max_length=1000)
    anchor: AnchorIn | None = None
    language: GuidanceLanguage | None = None


class MessageOut(BaseModel):
    id: UUID
    role: Literal["user", "assistant", "system"]
    intent: str
    content: str
    language: GuidanceLanguage
    anchor: dict[str, Any] = Field(default_factory=dict)
    knowledge_entry_id: UUID | None = None
    created_at: datetime


class MessageExchangeOut(BaseModel):
    session: SessionOut
    messages: list[MessageOut]
    reply: MessageOut
    global_map: GlobalMapOut
    explanation: AnchorExplanationOut
    research: list[KnowledgeCardOut]


class SessionPanelOut(BaseModel):
    session: SessionOut
    context: dict[str, Any]
    global_map: GlobalMapOut
    explanation: AnchorExplanationOut
    research: list[KnowledgeCardOut]
    hints: list[HintOut] = Field(default_factory=list)
    messages: list[MessageOut] = Field(default_factory=list)


class SignalIn(BaseModel):
    kind: SignalKind
    value: float = Field(default=1, ge=0)
    at_ms: int | None = Field(default=None, ge=0)


class HintEvaluateIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=80)
    signals: list[SignalIn] = Field(min_length=1, max_length=8)
    anchor: AnchorIn | None = None
    language: GuidanceLanguage | None = None


class HintEvaluateOut(BaseModel):
    hint: HintOut | None = None
    reason: Literal["created", "existing", "cooldown", "disabled", "below_threshold", "dismissed"]
    cooldown_seconds: int


class HintPatchIn(BaseModel):
    action: HintAction


class FeedbackIn(BaseModel):
    rating: Literal["useful", "not_useful"]
    message_id: UUID | None = None
    hint_id: UUID | None = None
    knowledge_entry_id: UUID | None = None
    reason: str | None = Field(default=None, max_length=500)


class FeedbackOut(BaseModel):
    id: UUID
    session_id: UUID
    rating: Literal["useful", "not_useful"]
    created_at: datetime


class GuidanceEventIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=80)
    event_type: Literal[
        "session_open",
        "session_close",
        "message_user",
        "message_assistant",
        "hint_shown",
        "hint_action",
        "feedback",
        "knowledge_open",
        "language_switch",
        "tab_view",
        "anchor_open",
        "ask_submit",
    ]
    content_item_id: str | None = Field(default=None, max_length=120)
    annotation_id: str | None = Field(default=None, max_length=120)
    trigger: Literal["user", "proactive"] = "user"
    knowledge_entry_id: UUID | None = None
    confidence: Confidence | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class GuidanceEventBatchIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=80)
    anonymous_id: UUID | None = None
    events: list[GuidanceEventIn] = Field(min_length=1, max_length=100)


class GuidanceEventBatchOut(BaseModel):
    accepted: int
    duplicates: int
    event_ids: list[UUID]


class KnowledgeListOut(BaseModel):
    total: int
    items: list[KnowledgeEntryOut]


class HintListOut(BaseModel):
    items: list[HintOut]
