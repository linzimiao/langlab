"""Writing module spec (stage 6 MVP)."""

from __future__ import annotations

from ...platform.modules import ModuleKind, ModuleSpec, ModuleStatus
from .router import router

MODULE = ModuleSpec(
    id="writing",
    version="0.6.0",
    kind=ModuleKind.LEARNING,
    status=ModuleStatus.MVP,
    api_prefix="/api/v1/writing",
    schema="writing",
    router_factory=lambda _context: router,
    requires_ports=frozenset({"language.pack"}),
    contract_version="1.0",
)
