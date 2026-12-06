"""Speaking module spec (stage 1 skeleton)."""

from __future__ import annotations

from ...platform.modules import ModuleKind, ModuleSpec, ModuleStatus
from .router import router

MODULE = ModuleSpec(
    id="speaking",
    version="0.3.0",
    kind=ModuleKind.LEARNING,
    status=ModuleStatus.SKELETON,
    api_prefix="/api/v1/speaking",
    schema="speaking",
    router_factory=lambda _context: router,
    requires_ports=frozenset({"language.pack"}),
    contract_version="1.0",
)
