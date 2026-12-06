"""Pydantic contract for the multi-language foundation."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

LanguageStatus = Literal["active", "stub"]
CapabilityLevel = Literal["full", "partial", "minimal", "stub", "none"]
Proficiency = Literal[
    "beginner", "elementary", "intermediate", "upper_intermediate", "advanced", "native"
]
LearnerRole = Literal["base", "target"]
SwitchRole = Literal["ui", "base", "target", "explanation", "content"]
ContentType = Literal[
    "material",
    "segment",
    "lexeme",
    "phrase",
    "transcript",
    "reading_document",
    "writing_prompt",
    "speaking_segment",
]
OwnerType = Literal["user", "anonymous", "default"]


class CapabilityClaim(BaseModel):
    level: CapabilityLevel = "stub"
    notes: str | None = None
    version: str | None = None


class LanguageEntryOut(BaseModel):
    code: str
    name: str
    native_name: str
    script: str
    direction: str
    version: str
    status: LanguageStatus
    fallback: str | None
    capabilities: dict[str, CapabilityClaim] = Field(default_factory=dict)
    is_default: bool = False
    ui_key_count: int = 0
    content_count: int = 0
    adapter_count: int = 0


class CapabilityResolutionOut(BaseModel):
    capability: str
    declared_level: CapabilityLevel
    resolved: bool
    resolved_language: str | None
    effective_level: CapabilityLevel | None
    version: str | None
    fallback: bool


class LanguagePackOut(LanguageEntryOut):
    chain: list[str] = Field(default_factory=list)
    resolved: dict[str, CapabilityResolutionOut] = Field(default_factory=dict)


class LanguageRegistryOut(BaseModel):
    default_language: str
    fallback_order: list[str]
    capabilities: list[str]
    languages: list[LanguageEntryOut]


class UiResolveOut(BaseModel):
    language: str
    base_language: str
    chain: list[str]
    version: str
    status: LanguageStatus
    messages: dict[str, str] = Field(default_factory=dict)
    key_sources: dict[str, str] = Field(default_factory=dict)
    fallback_count: int = 0
    missing_keys: list[str] = Field(default_factory=list)
    key_count: int = 0


class MissingKeyIn(BaseModel):
    key: str = Field(min_length=1, max_length=160)
    language: str = Field(min_length=2, max_length=20)
    base_language: str | None = Field(default=None, max_length=20)
    surface: str | None = Field(default=None, max_length=80)
    anonymous_id: UUID | None = None
    client_event_id: str | None = Field(default=None, min_length=8, max_length=80)


class MissingKeyOut(BaseModel):
    recorded: bool
    key: str
    language: str


class LearnerLanguageIn(BaseModel):
    language: str = Field(min_length=2, max_length=20)
    proficiency: Proficiency | None = None
    is_primary: bool = False


class LearnerLanguageOut(BaseModel):
    language: str
    name: str
    native_name: str
    role: LearnerRole
    proficiency: Proficiency
    is_primary: bool
    status: LanguageStatus
    since: datetime


class LanguageSettingsUpdateIn(BaseModel):
    anonymous_id: UUID | None = None
    ui_language: str | None = Field(default=None, min_length=2, max_length=20)
    base_languages: list[LearnerLanguageIn] | None = Field(default=None, max_length=8)
    target_languages: list[LearnerLanguageIn] | None = Field(default=None, max_length=8)
    explanation_language: str | None = Field(default=None, min_length=2, max_length=20)
    content_language: str | None = Field(default=None, min_length=2, max_length=20)
    client_event_id: str | None = Field(default=None, min_length=8, max_length=80)


class LanguageSwitchIn(BaseModel):
    role: SwitchRole
    language: str = Field(min_length=2, max_length=20)
    anonymous_id: UUID | None = None
    client_event_id: str | None = Field(default=None, min_length=8, max_length=80)


class LanguageSettingsOut(BaseModel):
    owner_type: OwnerType
    persisted: bool
    ui_language: str
    base_language: str
    target_language: str
    explanation_language: str
    content_language: str
    base_languages: list[LearnerLanguageOut] = Field(default_factory=list)
    target_languages: list[LearnerLanguageOut] = Field(default_factory=list)
    fallback_chain: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class ContentTagOut(BaseModel):
    content_type: ContentType
    content_id: str
    language: str
    is_primary: bool
    title: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class LanguageContentOut(BaseModel):
    language: str
    content_type: ContentType | None = None
    total: int
    counts: dict[str, int] = Field(default_factory=dict)
    items: list[ContentTagOut] = Field(default_factory=list)


class AssessmentAdapterOut(BaseModel):
    language: str
    adapter_key: str
    version: str
    status: Literal["active", "stub"]
    capabilities: list[str] = Field(default_factory=list)
    description: str | None = None
