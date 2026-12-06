"""Canonical module catalog for the v0.3 shell."""

from __future__ import annotations

from ..domains.language.module import MODULE as LANGUAGE
from ..domains.listening.module import MODULE as LISTENING
from ..domains.reading.module import MODULE as READING
from ..domains.speaking.module import MODULE as SPEAKING
from ..domains.writing.module import MODULE as WRITING
from ..modules.guidance.module import MODULE as GUIDANCE
from ..modules.subtitles.module import MODULE as SUBTITLES
from ..research.module import MODULE as RESEARCH
from .modules import ModuleRegistry, disabled_from_env


def build_registry() -> ModuleRegistry:
    return ModuleRegistry(
        [LANGUAGE, LISTENING, SPEAKING, READING, WRITING, GUIDANCE, SUBTITLES, RESEARCH],
        disabled=disabled_from_env(),
    )
