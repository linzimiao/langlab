"""Subtitles module spec."""

from __future__ import annotations

from ...platform.modules import ModuleKind, ModuleSpec, ModuleStatus
from .router import build_router

MODULE = ModuleSpec(
    id="subtitles",
    version="0.3.0",
    kind=ModuleKind.SUPPORT,
    status=ModuleStatus.MVP,
    api_prefix="/api/v1/subtitles",
    schema="subtitles",
    router_factory=build_router,
    requires=frozenset({"listening"}),
    requires_ports=frozenset({"transcript.source", "language.pack", "event.sink"}),
    provides=frozenset({"subtitles.renderer"}),
    contract_version="1.0",
)
