"""Reading module spec (stage 4 MVP)."""

from __future__ import annotations

from ...platform.modules import ModuleKind, ModuleSpec, ModuleStatus
from .router import router

MODULE = ModuleSpec(
    id="reading",
    version="0.4.0",
    kind=ModuleKind.LEARNING,
    status=ModuleStatus.MVP,
    api_prefix="/api/v1/reading",
    schema="reading",
    router_factory=lambda _context: router,
    requires_ports=frozenset({"language.pack"}),
    contract_version="1.0",
)
