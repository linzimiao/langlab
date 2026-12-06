"""Research measurement module spec (v0.4 R0)."""

from __future__ import annotations

from ..platform.modules import ModuleKind, ModuleSpec, ModuleStatus
from .router import router

MODULE = ModuleSpec(
    id="research",
    version="0.4.0",
    kind=ModuleKind.SUPPORT,
    status=ModuleStatus.MVP,
    api_prefix="/api/v1/research",
    schema="research",
    router_factory=lambda _context: router,
    requires_ports=frozenset({"event.sink"}),
    contract_version="1.0",
)
