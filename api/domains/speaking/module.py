"""Speaking module spec (stage 3 scoring baseline)."""

from __future__ import annotations

from ...platform.modules import ModuleKind, ModuleSpec, ModuleStatus
from .router import router

MODULE = ModuleSpec(
    id="speaking",
    version="0.3.0",
    kind=ModuleKind.LEARNING,
    status=ModuleStatus.MVP,
    api_prefix="/api/v1/speaking",
    schema="speaking",
    router_factory=lambda _context: router,
    requires_ports=frozenset({"language.pack", "event.sink"}),
    contract_version="1.0",
)
