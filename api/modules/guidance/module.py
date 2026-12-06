"""Guidance module spec (stage 5 MVP)."""

from __future__ import annotations

from ...domains.guidance.router import router
from ...platform.modules import ModuleKind, ModuleSpec, ModuleStatus

MODULE = ModuleSpec(
    id="guidance",
    version="0.5.0",
    kind=ModuleKind.SUPPORT,
    status=ModuleStatus.MVP,
    api_prefix="/api/v1/guidance",
    schema="guidance",
    router_factory=lambda _context: router,
    requires=frozenset({"listening"}),
    requires_ports=frozenset({"language.pack"}),
    contract_version="1.0",
)
