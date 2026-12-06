"""Versioned language-pack skeletons for English and Chinese.

The registry is deliberately data-driven: modules ask for a capability and get
the resolved pack version (or an explicit unsupported result). No module should
branch on a hard-coded language tag.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

CAPABILITIES = (
    "tokenization",
    "phonology",
    "morphology",
    "syntax",
    "prosody",
    "assessment",
    "ui",
)


@dataclass(frozen=True)
class LanguagePack:
    tag: str
    name: str
    native_name: str
    script: str
    direction: str
    version: str
    fallback: str
    capabilities: frozenset[str]
    messages: Mapping[str, str] = field(default_factory=dict)


EN = LanguagePack(
    tag="en",
    name="English",
    native_name="English",
    script="Latn",
    direction="ltr",
    version="1.0.0",
    fallback="en",
    capabilities=frozenset(CAPABILITIES),
    messages={
        "app.title": "LangLab",
        "subtitle.fold": "Fold",
        "subtitle.expand": "Expand",
        "subtitle.layer.tone": "Pitch",
        "subtitle.layer.stress": "Stress",
        "subtitle.layer.pause": "Pause",
        "subtitle.layer.filler": "Filler",
        "subtitle.layer.repair": "Repair",
        "subtitle.layer.linking": "Linking",
        "subtitle.layer.syntax": "Syntax",
        "reading.mode.faithful": "Faithful",
        "reading.mode.clean": "Clean",
        "reading.mode.rewritten": "Written rewrite",
    },
)

ZH = LanguagePack(
    tag="zh",
    name="Chinese",
    native_name="中文",
    script="Hans",
    direction="ltr",
    version="1.0.0",
    fallback="en",
    capabilities=frozenset({"tokenization", "morphology", "syntax", "ui"}),
    messages={
        "app.title": "LangLab 语言实验室",
        "subtitle.fold": "折叠",
        "subtitle.expand": "展开",
        "subtitle.layer.tone": "语调",
        "subtitle.layer.stress": "重音",
        "subtitle.layer.pause": "停顿",
        "subtitle.layer.filler": "填充词",
        "subtitle.layer.repair": "修正",
        "subtitle.layer.linking": "连读弱读",
        "subtitle.layer.syntax": "句法层级",
        "reading.mode.faithful": "忠实",
        "reading.mode.clean": "清洗",
        "reading.mode.rewritten": "书面改写",
    },
)


class UnsupportedLanguage(LookupError):
    def __init__(self, tag: str, capability: str) -> None:
        super().__init__(f"{tag} does not support {capability}")
        self.tag = tag
        self.capability = capability


class LanguagePackRegistry:
    def __init__(self, packs: tuple[LanguagePack, ...] = (EN, ZH)) -> None:
        self._packs = {pack.tag: pack for pack in packs}

    def tags(self) -> list[str]:
        return sorted(self._packs)

    def get(self, tag: str) -> LanguagePack | None:
        return self._packs.get(tag)

    def base_tags(self, tag: str) -> list[str]:
        tags = [tag]
        current = tag
        while "-" in current:
            current = current.rsplit("-", 1)[0]
            tags.append(current)
        return tags

    def resolve(self, tag: str, capability: str) -> dict[str, Any]:
        if capability not in CAPABILITIES:
            raise ValueError(f"unknown language capability: {capability}")
        for candidate in self.base_tags(tag):
            pack = self._packs.get(candidate)
            if pack and capability in pack.capabilities:
                return {
                    "supported": True,
                    "requested_tag": tag,
                    "resolved_tag": candidate,
                    "version": pack.version,
                    "fallback": candidate != tag,
                    "capability": capability,
                }
        fallback = self._packs.get("en")
        if fallback and capability in fallback.capabilities:
            return {
                "supported": True,
                "requested_tag": tag,
                "resolved_tag": fallback.tag,
                "version": fallback.version,
                "fallback": True,
                "capability": capability,
            }
        return {
            "supported": False,
            "requested_tag": tag,
            "resolved_tag": None,
            "version": None,
            "fallback": False,
            "capability": capability,
        }

    def list_languages(self) -> list[dict[str, Any]]:
        return [
            {
                "tag": pack.tag,
                "name": pack.name,
                "native_name": pack.native_name,
                "script": pack.script,
                "direction": pack.direction,
                "version": pack.version,
                "fallback": pack.fallback,
                "capabilities": sorted(pack.capabilities),
            }
            for pack in sorted(self._packs.values(), key=lambda item: item.tag)
        ]

    def manifest(self, tag: str) -> dict[str, Any] | None:
        pack = self._packs.get(tag)
        if pack is None:
            return None
        return {
            "tag": pack.tag,
            "name": pack.name,
            "native_name": pack.native_name,
            "script": pack.script,
            "direction": pack.direction,
            "version": pack.version,
            "fallback": pack.fallback,
            "capabilities": sorted(pack.capabilities),
            "resolved": {capability: self.resolve(tag, capability) for capability in CAPABILITIES},
        }

    def messages(self, tag: str) -> Mapping[str, str]:
        for candidate in self.base_tags(tag):
            pack = self._packs.get(candidate)
            if pack:
                return pack.messages
        return EN.messages


language_packs = LanguagePackRegistry()
