"""Data-only subtitle render contract (no HTML crosses the API boundary)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

RenderMode = Literal["faithful", "clean", "dual", "rewritten"]
SourceModule = Literal["listening", "reading", "speaking"]
Tone = Literal["neutral", "rise", "fall"]
Stress = Literal["none", "primary", "secondary"]
Linking = Literal["none", "connected", "weak"]
LayerId = Literal["tone", "stress", "pause", "filler", "repair", "linking", "syntax"]


class TokenAnchor(BaseModel):
    segment_id: UUID
    alignment_unit_id: UUID
    start_ms: int
    end_ms: int


class RenderToken(BaseModel):
    id: str
    ordinal: int
    sentence_id: str
    speaker: str
    text: str
    spoken_text: str | None = None
    clean_text: str | None = None
    written_text: str | None = None
    start_ms: int
    end_ms: int
    anchor: TokenAnchor
    tone: Tone = "neutral"
    stress: Stress = "none"
    pause_after_ms: int = 0
    flags: list[str] = Field(default_factory=list)
    linking: Linking = "none"
    syntax_depth: int = 0
    fold_group_id: str | None = None
    is_fold_leader: bool = False
    omitted: bool = False


class FoldGroup(BaseModel):
    id: str
    kind: str
    label: str
    default_collapsed: bool = False
    member_token_ids: list[str] = Field(default_factory=list)
    leader_token_id: str | None = None
    expanded_text: str | None = None


class RenderLayer(BaseModel):
    id: LayerId
    label: str
    enabled: bool = True


class RenderDocument(BaseModel):
    contract_version: Literal["1.0.0"] = "1.0.0"
    document_id: str
    source_module: SourceModule
    source_id: UUID
    language_tag: str = "en"
    script: str = "Latn"
    direction: Literal["ltr", "rtl"] = "ltr"
    mode: RenderMode = "faithful"
    layers: list[RenderLayer]
    tokens: list[RenderToken]
    fold_groups: list[FoldGroup] = Field(default_factory=list)
    stats: dict[str, int] = Field(default_factory=dict)


class RenderRequest(BaseModel):
    source_module: SourceModule = "listening"
    source_id: UUID
    mode: RenderMode = "faithful"
    layers: list[LayerId] | None = None


class SubtitleEventIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=80)
    event_type: Literal[
        "subtitle_fold",
        "subtitle_layer",
        "subtitle_anchor_click",
        "subtitle_mode",
    ]
    payload: dict = Field(default_factory=dict)
