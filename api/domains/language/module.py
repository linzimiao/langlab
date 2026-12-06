"""Language module spec (stage 7 foundation)."""

from __future__ import annotations

from ...platform.modules import ModuleKind, ModuleSpec, ModuleStatus
from .router import router

MODULE = ModuleSpec(
    id="language",
    version="0.7.0",
    kind=ModuleKind.SUPPORT,
    status=ModuleStatus.MVP,
    api_prefix="/api/v1/language",
    schema="language",
    router_factory=lambda _context: router,
    provides=frozenset({"language.pack"}),
    contract_version="1.0",
)
